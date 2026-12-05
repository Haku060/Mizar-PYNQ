#!/usr/bin/env python3
"""Bulk DMA performance & fixed/random validation for Attention F7/F7 on PYNQ 3.1.1.

Migrated from IC_homework batch_board.py (PYNQ 2.4 Xlnk) to PYNQ 3.1.1 (XRT/zocl pynq.allocate)
with DT + SLCR hardware clock verification. Keep random_reference.py alongside this script
(copied from your Attention_F7_Batch_Mizar package) if using random mode.
"""

import argparse
import json
import math
import os
import tempfile
import time
from pathlib import Path

import numpy as np

from validate_board_pynq3 import (
    BYTES,
    DMA_NAMES,
    HALTED,
    IP_ADDRESSES,
    MM2S,
    S2MM,
    WORDS,
    SimpleDmaChannel,
    check_overlay,
    download_overlay,
    load_batches,
    reset_engines,
    wait_for_frame,
    wait_while,
)

SIZES = (1, 16, 64, 256, 1024)
PERF_ADDRESS = 0x41210000
ARM = 1 << 31
PERF_NAMES = (
    "status",
    "first_frame_cycles",
    "batch_cycles",
    "steady_cycles",
    "steady_min_cycles",
    "steady_max_cycles",
    "mac_steps",
    "steady_mac_steps",
    "q_empty_cycles",
    "k_empty_cycles",
    "v_empty_cycles",
    "input_blocked_cycles",
    "output_blocked_cycles",
)


class BatchBoard:
    def __init__(self, bit: Path, timeout: float, capacity: int):
        import pynq

        self.pynq = pynq
        self.timeout = timeout
        self.capacity = capacity
        self.buffers = []
        self.count = 0
        if not bit.is_file() or not bit.with_suffix(".hwh").is_file():
            raise ValueError("Use the batch attention.bit and its matching attention.hwh")
        self.overlay = pynq.Overlay(str(bit.resolve()), download=False)
        check_overlay(self.overlay)
        perf_info = self.overlay.ip_dict.get("perf", {})
        if perf_info.get("phys_addr") != PERF_ADDRESS:
            raise ValueError("Expected the batch overlay with performance GPIO")
        for role in DMA_NAMES:
            config = self.overlay.ip_dict[role]["parameters"]
            length_bits = int(config["c_sg_length_width"])
            if capacity * BYTES >= 1 << length_bits:
                raise ValueError(f"{role} length limit {(1 << length_bits) - 1} bytes")
        self.clock = int(round(download_overlay(pynq, self.overlay) * 1e6))
        self.engines = [pynq.MMIO(IP_ADDRESSES[name], 0x10000) for name in DMA_NAMES]
        self.tx = [SimpleDmaChannel(io, MM2S) for io in self.engines]
        self.rx = SimpleDmaChannel(self.engines[0], S2MM)
        self.channels = self.tx + [self.rx]
        self.gpio = pynq.MMIO(IP_ADDRESSES["status"], 0x10000)
        self.perf = pynq.MMIO(PERF_ADDRESS, 0x10000)

    def __enter__(self):
        try:
            reset_engines(self.engines, self.channels, self.timeout)
            for _ in self.channels:
                self.buffers.append(
                    self.pynq.allocate(shape=(self.capacity, WORDS), dtype=np.uint16)
                )
            self.addresses = [int(b.physical_address) for b in self.buffers]
            if any(
                a <= 0 or a % 8 or a + self.capacity * BYTES > 2**32
                for a in self.addresses
            ):
                raise ValueError(f"Invalid DMA addresses {self.addresses}")
            for channel in self.channels:
                channel.start()
            wait_while(
                lambda: any(channel.status() & HALTED for channel in self.channels),
                self.timeout,
                "DMA channel did not start",
            )
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *exc):
        try:
            reset_engines(self.engines, self.channels, self.timeout)
        except TimeoutError:
            download_overlay(self.pynq, self.overlay)
        for buf in self.buffers:
            buf.freebuffer()

    def output(self):
        self.buffers[3].invalidate()
        return np.array(self.buffers[3][: self.count], copy=True).reshape(-1, 16, 16)

    def diagnostics(self):
        return {
            "dma_status_qkvy": [int(ch.status()) for ch in self.channels],
            "protocol_error": int(self.gpio.read(0) & 1),
            "s2mm_length": int(self.rx.length()),
        }

    def metrics(self):
        result = {}
        for i, name in enumerate(PERF_NAMES):
            self.perf.write(0, self.count | (i << 16))
            result[name] = int(self.perf.read(8))
        if (result["status"] & 0x7FF) != self.count or not (result["status"] & (1 << 12)):
            raise RuntimeError(f"PL frame counter incomplete: {result}")
        if result["mac_steps"] != self.count * 512:
            raise RuntimeError(f"Unexpected number of accepted MAC steps: {result}")
        cycles = result["batch_cycles"]
        if cycles == 0:
            raise RuntimeError("PL cycle counter measured an empty batch")
        result["pl_frames_per_second"] = self.count * self.clock / cycles
        result["mac_utilization_batch"] = result["mac_steps"] / cycles
        if self.count >= 3:
            steady = result["steady_cycles"]
            if not steady:
                raise RuntimeError("PL steady-state counter measured an empty window")
            result["steady_frames"] = self.count - 2
            result["steady_mean_cycles"] = steady / result["steady_frames"]
            result["steady_pl_frames_per_second"] = (
                result["steady_frames"] * self.clock / steady
            )
            result["steady_mac_utilization"] = result["steady_mac_steps"] / steady
        return result

    def run_batch(self, inputs):
        self.count = len(inputs)
        if not 1 <= self.count <= self.capacity:
            raise ValueError("Batch outside DMA allocation")
        count_bytes = self.count * BYTES
        self.buffers[3][: self.count].fill(0xA5A5)
        self.buffers[3].flush()
        self.perf.write(0, ARM | self.count)
        self.perf.write(0, self.count)
        for axis, buf in enumerate(self.buffers[:3]):
            np.copyto(buf[: self.count], inputs[:, axis].reshape(self.count, WORDS))
            buf.flush()
        dma_start = time.monotonic()
        self.rx.transfer(self.addresses[3], count_bytes)
        for channel, address in zip(self.tx, self.addresses):
            channel.transfer(address, count_bytes)
        wait_for_frame(self.channels, self.gpio, "batch", self.timeout)
        dma_done = time.monotonic()
        received = self.rx.length()
        if received != count_bytes:
            raise RuntimeError(f"Received {received} bytes, expected {count_bytes}")
        output = self.output()
        result = self.metrics()
        result["dma_seconds"] = dma_done - dma_start
        return output, result


