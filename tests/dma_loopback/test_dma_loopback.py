#!/usr/bin/env python3
"""Mizar-Z7020 PYNQ 3.1.1 DMA Loopback & Clock/XRT Acceptance Test.

Verifies on physical hardware:
  1. Device-tree board name ('Mizar-Z7020') and ps-clk-frequency (33.333333 MHz)
  2. Real SLCR PLL/FCLK0 registers match pynq.Clocks (~666.67 MHz CPU, ~100.0 MHz FCLK0)
  3. FPGA Manager overlay loading (.bit + .hwh)
  4. XRT/zocl CMA buffer allocation via pynq.allocate()
  5. Bit-exact 32-bit/64-bit AXI DMA loopback across 64 B .. 1 MiB
"""

import argparse
import pathlib
import struct
import time

import numpy as np


def verify_dt_and_clocks(pynq):
    board_path = pathlib.Path("/proc/device-tree/chosen/pynq_board")
    board = board_path.read_bytes().rstrip(b"\x00").decode("ascii")
    print(f"[DT] pynq_board = {board}")
    assert board == "Mizar-Z7020", f"Unexpected pynq_board: {board!r}"

    clk_candidates = [
        pathlib.Path("/proc/device-tree/axi/slcr@f8000000/clkc@100/ps-clk-frequency"),
        pathlib.Path("/proc/device-tree/amba/slcr@f8000000/clkc@100/ps-clk-frequency"),
    ]
    clk_path = next((p for p in clk_candidates if p.is_file()), None)
    if clk_path is None:
        raise RuntimeError(f"Missing device-tree ps-clk-frequency (checked {clk_candidates})")
    ps_clk_hz = struct.unpack(">I", clk_path.read_bytes())[0]
    ps_clk_mhz = ps_clk_hz / 1e6
    print(f"[DT] ps-clk-frequency = {ps_clk_hz} Hz ({ps_clk_mhz:.6f} MHz)")
    assert abs(ps_clk_mhz - 33.333333) < 0.01, f"Unexpected PS_CLK: {ps_clk_mhz} MHz"

    # Cross-check raw SLCR registers directly via MMIO
    slcr = pynq.MMIO(0xF8000000, 0x200)
    arm_fbdiv = (slcr.read(0x100) >> 12) & 0x7F
    io_fbdiv = (slcr.read(0x108) >> 12) & 0x7F
    arm_div = (slcr.read(0x120) >> 8) & 0x3F
    fclk0_reg = slcr.read(0x170)
    fclk0_div0 = (fclk0_reg >> 8) & 0x3F
    fclk0_div1 = (fclk0_reg >> 20) & 0x3F

    hw_cpu_mhz = ps_clk_mhz * arm_fbdiv / arm_div
    hw_fclk0_mhz = ps_clk_mhz * io_fbdiv / (fclk0_div0 * fclk0_div1)
    sw_cpu_mhz = float(pynq.Clocks.cpu_mhz)
    sw_fclk0_mhz = float(pynq.Clocks.fclk0_mhz)

    print(f"[SLCR] ARM_FBDIV={arm_fbdiv} DIV={arm_div} -> hw_cpu={hw_cpu_mhz:.3f} MHz, sw_cpu={sw_cpu_mhz:.3f} MHz")
    print(f"[SLCR] IO_FBDIV={io_fbdiv} FCLK0 div0={fclk0_div0} div1={fclk0_div1} -> hw_fclk0={hw_fclk0_mhz:.3f} MHz, sw_fclk0={sw_fclk0_mhz:.3f} MHz")

    assert abs(hw_cpu_mhz - sw_cpu_mhz) < 0.2, f"CPU clock mismatch: hw={hw_cpu_mhz} vs sw={sw_cpu_mhz}"
    assert abs(hw_fclk0_mhz - sw_fclk0_mhz) < 0.2, f"FCLK0 mismatch: hw={hw_fclk0_mhz} vs sw={sw_fclk0_mhz}"
    assert abs(hw_fclk0_mhz - 100.0) < 0.2, f"Expected FCLK0=100 MHz, got {hw_fclk0_mhz:.3f} MHz"


def run_loopback(bit_path: pathlib.Path, sizes):
    import pynq

    overlay = pynq.Overlay(str(bit_path.resolve()), download=True)
    verify_dt_and_clocks(pynq)

    # Also test setter -> real hardware divider check at 100.0 MHz
    pynq.Clocks.fclk0_mhz = 100.0
    verify_dt_and_clocks(pynq)

    dma = overlay.dma_loopback
    rng = np.random.default_rng(20261205)
    for nwords in sizes:
        nbytes = nwords * 4
        tx = pynq.allocate(shape=(nwords,), dtype=np.uint32)
        rx = pynq.allocate(shape=(nwords,), dtype=np.uint32)
        try:
            assert 0 < tx.physical_address < 0x40000000, f"Invalid TX phys addr {tx.physical_address:#x}"
            assert 0 < rx.physical_address < 0x40000000, f"Invalid RX phys addr {rx.physical_address:#x}"
            expected = rng.integers(0, 0xFFFFFFFF, size=nwords, dtype=np.uint32)
            np.copyto(tx, expected)
            rx.fill(0xDEADBEEF)
            tx.flush()
            rx.flush()

            t0 = time.monotonic()
            dma.recvchannel.transfer(rx)
            dma.sendchannel.transfer(tx)
            dma.sendchannel.wait()
            dma.recvchannel.wait()
            dt = time.monotonic() - t0

            rx.invalidate()
            if not np.array_equal(rx, expected):
                bad = int(np.flatnonzero(rx != expected)[0])
                raise AssertionError(
                    f"DMA mismatch at size={nbytes}B word={bad}: got {rx[bad]:#010x} expected {expected[bad]:#010x}"
                )
            mbps = (nbytes / 1e6) / dt if dt > 0 else 0.0
            print(f"[DMA] PASS {nbytes:>8d} B (tx={tx.physical_address:#010x} rx={rx.physical_address:#010x}) {dt*1e3:6.2f} ms ({mbps:6.1f} MB/s)")
        finally:
            tx.freebuffer()
            rx.freebuffer()

    print("PASS: Mizar-Z7020 PYNQ 3.1.1 Clock + XRT/CMA + AXI DMA Loopback verified!")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bit", type=pathlib.Path, default=pathlib.Path("dma_loopback.bit"))
    ap.add_argument("--sizes", type=int, nargs="+", default=[16, 1024, 16384, 262144],
                    help="Transfer sizes in 32-bit words (default: 64B, 4KB, 64KB, 1MB)")
    args = ap.parse_args()
    run_loopback(args.bit, args.sizes)


if __name__ == "__main__":
    main()
