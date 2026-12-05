# Mizar-Z7020 PYNQ 3.1.1 实体板分阶段验收清单

实测结果、命令和原始记录见 [实体板验收报告](BOARD_ACCEPTANCE.md)。首次启动历史记录和本轮补采日志分别标记。

## 离线静态检查（已完成）

- [x] 原厂 `Mizar_7020-2.4.img` 只读拆包、DTB/IKCONFIG/FSBL 审计与 SHA-256 归档
- [x] 官方 `pynq_z2_v3.1.1.zip` 下载校验、内核配置（`REALTEK_PHY`/`MACB`/`USB_CHIPIDEA`/`SDHCI_OF_ARASAN`/`CMA=128M`/`FPGA_MGR_ZYNQ_FPGA`）核验
- [x] Mizar `mizar_base.xsa` 与 Vitis 2026.1 `fsbl.elf` 生成，`ps7_init.c` 寄存器静态审计通过（80/80 DDRC 写入与原厂逐位一致，PLL/FCLK0/HP0 64-bit/MIO/MDIO/USB0/SD0/UART1/QSPI=OFF 全通）
- [x] Mizar U-Boot (`xilinx-v2024.1`) 交叉编译与 `BOOT.BIN` 打包通过（确认内嵌 `MicroPhase Mizar-Z7020` DTB）
- [x] Mizar Linux DTB 编译、`image.ub` 与 `boot.scr`（uncompressed）打包及正/反向静态检查全部通过
- [x] 官方 `zImage`、`zocl.ko`、全部 `libxrt*.so.2.17.0` 逐字节无改动校验通过
- [x] 清除全部 PYNQ-Z2 专属 `.bit` 与 `BaseOverlay` 自启动逻辑，主机单元测试验证 `pynq/ps.py` 拒绝静默回退 50 MHz
- [x] 最终镜像 `fsck.vfat -n` 与 `e2fsck -fn` 零错误通过，总新增磁盘占用 ~11.8 GiB（< 20 GiB）
- [x] `dma_loopback`（100 MHz WNS `+3.379 ns`）与现有 Vivado 2026.1 `attention.hwh` 均通过镜像内 `pynqmetadata 0.1.8` 解析校验

---

## 阶段 A：冷启动、串口、内存与存储

- [ ] **已启动，首次 UART 原始日志待补** A1：使用备用 MicroSD 卡上电启动，UART1 (`115200n8`) 完整输出 U-Boot 与 Linux 启动日志
- [ ] **历史通过，U-Boot 原始日志待补** A2：U-Boot 显示 `Model: MicroPhase Mizar-Z7020`、`DRAM: 1 GiB` 并自动执行 `/boot.scr` 加载 `/image.ub`
- [x] **实板核验** A3：Linux 成功挂载 `/dev/mmcblk0p2`，`uname -r` 为 `6.6.10-xilinx-v2024.1-g3c0eca68c652`
- [x] **实板核验** A4：`free -h` 显示总内存 ~1 GiB（~900+ MiB 可用 + 128 MiB CMA），`grep -i cma /proc/meminfo` 显示 `CmaTotal: 131072 kB`
- [x] **实板核验** A5：`cat /proc/device-tree/chosen/pynq_board` 输出 `Mizar-Z7020`，且开机无任何自动加载 PYNQ-Z2 bitstream 报错
- [x] **实板核验** A6：确认 QSPI Flash 未被探测或修改（`cat /proc/mtd` 为空或无 QSPI 设备）

## 阶段 B：网络、USB、XRT/`zocl` 与时钟校准

- [x] **实板核验** B1：千兆以太网 `eth0` 正常识别 RTL8211E（MDIO 地址 1），DHCP 或 `192.168.2.99` 可 `ping`/SSH 连通，收发包零丢包
- [ ] **已见根集线器，外设枚举和传输待测** B2：USB0 Host（短接 `J5` 后插 U 盘/外设）在 `lsusb` 与 `dmesg` 正常枚举
- [x] **实板核验** B3：`lsmod | grep zocl` 存在，`/dev/dri/renderD128` 与 `/sys/class/fpga_manager/fpga0/firmware` 均存在
- [x] **实板核验** B4：Python PYNQ 3.1.1 环境核验：
  ```bash
  source /etc/profile.d/pynq_venv.sh
  source /etc/profile.d/xrt_setup.sh
  python3 -c 'import pynq, numpy; print(pynq.__version__, numpy.__version__, pynq.Clocks.cpu_mhz, pynq.Clocks.fclk0_mhz)'
  ```
  预期：`pynq` 为 `3.1.1`，`cpu_mhz ≈ 666.667`，`fclk0_mhz ≈ 100.000`
- [x] **实板核验** B5：设置 `pynq.Clocks.fclk0_mhz = 100.0` 后读取 SLCR `0xF8000170` 确认 `div0 * div1 == 10`（真实 100 MHz，而非 66.667 MHz）

## 阶段 C：DMA Loopback 平台验收

- [x] **实板核验** C1：在板上执行预置的 DMA Loopback 测试：
  ```bash
  source /etc/profile.d/xrt_setup.sh
  cd /home/xilinx/mizar_tests/dma_loopback
  sudo -n -E /usr/local/share/pynq-venv/bin/python3 test_dma_loopback.py --bit dma_loopback.bit
  ```
  预期：DT/SLCR 时钟交叉校验通过、`pynq.allocate()` 分配 32-bit 物理地址成功、64 B / 4 KiB / 64 KiB / 1 MiB 全部位精确通过并打印 `PASS`

## 阶段 D：Attention F7/F7 兼容性与回归验收

- [ ] **待验收** D1：将冻结的 `Attention_F7_Mizar`（含 `attention.bit`/`attention.hwh`/`smoke/`/`full/`）复制到新系统用户目录，用 `/home/xilinx/mizar_tests/attention_f7/validate_board_pynq3.py` 跑 1 帧冒烟：
  ```bash
  sudo -n -E /usr/local/share/pynq-venv/bin/python3 /home/xilinx/mizar_tests/attention_f7/validate_board_pynq3.py smoke --bit attention.bit
  ```
  预期：`FCLK0 100.000 MHz (DT+SLCR verified)` 且 `PASS board frames=1 outputs=256`
- [ ] **待验收** D2：运行完整 9,482 帧冻结回归：
  ```bash
  sudo -n -E /usr/local/share/pynq-venv/bin/python3 /home/xilinx/mizar_tests/attention_f7/validate_board_pynq3.py full --bit attention.bit
  ```
  预期：`PASS board frames=9482 outputs=2427392`
- [x] **实板核验** D3：使用 `Attention_F7_Batch_Mizar` 配合 `batch_board_pynq3.py` 跑 `bench` 与 `fixed`（batch=1024）模式，确认 64-bit HP0 DMA 吞吐率、PL 周期计数器（真实 100 MHz）与位型 100% 匹配
- [ ] **9090 已响应，登录和稳定性待测** D4：Jupyter Lab Web 访问（`http://<board-ip>:9090` 或默认端口）与稳定性复测
