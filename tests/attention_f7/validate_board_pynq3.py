#!/usr/bin/env python3
"""Attention F7/F7 single-frame bit-exact DMA validator for Mizar-Z7020 PYNQ 3.1.1.

Adapted from IC_homework validate_board.py for PYNQ 3.1.1 (XRT/zocl + pynq.allocate)
with strict Device-Tree + SLCR hardware clock verification (no silent 50 MHz fallback).
"""

import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import time

import numpy as np

WORDS = 256
BYTES = WORDS * 2
IP_ADDRESSES = {
    "dma_q": 0x40400000,
    "dma_k": 0x40410000,
    "dma_v": 0x40420000,
    "status": 0x41200000,
}
DMA_NAMES = ("dma_q", "dma_k", "dma_v")
MM2S = 0x00
S2MM = 0x30
CONTROL = 0x00
STATUS = 0x04
ADDRESS = 0x18
LENGTH = 0x28
RUN = 0x01
RESET = 0x04
HALTED = 0x01
IDLE = 0x02
COMPLETION = 0x1000
DMA_ERRORS = 0x4070
ACK_IRQ = 0x7000
DT_PS_CLK_CANDIDATES = (
    Path("/proc/device-tree/axi/slcr@f8000000/clkc@100/ps-clk-frequency"),
    Path("/proc/device-tree/amba/slcr@f8000000/clkc@100/ps-clk-frequency"),
)


def read_ps_clk_mhz() -> float:
    """Read real PS_CLK from Device Tree. Never silently fall back to 50 MHz."""
    clk_path = next((p for p in DT_PS_CLK_CANDIDATES if p.is_file()), None)
    if clk_path is None:
        matches = sorted(Path("/proc/device-tree").glob("*/slcr@f8000000/clkc@100/ps-clk-frequency"))
        clk_path = matches[0] if matches else None
    if clk_path is None:
        raise RuntimeError(f"Missing device-tree PS_CLK node (checked {DT_PS_CLK_CANDIDATES})")
    raw = clk_path.read_bytes()
    if len(raw) != 4:
        raise RuntimeError(f"Invalid ps-clk-frequency length ({len(raw)} bytes)")
    hz = struct.unpack(">I", raw)[0]
    mhz = hz / 1e6
    if not (20.0 <= mhz <= 60.0):
        raise RuntimeError(f"Out-of-range ps-clk-frequency: {mhz} MHz")
    return mhz


def measure_hw_fclk0_mhz(pynq) -> float:
    """Verify real hardware FCLK0 frequency directly from DT PS_CLK + SLCR registers."""
    ps_clk_mhz = read_ps_clk_mhz()
    slcr = pynq.MMIO(0xF8000000, 0x200)
    fclk0_ctrl = slcr.read(0x170)
    srcsel = (fclk0_ctrl >> 4) & 0x3
    div0 = (fclk0_ctrl >> 8) & 0x3F
    div1 = (fclk0_ctrl >> 20) & 0x3F
    if div0 == 0 or div1 == 0:
        raise RuntimeError(f"Invalid SLCR FPGA0_CLK_CTRL divisors: div0={div0}, div1={div1}")
    pll_offsets = {0: 0x108, 1: 0x108, 2: 0x100, 3: 0x104}
    pll_fbdiv = (slcr.read(pll_offsets[srcsel]) >> 12) & 0x7F
    if pll_fbdiv == 0:
        raise RuntimeError("Invalid SLCR PLL FBDIV=0")
    return round(ps_clk_mhz * pll_fbdiv / (div0 * div1), 6)


