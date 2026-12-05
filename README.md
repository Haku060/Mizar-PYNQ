# Mizar-Z7020 PYNQ 3.1.1 Minimal Board Port

[实体板验收报告及原始日志](docs/BOARD_ACCEPTANCE.md) · [验收清单](docs/ACCEPTANCE_CHECKLIST.md)

为实体 **MicroPhase Mizar-Z7020 (`xc7z020clg400-2`)** 构建的独立可启动、可复现、低磁盘占用的 **PYNQ 3.1.1 (Carlisle)** SD 卡镜像工程。

> **重要声明**：镜像构建与静态检查通过**不等同于**实体板移植验收通过。所有需在实体板上验证的项目均已在 [docs/ACCEPTANCE_CHECKLIST.md](docs/ACCEPTANCE_CHECKLIST.md) 中明确标注为 **待验收**。

## 版本锁定与组件复用矩阵

| 组件 | 锁定版本 / 来源 | 策略 |
| --- | --- | --- |
| 基础镜像 | 官方 `pynq_z2_v3.1.1.zip` (`d7774bb6c56b79ea...`, 1.79 GiB) | 底座 |
| Linux Kernel (`zImage`) | `6.6.10-xilinx-v2024.1-g3c0eca68c652` | **逐字节原样复用** |
| 内核模块 & `zocl.ko` | 官方 rootfs (`/lib/modules/.../updates/zocl.ko`) | **逐字节原样复用** |
| XRT 运行时 | `202410.2.17.0` (`libxrt*.so.2.17.0`) | **逐字节原样复用** |
| Ubuntu Rootfs + PYNQ | Ubuntu 22.04 ARM32 + `pynq 3.1.1` + `pynqmetadata 0.1.8` | 最小补丁（修复时钟 DT 读取、清除 Z2 bitstream、更新板名） |
| 硬件平台 (XSA) & FSBL | `Vivado 2026.1` + `Vitis 2026.1` (`mizar_ps7_preset.tcl`) | 独立重编（80 条 DDRC 寄存器写入与原厂逐位一致） |
| U-Boot | `Xilinx/u-boot-xlnx` `xilinx-v2024.1` (`684585acb001e161320720b349ad572aedfc24bd`) | 独立交叉编译（UART1 / 33.333 MHz / 1 GiB / SD0 无 CD / 禁 QSPI） |
| `BOOT.BIN` | `Bootgen v2026.1` (`fsbl.elf` + `u-boot.elf`，无 Z2 bitstream) | 重新打包 |
| Linux DTB & `image.ub` | `board/dts/mizar-z7020.dts` (`dtc 1.6.1`) + `mkimage` | 重建 DTB 并与原版 `zImage` 重新打包 FIT |

## 目录结构

```text
Mizar-PYNQ/
├── board/
│   ├── docker/Dockerfile             # 精简 Ubuntu 22.04 构建容器（~828 MiB）
│   ├── vivado/
│   │   ├── mizar_ps7_preset.tcl      # 经原理图/原厂/镜像三方核对的权威 Mizar PS7 配置
│   │   └── build_mizar_base.tcl      # 导出 mizar_base.xsa（含 18 项属性断言）
│   ├── fsbl/
│   │   ├── build_fsbl.py             # Vitis 2026.1 独立生成并编译 fsbl.elf
│   │   └── boot.bif                  # BOOT.BIN 打包定义（fsbl.elf + u-boot.elf）
│   ├── uboot/
│   │   ├── zynq-mizar-z7020.dts      # U-Boot 板级设备树
│   │   └── mizar_z7020.cfg           # U-Boot Kconfig 裁剪片段
│   ├── dts/
│   │   ├── mizar-z7020.dts           # Linux 6.6 板级设备树（33.333 MHz / 1 GiB / UART1 / zocl）
│   │   ├── image_mizar.its           # FIT 打包描述文件
│   │   ├── boot.cmd                  # Mizar SD-only 启动脚本（不触碰 QSPI/NAND）
│   │   └── boot.py                   # 安全空操作 boot.py（禁止加载 PYNQ-Z2 base.bit）
│   └── patches/
│       └── pynq_ps_clk_dt.patch      # 修复 pynq/ps.py 硬编码 50 MHz 问题（禁止静默回退）
├── scripts/
│   ├── audit_fsbl_ps7_init.py        # FSBL ps7_init.c 寄存器级静态审计脚本
│   ├── build_uboot.sh                # 交叉编译 U-Boot 并打包 BOOT.BIN
│   ├── build_fit_boot.sh             # 编译 DTB、重打包 image.ub/boot.scr 并做静态审计
│   ├── assemble_image.sh             # 组装最终 SD 镜像并执行 fsck + SHA-256 校验
│   └── build_all.sh                  # 一键端到端可复现构建入口
├── tests/
│   ├── dma_loopback/                 # 100 MHz AXI DMA Loopback 测试工程与验收脚本
│   └── attention_f7/                 # Attention F7/F7 的 PYNQ 3.1.1 兼容验证程序
└── docs/
    ├── HARDWARE_AUDIT.md             # 硬件参数核对与原厂手册勘误记录
    ├── BOOT_AND_TROUBLESHOOTING.md   # 烧录、串口启动与故障排查指南
    ├── ACCEPTANCE_CHECKLIST.md       # 实体板分阶段验收清单（全部待验收）
    └── SHA256_MANIFEST.md            # 全链路 SHA-256 校验与逐字节保留记录
```

## 一键复现构建

需要本机已安装 Vivado/Vitis 2026.1 及 Docker，磁盘剩余空间 ≥ 15 GiB（实测全流程新增占用约 **11.8 GiB**）：

```bash
bash scripts/build_all.sh
```

最终产出位于 `build/release/mizar_z7020_pynq_v3.1.1.img` 及 `build/release/SHA256SUMS`。
镜像内部已在 `/home/xilinx/mizar_tests/` 预置 `dma_loopback`（含 `.bit`/`.hwh`/测试脚本）及 `attention_f7`（PYNQ 3.1.1 兼容版验证脚本）。
