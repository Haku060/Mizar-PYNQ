# Mizar-Z7020 PYNQ 3.1.1 启动与故障排查指南

> **安全红线**：请务必使用**全新的备用 MicroSD 卡（≥ 16 GB，Class 10/U1+）**进行烧录测试。严禁烧写当前正在运行随机验证的原厂 SD 卡，严禁修改板载 QSPI Flash。

## 1. 烧录备用 SD 卡（由用户人工核对盘符后执行）

1. 先校验镜像 SHA-256：
   ```bash
   cd ~/workspace/Mizar-PYNQ/build/release
   sha256sum -c SHA256SUMS --ignore-missing
   ```
2. 插入**备用** MicroSD 卡，使用 `lsblk` 确认其设备名（例如 `/dev/sdX` 或 `/dev/mmcblkX`，务必反复核对容量，切勿误选系统盘或 Windows 盘），卸载已挂载分区后烧录：
   ```bash
   sudo umount /dev/sdX* 2>/dev/null || true
   sudo dd if=mizar_z7020_pynq_v3.1.1.img of=/dev/sdX bs=4M status=progress conv=fsync
   sync
   ```
3. 确认 Mizar-Z7020 拨码开关 `J1` 处于 **SD 启动模式**，连接板载 USB-UART（CP2102，串口参数 `115200 8N1`，无流控），再插入备用 SD 卡上电。

## 2. 预期启动串口日志轨迹

1. **FSBL（Vitis 2026.1）**：在 UART1 输出启动横幅（若构建为默认非 verbose 模式可能直接静默加载 U-Boot 并跳转）。
2. **U-Boot（2024.01，Mizar-Z7020）**：
   - 打印 `Model: MicroPhase Mizar-Z7020`、`DRAM: 1 GiB`、`MMC: mmc@e0100000: 0`。
   - `distro_bootcmd` 自动在 `mmc 0:1` 找到 `/boot.scr`，输出 `Mizar-Z7020 PYNQ 3.1.1 boot.scr: booting from mmc 0:1...`，将 `/image.ub` 加载至 `0x10000000` 并 `bootm`。
3. **Linux Kernel（`6.6.10-xilinx-v2024.1`）**：
   - `OF: fdt: Machine model: MicroPhase Mizar-Z7020`
   - `Memory:` 显示可用内存 ~1024 MB，`Reserved memory: ... cma` 显示 128 MiB CMA。
   - `macb e000b000.ethernet eth0: Cadence GEM ...` 且探测到 `RTL8211E` PHY（地址 1）。
   - `mmc0: SDHCI controller on e0100000.mmc` 挂载 `/dev/mmcblk0p2`。
   - `zocl` 模块加载，生成 `/dev/dri/renderD128`；`fpga_manager fpga0: Xilinx Zynq FPGA Manager registered`。
4. **登录与网络**：
   - 串口登录用户/密码默认同官方 PYNQ：`xilinx` / `xilinx`（`sudo` 同密码）。
   - 默认主机名 `mizar-pynq`，网卡 `eth0` 开启 DHCP，并带静态备用地址 `eth0:1 = 192.168.2.99/24`。
   - 首次启动时 `resizefs.service` 会自动扩展 ext4 分区至整张 SD 卡并创建 512 MB swap。

## 3. 故障排查手册

| 现象 | 可能根因 | 排查步骤 |
| --- | --- | --- |
| **上电串口完全无输出** | ① 拨码开关非 SD 模式；② SD 卡未烧录正确或接触不良；③ 波特率非 115200；④ FSBL 阶段挂起 | 核对拨码开关 `J1`；检查 `dmesg` 确认 CP2102 串口设备 `/dev/ttyUSB*`；用另一终端确认 115200 8N1；检查 `p1` 分区是否含 `BOOT.BIN`。 |
| **卡在 U-Boot 命令行，未自动加载 `image.ub`** | `boot_targets` 顺序或 `boot.scr` 未命中 | 在 U-Boot 串口手动执行：<br>`mmc dev 0; fatls mmc 0:1`<br>`fatload mmc 0:1 0x10000000 image.ub; bootm 0x10000000`<br>检查 `printenv boot_targets` 与 `modeboot`。 |
| **U-Boot 显示 `DRAM: 512 MiB` 而非 `1 GiB`** | 烧录了错误镜像或旧 `BOOT.BIN` | 检查 `p1/REVISION` 与 `BOOT.BIN` SHA-256。 |
| **Linux 启动后无串口输出（U-Boot 正常）** | DTB `stdout-path`/`bootargs` 或 `serial0` 别名不匹配 | 在 U-Boot 中 `fdt addr` 检查 FIT 内 `fdt-0` 的 `/chosen/bootargs` 是否含 `console=ttyPS0,115200`，确认 `serial@e0001000` 为 `okay`。 |
| **内核卡在 `Waiting for root device /dev/mmcblk0p2`** | SD0 频率或卡检测异常 | 在 U-Boot 确认 `mmc part` 能看到分区 1 和 2；若某张 SD 卡在 100 MHz SDIO 下不稳定，可在 `mizar-z7020.dts` 的 `sdhci0` 添加 `max-frequency = <50000000>;` 后重跑 `scripts/build_fit_boot.sh` 与 `assemble_image.sh`。 |
| **网口 `eth0` Link Up 但无法 ping / PHY 未识别** | RTL8211E RGMII 延时模式差异 | 检查 `dmesg \| grep -iE 'macb\|phy\|rtl8211'` 与 `ethtool eth0`；若发现 RX/TX 丢包，按原理图第 8 页（`Tx No Delay`）在 `mizar-z7020.dts` 中尝试将 `phy-mode` 从 `"rgmii-id"` 调整为 `"rgmii-txid"` 或 `"rgmii-rxid"` 并重编 DTB（无需重编内核）。 |
| **`ls /dev/dri/renderD128` 不存在或 `pynq.allocate()` 报 XRT 错误** | `zocl.ko` 未加载或 DTB `zyxclmm_drm` 未匹配 | 执行 `lsmod \| grep zocl`、`sudo modprobe zocl`、`dmesg \| grep -i zocl`、`ls /proc/device-tree/axi/zyxclmm_drm`。 |
| **`pynq.Clocks` 抛出 `RuntimeError`** | 设备树缺少 `ps-clk-frequency` 节点（设计上拒绝静默回退 50 MHz） | 检查 `ls -l /proc/device-tree/axi/slcr@f8000000/clkc@100/ps-clk-frequency` 并核对 `image.ub` SHA-256。 |
| **USB Host 设备无法枚举** | 跳线帽 `J5` 未短接供电，或 USB 复位极性问题 | 按用户手册第 26 页检查板卡 `J5` 跳线帽（Host 模式需短接供 5V VBUS）；查看 `dmesg \| grep -iE 'usb\|ulpi\|ci_hdrc'`。 |