def load_batches(root: Path):
    manifest = json.loads((root / "manifest.json").read_text())
    count = 0
    for hashes in manifest["batches_sha256"]:
        name, = [name for name in hashes if name.endswith(".npy")]
        path = root / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != hashes[name]:
            raise ValueError(f"Batch hash differs: {path}")
        cases = np.load(str(path), allow_pickle=False)
        expected_frames = min(manifest["frames_per_file"], manifest["frames"] - count)
        if (
            expected_frames <= 0
            or cases.dtype != np.dtype("<u2")
            or cases.shape != (expected_frames, 4, 16, 16)
        ):
            raise ValueError(f"Wrong input or expected-output layout in {path}")
        count += len(cases)
        yield cases.reshape(-1, 4, WORDS)
    if count != manifest["frames"] or count * WORDS != manifest["outputs"]:
        raise ValueError("Manifest frame count differs")


class SimpleDmaChannel:
    """One enabled AXI DMA direct-register channel (PG021)."""

    def __init__(self, mmio, offset):
        self.mmio = mmio
        self.offset = offset

    def status(self):
        return self.mmio.read(self.offset + STATUS)

    def start(self):
        self.mmio.write(self.offset + CONTROL, RUN)

    def transfer(self, address, byte_count=BYTES):
        self.mmio.write(self.offset + STATUS, ACK_IRQ)
        self.mmio.write(self.offset + ADDRESS, address)
        self.mmio.write(self.offset + LENGTH, byte_count)

    def length(self):
        return self.mmio.read(self.offset + LENGTH)


def wait_while(condition, timeout, description):
    deadline = time.monotonic() + timeout
    while condition():
        if time.monotonic() >= deadline:
            raise TimeoutError(description)
        time.sleep(0.0001)


def reset_engines(engines, channels, timeout):
    for engine in engines:
        engine.write(MM2S + CONTROL, RESET)
    wait_while(
        lambda: any(engine.read(MM2S + CONTROL) & RESET for engine in engines),
        timeout,
        "DMA reset did not complete",
    )
    wait_while(
        lambda: any(not (channel.status() & HALTED) for channel in channels),
        timeout,
        "DMA did not halt after reset",
    )


def wait_for_frame(channels, gpio, frame, timeout):
    deadline = time.monotonic() + timeout
    while True:
        statuses = [channel.status() for channel in channels]
        core_error = gpio.read(0) & 1
        if core_error or any(word & (DMA_ERRORS | HALTED) for word in statuses):
            raise RuntimeError(
                f"Frame {frame} protocol_error={core_error} DMA status Q/K/V/Y="
                f"{[f'0x{word:08x}' for word in statuses]}"
            )
        if all((word & (IDLE | COMPLETION)) == (IDLE | COMPLETION) for word in statuses):
            return
        if time.monotonic() >= deadline:
            raise TimeoutError(
                f"Frame {frame} timed out DMA status Q/K/V/Y="
                f"{[f'0x{word:08x}' for word in statuses]}"
            )
        time.sleep(0.0001)


def check_overlay(overlay):
    for name, addr in IP_ADDRESSES.items():
        entry = overlay.ip_dict.get(name)
        if not entry or entry["phys_addr"] != addr or entry["addr_range"] < 0x100:
            raise ValueError(f"Unexpected HWH register range for {name}")
        if name in DMA_NAMES:
            params = entry.get("parameters", {})
            fields = {
                "c_include_sg": 0,
                "c_include_mm2s": 1,
                "c_include_s2mm": int(name == "dma_q"),
            }
            for key, expected in fields.items():
                if key not in params or int(params[key]) != expected:
                    raise ValueError(f"Unexpected HWH {name}.{key}")


def download_overlay(pynq, overlay):
    """Download overlay and verify BOTH pynq.Clocks and raw SLCR report real 100.0 MHz."""
    overlay.download()
    pynq.Clocks.fclk0_mhz = 100.0
    sw_fclk = float(pynq.Clocks.fclk0_mhz)
    hw_fclk = measure_hw_fclk0_mhz(pynq)
    if abs(sw_fclk - 100.0) > 0.2 or abs(hw_fclk - 100.0) > 0.2 or abs(sw_fclk - hw_fclk) > 0.2:
        raise RuntimeError(
            f"FCLK0 verification failed: pynq.Clocks={sw_fclk:.3f} MHz, "
            f"real SLCR={hw_fclk:.3f} MHz (expected 100.0 MHz)"
        )
    return hw_fclk