def save_failure(out, board, inputs, expected, fp64, classes, context, error):
    folder = Path(tempfile.mkdtemp(prefix="failure-", dir=str(out)))
    diagnostics = {}
    try:
        diagnostics = board.diagnostics()
        diagnostics["actual_words"] = "captured from DMA buffer at failure"
        actual = board.output()
    except Exception as capture_error:
        diagnostics["capture_error"] = repr(capture_error)
        actual = np.empty((0,), dtype=np.uint16)
    arrays = {"inputs": inputs, "expected": expected, "actual": actual}
    if fp64 is not None:
        arrays.update(fp64=fp64, classes=classes)
    np.savez(str(folder / "vectors.npz"), **arrays)
    (folder / "failure.json").write_text(
        json.dumps(dict(context, error=repr(error), diagnostics=diagnostics), indent=2) + "\n"
    )
    print(f"Failure saved: {folder}", flush=True)


def verify_batch(board, out, inputs, expected, context, fp64=None, classes=None):
    start = time.monotonic()
    try:
        actual, metrics = board.run_batch(inputs)
        bad = np.argwhere(actual != expected)
        if len(bad):
            f, row, col = (int(x) for x in bad[0])
            raise ValueError(
                f"Bit mismatch batch frame {f} row {row} col {col}: "
                f"{int(actual[f, row, col]):04x} vs {int(expected[f, row, col]):04x}"
            )
        if fp64 is not None:
            error = actual.view(np.float16).astype(np.float64) - fp64
            rmse = np.sqrt(np.mean(error * error, axis=(1, 2)))
            maxae = np.max(np.abs(error), axis=(1, 2))
            bad = np.flatnonzero((rmse > 0.06) | (maxae > 0.20))
            if len(bad):
                f = int(bad[0])
                raise ValueError(
                    f"Accuracy limit batch frame {f}: RMSE {rmse[f]:.9g}, MaxAE {maxae[f]:.9g}"
                )
            metrics.update(max_rmse=float(np.max(rmse)), max_maxae=float(np.max(maxae)))
    except Exception as error:
        save_failure(out, board, inputs, expected, fp64, classes, context, error)
        raise
    metrics["end_to_end_seconds"] = time.monotonic() - start
    metrics["end_to_end_frames_per_second"] = len(inputs) / metrics["end_to_end_seconds"]
    return metrics


def benchmark(args, board):
    cases = next(load_batches(args.suite)).reshape(-1, 4, 16, 16)
    if len(cases) < max(SIZES):
        raise ValueError("Benchmark needs at least 1024 frozen frames in the first batch")
    with (args.out / "bench.jsonl").open("a") as log:
        for size in SIZES:
            samples = []
            for repetition in range(args.repeats):
                context = dict(
                    mode="bench",
                    batch_frames=size,
                    repetition=repetition,
                    suite=str(args.suite),
                    first_frame=0,
                )
                metrics = verify_batch(
                    board, args.out, cases[:size, :3], cases[:size, 3], context
                )
                entry = dict(context, **metrics)
                log.write(json.dumps(entry) + "\n")
                log.flush()
                samples.append(metrics)
            elapsed = sum(sample["end_to_end_seconds"] for sample in samples)
            print(
                json.dumps(
                    dict(
                        batch_frames=size,
                        repeats=args.repeats,
                        end_to_end_frames_per_second=size * args.repeats / elapsed,
                        last=samples[-1],
                    )
                ),
                flush=True,
            )


