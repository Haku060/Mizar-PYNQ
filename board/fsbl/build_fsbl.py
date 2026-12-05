#!/usr/bin/env python3
"""Build Mizar-Z7020 Zynq-7000 FSBL using Vitis 2026.1 Python CLI."""
import os
import shutil
import sys
from pathlib import Path

import vitis


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Usage: vitis -s build_fsbl.py <mizar_base.xsa> <out_dir>")

    xsa_path = str(Path(sys.argv[1]).resolve())
    out_dir = Path(sys.argv[2]).resolve()
    ws_dir = out_dir / "vitis_ws"
    if ws_dir.exists():
        shutil.rmtree(ws_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    client = vitis.create_client()
    try:
        client.set_workspace(path=str(ws_dir))
        platform = client.create_platform_component(
            name="mizar_z7020_plat",
            hw_design=xsa_path,
            os="standalone",
            cpu="ps7_cortexa9_0",
            no_boot_bsp=False,
        )
        # Ensure FSBL stdout/stdin use ps7_uart_1 (UART1 on MIO 48..49)
        fsbl_domain = platform.get_domain(name="zynq_fsbl")
        if fsbl_domain is not None:
            try:
                fsbl_domain.set_config(option="os", param="standalone_stdin", value="ps7_uart_1")
                fsbl_domain.set_config(option="os", param="standalone_stdout", value="ps7_uart_1")
            except Exception as exc:
                print(f"Note: set_config on zynq_fsbl domain: {exc}")
        platform.build()

        fsbl_candidates = list(ws_dir.rglob("fsbl.elf"))
        if not fsbl_candidates:
            raise RuntimeError(f"fsbl.elf not found under {ws_dir}")
        fsbl_src = fsbl_candidates[0]
        fsbl_dst = out_dir / "fsbl.elf"
        shutil.copy2(fsbl_src, fsbl_dst)

        # Also copy the actual ps7_init.c compiled into FSBL for audit
        ps7_candidates = list((ws_dir / "mizar_z7020_plat" / "zynq_fsbl").rglob("ps7_init.c"))
        if ps7_candidates:
            shutil.copy2(ps7_candidates[0], out_dir / "fsbl_ps7_init.c")
            print(f"FSBL_PS7_INIT_COPIED: {ps7_candidates[0]}")

        print(f"MIZAR_FSBL_READY: {fsbl_dst} ({fsbl_dst.stat().st_size} bytes)")
    finally:
        vitis.dispose()


if __name__ == "__main__":
    main()
