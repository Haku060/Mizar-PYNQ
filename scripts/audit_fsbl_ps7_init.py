#!/usr/bin/env python3
"""Static register-level audit of Vivado/Vitis generated ps7_init.c for Mizar-Z7020."""
import pathlib
import re
import sys


def parse_maskwrites(text: str):
    # Match EMIT_MASKWRITE(0XF8000100, 0x0007F000U, 0x00028000U) (case-insensitive X and optional U)
    pat = re.compile(
        r"EMIT_MASKWRITE\(\s*(0[xX][0-9A-Fa-f]+)[uU]?\s*,\s*(0[xX][0-9A-Fa-f]+)[uU]?\s*,\s*(0[xX][0-9A-Fa-f]+)[uU]?\s*\)"
    )
    writes = {}
    for m in pat.finditer(text):
        addr = int(m.group(1), 16)
        mask = int(m.group(2), 16)
        val = int(m.group(3), 16)
        writes.setdefault(addr, []).append((mask, val))
    return writes


def audit(ps7_init_path: pathlib.Path):
    text = ps7_init_path.read_text(errors="replace")
    # Focus on silicon v3 (final production Zynq-7000) section if present
    v3_idx = text.find("ps7_pll_init_data_3_0")
    if v3_idx != -1:
        text_v3 = text[v3_idx:]
    else:
        text_v3 = text
    writes = parse_maskwrites(text_v3)
    assert writes, "No EMIT_MASKWRITE entries parsed from ps7_init.c!"

    def get_first(addr):
        vals = writes.get(addr, [])
        if not vals:
            raise AssertionError(f"Register {addr:#010x} was never written in ps7_init.c")
        return vals

    print("=== 1. PLL & CLOCKS (33.333333 MHz PS_CLK) ===")
    arm_pll = [v for m, v in get_first(0xF8000100) if m & 0x7F000][0]
    ddr_pll = [v for m, v in get_first(0xF8000104) if m & 0x7F000][0]
    io_pll = [v for m, v in get_first(0xF8000108) if m & 0x7F000][0]
    arm_fbdiv = (arm_pll >> 12) & 0x7F
    ddr_fbdiv = (ddr_pll >> 12) & 0x7F
    io_fbdiv = (io_pll >> 12) & 0x7F
    print(f"  ARM_PLL FBDIV = {arm_fbdiv} ({arm_fbdiv * 33.333333:.3f} MHz / 2 = {arm_fbdiv * 33.333333 / 2:.3f} MHz)")
    print(f"  DDR_PLL FBDIV = {ddr_fbdiv} ({ddr_fbdiv * 33.333333:.3f} MHz / 2 = {ddr_fbdiv * 33.333333 / 2:.3f} MHz)")
    print(f"  IO_PLL  FBDIV = {io_fbdiv} ({io_fbdiv * 33.333333:.3f} MHz)")
    assert arm_fbdiv == 40, f"Expected ARM_PLL FBDIV=40, got {arm_fbdiv}"
    assert ddr_fbdiv == 32, f"Expected DDR_PLL FBDIV=32, got {ddr_fbdiv}"
    assert io_fbdiv == 30, f"Expected IO_PLL FBDIV=30, got {io_fbdiv}"

    fclk0_val = get_first(0xF8000170)[0][1]
    div0 = (fclk0_val >> 8) & 0x3F
    div1 = (fclk0_val >> 20) & 0x3F
    src = (fclk0_val >> 4) & 0x3
    fclk0_mhz = (io_fbdiv * 33.333333) / (div0 * div1)
    print(f"  FPGA0_CLK_CTRL = {fclk0_val:#010x} (src={src}, div0={div0}, div1={div1} -> {fclk0_mhz:.3f} MHz)")
    assert div0 * div1 == 10, f"Expected FCLK0 div0*div1=10 (100 MHz), got {div0}*{div1}"

    print("\n=== 2. DDR3 CONTROLLER (1 GB, 32-bit, MT41J256M16 RE-125) ===")
    ddrc_ctrl = get_first(0xF8006000)[0][1]
    bus_width_bits = (ddrc_ctrl >> 2) & 0x3  # 00 = 32-bit, 01 = 16-bit
    print(f"  DDRC_CTRL (0xF8006000) = {ddrc_ctrl:#010x} (data_bus_width field={bus_width_bits} => {'32-bit' if bus_width_bits == 0 else '16-bit/OTHER'})")
    assert bus_width_bits == 0, f"Expected 32-bit DDR bus width (0), got {bus_width_bits}"
    for name, addr in [
        ("DDRC_DRAM_PARAM0", 0xF8006014),
        ("DDRC_DRAM_PARAM1", 0xF8006018),
        ("DDRC_ADDR_MAP0", 0xF8006024),
        ("DDRC_ADDR_MAP1", 0xF8006028),
    ]:
        print(f"  {name:18s} ({addr:#010x}) = {[hex(v) for _, v in get_first(addr)]}")

    print("\n=== 3. HP0 / HP1 AFI 64-BIT WIDTH ===")
    # On Zynq-7000, AFI_RDCHAN_CTRL (0xF8008000) & AFI_WRCHAN_CTRL (0xF8008014) bit 0:
    # 0 = 64-bit, 1 = 32-bit (reset default is 0 = 64-bit).
    for name, addr in [
        ("HP0_RDCHAN_CTRL", 0xF8008000),
        ("HP0_WRCHAN_CTRL", 0xF8008014),
        ("HP1_RDCHAN_CTRL", 0xF8009000),
        ("HP1_WRCHAN_CTRL", 0xF8009014),
    ]:
        entries = writes.get(addr, [])
        if not entries:
            print(f"  {name:16s} ({addr:#010x}): reset default (bit0=0 => 64-bit)")
        else:
            for mask, val in entries:
                width = "32-bit" if (val & 1) else "64-bit"
                print(f"  {name:16s} ({addr:#010x}): mask={mask:#x} val={val:#x} => {width}")
                assert (val & 1) == 0, f"{name} is NOT 64-bit!"

    print("\n=== 4. MIO PINMUX & VOLTAGE & SLEW ===")
    def check_mio(pin, label, exp_io_type, exp_slew, exp_l0, exp_l1, exp_l2, exp_l3):
        addr = 0xF8000700 + pin * 4
        v = get_first(addr)[0][1]
        io_type = (v >> 9) & 0x7  # 1=LVCMOS18, 3=LVCMOS33
        slew = "fast" if (v & 0x100) else "slow"
        l0, l1, l2, l3 = (v >> 1) & 1, (v >> 2) & 1, (v >> 3) & 3, (v >> 5) & 7
        print(f"  MIO{pin:02d} ({label:11s}): val={v:#010x} IO={io_type}({['?','1.8V','2.5V','3.3V'][io_type]}) slew={slew:4s} mux=({l0},{l1},{l2},{l3})")
        assert io_type == exp_io_type, f"MIO{pin} IO_TYPE mismatch: {io_type} != {exp_io_type}"
        assert slew == exp_slew, f"MIO{pin} slew mismatch: {slew} != {exp_slew}"
        assert (l0, l1, l2, l3) == (exp_l0, exp_l1, exp_l2, exp_l3), f"MIO{pin} mux mismatch: {(l0,l1,l2,l3)} != {(exp_l0,exp_l1,exp_l2,exp_l3)}"

    # Bank 500 (3.3V): MIO 1..6 must be GPIO (0,0,0,0), NOT QSPI (l0=1)
    check_mio(0, "PS_KEY1", 3, "slow", 0, 0, 0, 0)
    check_mio(1, "QSPI_OFF", 3, "slow", 0, 0, 0, 0)
    check_mio(6, "QSPI_OFF", 3, "slow", 0, 0, 0, 0)
    # Bank 501 (1.8V): ENET0 MIO16..27 (l0=1) & MDIO MIO52..53 (l3=4)
    check_mio(16, "ENET0_TXCLK", 1, "fast", 1, 0, 0, 0)
    check_mio(27, "ENET0_RXCTL", 1, "fast", 1, 0, 0, 0)
    check_mio(52, "ENET0_MDC", 1, "fast", 0, 0, 0, 4)
    check_mio(53, "ENET0_MDIO", 1, "fast", 0, 0, 0, 4)
    # USB0 MIO28..39 (l1=1 per UG585 Table 2-4) & USB Reset MIO46 (GPIO)
    check_mio(28, "USB0_D4", 1, "fast", 0, 1, 0, 0)
    check_mio(39, "USB0_D7", 1, "fast", 0, 1, 0, 0)
    check_mio(46, "USB_nRST", 1, "slow", 0, 0, 0, 0)
    # SDIO0 MIO40..45 (l3=4)
    check_mio(40, "SD0_CLK", 1, "fast", 0, 0, 0, 4)
    check_mio(45, "SD0_D3", 1, "fast", 0, 0, 0, 4)
    # UART1 MIO48..49 (l3=7)
    check_mio(48, "UART1_TX", 1, "slow", 0, 0, 0, 7)
    check_mio(49, "UART1_RX", 1, "slow", 0, 0, 0, 7)
    # PS_KEY2 MIO47, PS_LED1/2 MIO50..51 (GPIO)
    check_mio(47, "PS_KEY2", 1, "slow", 0, 0, 0, 0)
    check_mio(50, "PS_LED1", 1, "slow", 0, 0, 0, 0)
    check_mio(51, "PS_LED2", 1, "slow", 0, 0, 0, 0)

    print("\nPASS: All Mizar-Z7020 ps7_init.c register assertions succeeded!")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: audit_fsbl_ps7_init.py <ps7_init.c>")
    audit(pathlib.Path(sys.argv[1]))
