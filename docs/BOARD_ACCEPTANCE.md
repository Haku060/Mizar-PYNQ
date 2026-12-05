# Mizar-Z7020 PYNQ 3.1.1 实板验收

镜像由构建提交 `48e11f2` 生成。本轮重新计算 `build/release/mizar_z7020_pynq_v3.1.1.img` 的 SHA-256，得到 `0d85d0bc5021b95a43ee0a7e3f53ac789fe0d4fba6214b2c84fea04afd28e105`。本轮通过 SSH/SCP 在已烧录的 SD 卡上取证，保留原有启动介质和系统配置。

| 检查 | 状态 | 证据 |
|---|---|---|
| FSBL → U-Boot → Linux → rootfs 从 SD 首次启动 | 历史实体板验收通过 | 已实际登录当前系统。首次启动 UART 原始记录未找到，早期引导输出仍待归档 |
| 系统、DDR3、SD、CMA | 本轮核验 | Linux 6.6.10、Ubuntu 22.04、ARMv7 双核、1,023,020 KiB MemTotal、128 MiB CMA。根文件系统挂载于 29 GiB SD 分区，支持历史已扩容的记录 |
| Python 与 XRT | 本轮核验 | Python 3.10.4、NumPy 1.21.5、PYNQ 3.1.1，`zocl`、DRM renderD128、XRT EmbeddedDevice 和 FPGA manager 可用 |
| CPU、FCLK0 | 本轮核验 | DT PS_CLK 为 33,333,333 Hz。ARM PLL FBDIV 40、分频 2 得 666.667 MHz；IO PLL FBDIV 30、FCLK0 分频积 10 得 100.000 MHz。当前 Attention Overlay 和新下载的 DMA Overlay 均核验为 100 MHz |
| 千兆 Ethernet | 本轮核验 | 1,000 Mb/s、全双工、20 次 ping 零丢包，SSH/SCP 已完成实际传输 |
| USB0 | 部分取证 | 历史记录 USB3320 PHY 初始化通过。本轮见 Linux 根集线器，USB 外设枚举和实际数据传输待取证 |
| Jupyter | 部分取证 | 服务 active，板内 9090 返回 HTTP 302；浏览器登录和长时使用待验收 |
| QSPI | 本轮只读核验 | `/proc/mtd` 无设备条目 |
| DMA Loopback | 本轮重跑通过 | 64 B、4 KiB、64 KiB、1 MiB 全部逐位通过；本轮 1 MiB 为 279.2 MB/s。历史报告约 297.6 MB/s，未发现该次原始输出 |
| Attention | 本轮核查批量 Overlay 日志及接续测试 | PYNQ 3.1.1 批量 Overlay 冒烟有板端日志，历史 9,482 帧、2,427,392 输出逐位通过。独立单帧 Overlay 在新版的专项原始日志待取证 |

本轮日志均来自当前板卡。板上 RTC 时间与开发机不一致，历史顺序依据备份来源、原始日志及 checkpoint 继承关系。Attention 测试、随机服务、数值覆盖和性能对照由 Attention 仓库的 `docs/MIZAR_HANDOFF.md` 维护。

[SSH 环境及设备原始记录](../reports/board-acceptance/platform-inventory.log) · [网络原始记录](../reports/board-acceptance/platform-ping.log) · [回环原始记录](../reports/board-acceptance/platform-loopback-sourced.log)

非交互 SSH 下，先加载 XRT 环境，再执行 PYNQ。省略环境脚本时，实测 PYNQ 报 `No Devices Found`。

```bash
ssh mizar 'source /etc/profile.d/xrt_setup.sh; cd ~/mizar_tests/dma_loopback; sudo -n -E /usr/local/share/pynq-venv/bin/python3 test_dma_loopback.py --bit dma_loopback.bit'
```

Loopback 下载前需确认 Attention 随机服务已经安全停止。