def fixed_regression(args, board):
    first = 0
    start = time.monotonic()
    with (args.out / "fixed.jsonl").open("a") as log:
        for packed in load_batches(args.suite):
            cases = packed.reshape(-1, 4, 16, 16)
            for offset in range(0, len(cases), args.batch):
                chunk = cases[offset : offset + args.batch]
                context = dict(mode="fixed", batch_frames=len(chunk), first_frame=first)
                metrics = verify_batch(board, args.out, chunk[:, :3], chunk[:, 3], context)
                log.write(json.dumps(dict(context, **metrics)) + "\n")
                first += len(chunk)
            log.flush()
            print(f"Verified {first} fixed frames", flush=True)
    print(
        f"PASS board frames={first} outputs={first * WORDS} total_seconds={time.monotonic() - start:.6f}",
        flush=True,
    )


def write_checkpoint(path: Path, data):
    temporary = path.with_suffix(".tmp")
    with temporary.open("w") as stream:
        json.dump(data, stream, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def random_loop(args, board):
    from random_reference import CLASSES, generate, references

    path = args.out / "checkpoint.json"
    state = dict(
        seed=args.seed,
        batch=args.batch,
        frames=0,
        active_seconds=0.0,
        max_rmse=0.0,
        max_maxae=0.0,
        coverage={name: 0 for name in CLASSES},
    )
    if args.resume:
        state = json.loads(path.read_text())
        if (state["seed"], state["batch"]) != (args.seed, args.batch):
            raise ValueError("Resume requires the same --seed and --batch")
    elif path.exists():
        raise ValueError("Checkpoint already exists. Use --resume or a new --out directory.")
    else:
        write_checkpoint(path, state)

    batches = 0
    earlier_seconds = state["active_seconds"]
    run_start = time.monotonic()
    while args.batches is None or batches < args.batches:
        first = state["frames"]
        batch_seed = (args.seed + (first // args.batch) * 0x9E3779B9) & 0xFFFFFFFF
        inputs, classes = generate(batch_seed, first, args.batch)
        expected, fp64 = references(inputs)
        context = dict(
            mode="random",
            seed=args.seed,
            batch_seed=batch_seed,
            first_frame=first,
            batch_frames=args.batch,
        )
        metrics = verify_batch(board, args.out, inputs, expected, context, fp64, classes)
        state["frames"] += args.batch
        state["max_rmse"] = max(state["max_rmse"], metrics["max_rmse"])
        state["max_maxae"] = max(state["max_maxae"], metrics["max_maxae"])
        for name, count in zip(CLASSES, np.bincount(classes, minlength=len(CLASSES))):
            state["coverage"][name] += int(count)
        state["active_seconds"] = earlier_seconds + time.monotonic() - run_start
        state["verified_frames_per_second"] = state["frames"] / state["active_seconds"]
        write_checkpoint(path, state)
        batches += 1
        print(json.dumps(dict(state, last_batch=metrics)), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bit", type=Path, default=Path("attention.bit"))
    parser.add_argument("--timeout", type=float, default=5.0)
    subparsers = parser.add_subparsers(dest="mode")
    bench = subparsers.add_parser("bench")
    bench.add_argument("suite", type=Path)
    bench.add_argument("--out", type=Path, required=True)
    bench.add_argument("--repeats", type=int, default=4)
    fixed = subparsers.add_parser("fixed")
    fixed.add_argument("suite", type=Path)
    fixed.add_argument("--out", type=Path, required=True)
    fixed.add_argument("--batch", type=int, choices=SIZES, default=1024)
    random = subparsers.add_parser("random")
    random.add_argument("--out", type=Path, required=True)
    random.add_argument("--seed", type=int, default=20261204)
    random.add_argument("--batch", type=int, choices=SIZES, default=256)
    random.add_argument("--batches", type=int)
    random.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if (
        args.mode is None
        or not math.isfinite(args.timeout)
        or args.timeout <= 0
        or (args.mode == "bench" and args.repeats <= 0)
        or (args.mode == "random" and args.batches is not None and args.batches <= 0)
    ):
        parser.error("Choose a mode and positive timeout and iteration limits")
    args.out.mkdir(parents=True, exist_ok=True)
    try:
        cap = max(SIZES) if args.mode == "bench" else args.batch
        with BatchBoard(args.bit, args.timeout, cap) as board:
            if args.mode == "bench":
                benchmark(args, board)
            elif args.mode == "fixed":
                fixed_regression(args, board)
            else:
                random_loop(args, board)
    except KeyboardInterrupt:
        print("Stopped. For random mode use --resume with the same options.", flush=True)


if __name__ == "__main__":
    main()
