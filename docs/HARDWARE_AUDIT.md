# Mizar-Z7020 硬件审计与启动链核对报告

## 1. 硬件参数交叉核对（原理图 Rev 1.1 × Part4 Linux Demo × 原厂 2.4 镜像 × 新版 FSBL）

| 项目 | 核实值 | 核对来源与勘误说明 |
| --- | --- | --- |
| **FPGA 器件** | `xc7z020clg400-2` | 原理图、`Mizar_Z7_7Z020.xdc`、手册规格表、Part4 工程一致。注：手册第 13 页正文误写 `XC7Z015-2CLG485I`。 |
| **PS_CLK 晶振** | **`33.333333 MHz`**（Bank500 `E7`） | 原理图、原厂 2.4 镜像 DTB (`0x1fca055`) 与 FSBL PLL 均一致：`ARM_PLL FBDIV=40`（CPU 666.667 MHz）、`DDR_PLL FBDIV=32`（DDR 533.333 MHz）、`IO_PLL FBDIV=30`（1000 MHz）。 |
| **PL_CLK 晶振** | `50 MHz`（Bank35 `H16`） | 原理图与 `Mizar_Z7_7Z020.xdc` 一致。注：手册正文误写为 Bank13 `Y14`。 |
| **DDR3** | **1 GiB，32-bit**（2×16-bit，`0x00000000..0x3FFFFFFF`），`MT41J256M16 RE-125`（DDR3-1066F, CL=7, CWL=6） | 原理图第 7 页（A0..A14 15-bit 行地址）、原厂 `petalinux_usb/ps7_init.c` 与本项目新生成的 Vitis 2026.1 `fsbl_ps7_init.c` 的 **80 条 DDRC 寄存器写入逐位 100% 一致**。 |
| **Bank 500 电压** | `LVCMOS 3.3V`（MIO 0..15） | 原理图 `VCCO_MIO0_500`。 |
| **Bank 501 电压** | `LVCMOS 1.8V`（MIO 16..53） | 原理图 `VCCO_MIO1_501`。 |
| **UART** | `UART1`（`MIO 48..49`，`0xe0001000`，经 `TXS0102` 接 `CP2102`，`115200n8`） | `UART0` 禁用；FSBL `STDOUT_BASEADDRESS=0xe0001000`；U-Boot 与 Linux DTB 均配置 `serial0 = &uart1`。 |
| **SDIO** | `SD0`（`MIO 40..45`，经 `TXS02612` 1.8V↔3.3V 转换，100 MHz，`fast` slew） | **无 CD/WP/PWR 引脚**（`MIO 47` 为 `PS_KEY2`）。FSBL `XPAR_XSDPS_0_HAS_CD=0`，U-Boot/Linux DTB 设置 `broken-cd; disable-wp; xlnx,has-cd=<0>`。 |
| **Ethernet** | `ENET0`：`MIO 16..27`（RGMII）+ **`MIO 52..53`（MDIO）**，`fast` slew；`RTL8211E-VL` | 原理图第 8 页明确标注 **`PHY Address: 001` (`reg=<1>`)**、`1.8V RGMII`、`RESET_N` 接 `PS_POR_B`（无 GPIO 复位脚，因此移除了 PYNQ-Z2 的 `enet-reset = MIO 9`）。注：`IC_homework` 引用的 `doGain.tcl` 禁用了 MDIO 且为 `slow` slew，不适用于整板 BSP。 |
| **USB OTG** | `USB0`：`MIO 28..39`（ULPI `USB3320C-EZK`，`fast` slew）+ 复位 **`MIO 46` (`OTG_nRST`)** | **重大手册勘误**：用户手册表 3-7 误写 `OTG_NRST` 为 `MIO8`；原理图、`petalinux_usb_bd.tcl` 与原厂 2.4 镜像 DTB 三方一致证实为 **`MIO 46`**。 |
| **QSPI Flash** | `W25Q256FVEI`（`MIO 1..6`） | **在 FSBL、U-Boot、Linux DTB 与 `boot.scr` 中全部禁用**，严格不触碰板载 QSPI。 |
| **PS-PL AXI HP** | `S_AXI_HP0` / `S_AXI_HP1` 均为 **64-bit**，`FCLK0 = 100.0 MHz` (`div0=5, div1=2`) | 因 PYNQ 3.1.1 的 `set_axi_port_width()` 不支持 Zynq-7000，必须由 FSBL 初始化为 64-bit 以支持 `attention_batch` 64-bit DMA。 |

