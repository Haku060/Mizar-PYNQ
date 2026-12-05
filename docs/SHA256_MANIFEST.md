# SHA-256 校验与逐字节保留清单

## 1. 上游与原厂只读输入文件

| 文件 | 大小 | SHA-256 |
| --- | ---: | --- |
| 原厂 `Mizar_7020-2.4.img` | 5,502,332,928 B | `2690287e605ebf31621fcf444b3dd1ee6e6ded40d17c5518a45dd64cb34cd27b` |
| 原厂 `Mizar_7020-2.4.img` 内 `BOOT.BIN` | 4,595,936 B | `3207e221b51fc805ac447605b8d5070072692c0fc6f84279a8ba38d127bd93a9` |
| 原厂 `Mizar_7020-2.4.img` 内 `image.ub` | 4,566,352 B | `2df108a8c3ed3f756d8e4915f7a76506080400cf63c543ebe4b34547ef5a1c36` |
| 官方 `pynq_z2_v3.1.1.zip` | 1,926,017,023 B | `d7774bb6c56b79ea67e4dbfadca443c51ae6152b8c71799e79dd81e4782d6b03` |
| 官方 Z2 `p1/BOOT.BIN`（替换前） | 1,165,852 B | `3bf9c24025a489926fd76872754977c5954e2ab25c91957373386e1f20915af6` |
| 官方 Z2 `p1/image.ub`（替换前） | 7,147,780 B | `8e380cb96c2803e1d5d1c46b1f2f8e505b4c31dcf24d68da4669be7502c6bbae` |
| 官方 Z2 `p1/boot.scr`（替换前） | 3,473 B | `3b9b939dfab95e26e69855ab23fc84e6e2ab9431ab71998aece3db7f2a8c37cd` |
| 官方 Z2 `p1/boot.py`（替换前） | 991 B | `b2653ef809c3271231c78772342c2be728d39686a877d3c6fe8cdabfd4ac1d42` |

## 2. 逐字节保留的核心官方组件（修改前 == 修改后）

| 组件 | 路径 | 修改前 SHA-256 | 修改后 SHA-256（最终镜像内回读） | 状态 |
| --- | --- | --- | --- | --- |
| Linux 6.6.10 `zImage` | `p1/image.ub -> kernel-0` | `ac0d9e8f1ecec09112d4f4989d926092ecf4209fd7f72b946785f32f6540afee` | `ac0d9e8f1ecec09112d4f4989d926092ecf4209fd7f72b946785f32f6540afee` | **一致** |
| `zocl.ko` | `/lib/modules/6.6.10-xilinx-v2024.1-g3c0eca68c652/updates/zocl.ko` | `0f91878472748af7338f178d66dc57b5ee9253cb67f0cae82919cf727552cca7` | `0f91878472748af7338f178d66dc57b5ee9253cb67f0cae82919cf727552cca7` | **一致** |
| `libxrt++.so.2.17.0` | `/usr/lib/libxrt++.so.2.17.0` | `93a94a74f797bd9c5ca490dccff8542bfd52f7181231b57b46f6780d03a4059e` | `93a94a74f797bd9c5ca490dccff8542bfd52f7181231b57b46f6780d03a4059e` | **一致** |
| `libxrt_core.so.2.17.0` | `/usr/lib/libxrt_core.so.2.17.0` | `1a94490c1bb21415224d18bc75441347844669c6a3822ddc48934d09a34b9653` | `1a94490c1bb21415224d18bc75441347844669c6a3822ddc48934d09a34b9653` | **一致** |
| `libxrt_coreutil.so.2.17.0` | `/usr/lib/libxrt_coreutil.so.2.17.0` | `6fc828e1b8183e72ad3fb8b5eb7ced03c7726aa134547ccac09d1e9664bf3ed7` | `6fc828e1b8183e72ad3fb8b5eb7ced03c7726aa134547ccac09d1e9664bf3ed7` | **一致** |
| `libxrt_hwemu.so.2.17.0` | `/usr/lib/libxrt_hwemu.so.2.17.0` | `fec677d5b5a3a86b2bc88cf05dc79fe30307309923f16e789cbce3d8e8a05441` | `fec677d5b5a3a86b2bc88cf05dc79fe30307309923f16e789cbce3d8e8a05441` | **一致** |
| `libxrt_swemu.so.2.17.0` | `/usr/lib/libxrt_swemu.so.2.17.0` | `20f2dbb0216561c914ac0c4ca5346f50e2c17296b35f7f2743e71ebf76cb3ab8` | `20f2dbb0216561c914ac0c4ca5346f50e2c17296b35f7f2743e71ebf76cb3ab8` | **一致** |

## 3. 本次构建产出（Mizar-Z7020 PYNQ 3.1.1）

| 产出文件 | 路径 | SHA-256 |
| --- | --- | --- |
| **可烧录 SD 镜像** | `build/release/mizar_z7020_pynq_v3.1.1.img` | `0d85d0bc5021b95a43ee0a7e3f53ac789fe0d4fba6214b2c84fea04afd28e105` |
| `BOOT.BIN` | `build/boot/BOOT.BIN` | `88c58b3eea1ed800bf3ffa2ac4251e9171c7186e3b290011460bcab6ce2796bc` |
| `fsbl.elf` | `build/fsbl/fsbl.elf` | `bcbc365a931b562b5d3b194c286fc69de5deffefd70f6382e206a64a936200b2` |
| `u-boot.elf` | `build/uboot/u-boot.elf` | `d768115d775dd417474af6c15cbf4b3ed397a87b0cbb00c43cb4360a31aee3bd` |
| `image.ub` | `build/boot/image.ub` | `a8d6dfbd63346970ac46ec3a3827f75592e56b44303fdfc0c317ae4ee0e8ac24` |
| `boot.scr` | `build/boot/boot.scr` | `a473a2e31bfca102c73b1b93d549d59c4c9cd634771d7042a0a8ea0a1b9427fd` |
| `system.dtb` | `build/boot/system.dtb` | `f85fa1e03c939cbb117f6ef7cf5572b043cea1e65e665309b3e8acf054eceef6` |
| `dma_loopback.bit` | `build/dma_loopback/dma_loopback.bit` | `2815d93e518de36ee86b79d10e4d1358f4cd8e06330a75fe5f3c50e69958facd` |
| `dma_loopback.hwh` | `build/dma_loopback/dma_loopback.hwh` | `c7e593bc08b4b31cfa4170f39bd9716acdef498734ff54c5bf7473dcb1bcf18f` |