def validate(bit: Path, root: Path, timeout: float):
    import pynq

    bit = bit.resolve()
    if not bit.is_file() or not bit.with_suffix(".hwh").is_file():
        raise ValueError("Use a matching attention.bit/attention.hwh pair")
    overlay = pynq.Overlay(str(bit), download=False)
    check_overlay(overlay)
    fclk_mhz = download_overlay(pynq, overlay)

    engines = [pynq.MMIO(IP_ADDRESSES[name], 0x10000) for name in DMA_NAMES]
    gpio = pynq.MMIO(IP_ADDRESSES["status"], 0x10000)
    tx = [SimpleDmaChannel(engine, MM2S) for engine in engines]
    rx = SimpleDmaChannel(engines[0], S2MM)
    channels = tx + [rx]

    buffers = []
    print(f"FCLK0 {fclk_mhz:.3f} MHz (DT+SLCR verified); AXI DMA via MMIO + pynq.allocate", flush=True)
    frame = 0
    seconds = 0.0
    try:
        reset_engines(engines, channels, timeout)
        for _ in channels:
            buffers.append(pynq.allocate(shape=(WORDS,), dtype=np.uint16))
        addresses = [int(buf.physical_address) for buf in buffers]
        if any(addr <= 0 or addr % 8 or addr + BYTES > 2**32 for addr in addresses):
            raise ValueError(f"Invalid 32-bit DMA buffer addresses: {addresses}")
        for channel in channels:
            channel.start()
        wait_while(
            lambda: any(channel.status() & HALTED for channel in channels),
            timeout,
            "DMA channel did not start",
        )
        started = time.monotonic()
        for cases in load_batches(root):
            for case in cases:
                for dest, data in zip(buffers[:3], case[:3]):
                    np.copyto(dest, data)
                    dest.flush()
                rx.transfer(addresses[3])
                for channel, address in zip(tx, addresses[:3]):
                    channel.transfer(address)
                wait_for_frame(channels, gpio, frame, timeout)
                if rx.length() != BYTES:
                    raise RuntimeError(
                        f"Frame {frame} received {rx.length()} bytes (expected {BYTES})"
                    )
                buffers[3].invalidate()
                differences = np.flatnonzero(buffers[3] != case[3])
                if differences.size:
                    i = int(differences[0])
                    raise ValueError(
                        f"Frame {frame} word {i} got {int(buffers[3][i]):04x} expected {int(case[3][i]):04x}"
                    )
                frame += 1
            print(f"Verified {frame} frames", flush=True)
        seconds = time.monotonic() - started
    finally:
        reset_error = None
        try:
            reset_engines(engines, channels, timeout)
        except TimeoutError as error:
            reset_error = error
            print("DMA did not stop; reloading the overlay before releasing CMA", flush=True)
            download_overlay(pynq, overlay)
        for buf in buffers:
            buf.freebuffer()
        if reset_error is not None:
            raise reset_error

    print(
        f"Single-frame DMA throughput: {frame / seconds:.2f} frames/s ({frame} frames in {seconds:.3f} s)"
    )
    print(f"PASS board frames={frame} outputs={frame * WORDS}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", type=Path)
    parser.add_argument("--bit", type=Path, help="Program the matching bitstream and run on Mizar")
    parser.add_argument("--timeout", type=float, default=2.0, help="Per-frame DMA timeout in seconds")
    args = parser.parse_args()
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be finite and positive")
    if args.bit is None:
        frames = sum(len(cases) for cases in load_batches(args.suite))
        print(f"PASS package frames={frames} outputs={frames * WORDS}")
    else:
        validate(args.bit, args.suite, args.timeout)