## 2. FSBL `ps7_init.c` 静态审计结果

由 `scripts/audit_fsbl_ps7_init.py` 对 Vitis 2026.1 实际编译进 `fsbl.elf` 的 `ps7_init.c` 进行逐寄存器校验，全部通过：
- `ARM_PLL_CTRL (0xF8000100)`: `FBDIV=40`（`666.667 MHz`）
- `DDR_PLL_CTRL (0xF8000104)`: `FBDIV=32`（`533.333 MHz`）
- `IO_PLL_CTRL  (0xF8000108)`: `FBDIV=30`（`1000.000 MHz`）
- `FPGA0_CLK_CTRL (0xF8000170)`: `0x00200500`（`src=0`, `div0=5`, `div1=2` → `100.000 MHz`）
- `DDRC_CTRL (0xF8006000)`: `0x00000080`（32-bit 总线），80 条 DDRC 写入与原厂 `petalinux_usb/ps7_init.c` **完全一致**
- `HP0`/`HP1` `AFI_RDCHAN_CTRL`/`AFI_WRCHAN_CTRL`: 保持 64-bit（bit0=0）
- `MIO 0..53`: 电压标准（Bank500 3.3V / Bank501 1.8V）、mux 与 slew 全部与原理图匹配；`MIO 1..6` 为 GPIO（QSPI 关闭）。

## 3. PYNQ 3.1.1 时钟 Bug 根因与修复验证

官方 PYNQ 3.1.1 的 `pynq/ps.py` 中 `_ClocksZynq.DEFAULT_SRC_CLK_MHZ = 50.0` 仍硬编码为 50 MHz，未读取设备树。在 Mizar 的 33.333 MHz 晶振上会导致 `1.5×` 比例误差（设 100 MHz 实际输出 66.667 MHz，真实 100 MHz 错报 150 MHz）。

`board/patches/pynq_ps_clk_dt.patch` 已彻底移除 `DEFAULT_SRC_CLK_MHZ = 50.0`：
- 严格从 `/proc/device-tree/axi/slcr@f8000000/clkc@100/ps-clk-frequency`（兼查 `amba` 路径）读取真实晶振频率；
- 若设备树节点缺失、字节数非 4 或超出 `20..60 MHz` 范围，**立即抛出 `RuntimeError`，绝不静默回退至 50 MHz**；
- `VALID_CLOCK_DIV_PRODUCTS` 排除 0 分频，`get_pll_mhz()` 校验 SLCR `PLL_FDIV != 0`。

## 4. PYNQ-Z2 专属启动项清除核查

- `bootpy.service` → `/usr/local/bin/bootpy.sh` → `/boot/boot.py`：已将 FAT 分区的 `boot.py` 替换为安全空脚本（不再导入 `BaseOverlay('base.bit')`）。
- 已彻底删除 rootfs 内的 `pynq/overlays/base`（`base.bit`）与 `pynq/overlays/logictools`（`logictools.bit`），扫描 `/usr/local/share/pynq-venv` 与 `/home/xilinx` 确认残留 Z2 `.bit` 数量为 **0**。
- `BOOT.BIN` 仅包含 `fsbl.elf` + `u-boot.elf`，不固化任何 PL bitstream。
- `clear_pl_statefile.service`、`jupyter.service`、`resizefs.service` 均经审计不涉及任何 PYNQ-Z2 硬件，予以保留。
