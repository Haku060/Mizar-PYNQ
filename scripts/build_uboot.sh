#!/usr/bin/env bash
# Cross-compile U-Boot (u-boot-xlnx xilinx-v2024.1) for MicroPhase Mizar-Z7020
# and package BOOT.BIN (fsbl.elf + u-boot.elf) using local Vitis 2026.1 bootgen.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UBOOT_SRC="${REPO_ROOT}/build/u-boot-xlnx"
UBOOT_OUT="${REPO_ROOT}/build/uboot"
FSBL_ELF="${REPO_ROOT}/build/fsbl/fsbl.elf"
BOOTGEN="${BOOTGEN:-/home/haku/tools/Xilinx/2026.1/Vitis/bin/bootgen}"
DOCKER_IMG="${DOCKER_IMG:-mizar-pynq-builder:ubuntu22.04}"

if [[ ! -d "${UBOOT_SRC}/.git" ]]; then
    git clone --depth 1 --branch xilinx-v2024.1 https://github.com/Xilinx/u-boot-xlnx.git "${UBOOT_SRC}"
fi
if [[ ! -f "${FSBL_ELF}" ]]; then
    echo "ERROR: Missing ${FSBL_ELF}. Build FSBL first." >&2
    exit 1
fi

mkdir -p "${UBOOT_OUT}"

# Copy Mizar DTS into u-boot-xlnx tree and register in arch/arm/dts/Makefile idempotently
cp -f "${REPO_ROOT}/board/uboot/zynq-mizar-z7020.dts" "${UBOOT_SRC}/arch/arm/dts/zynq-mizar-z7020.dts"
if ! grep -q "zynq-mizar-z7020.dtb" "${UBOOT_SRC}/arch/arm/dts/Makefile"; then
    python3 - "${UBOOT_SRC}/arch/arm/dts/Makefile" <<'PY'
import pathlib, sys
p = pathlib.Path(sys.argv[1])
txt = p.read_text()
target = "\tzynq-zybo.dtb \\\n"
assert target in txt, "Expected zynq-zybo.dtb entry in arch/arm/dts/Makefile"
p.write_text(txt.replace(target, target + "\tzynq-mizar-z7020.dtb \\\n", 1))
PY
fi

# Cross-compile inside reproducible Ubuntu 22.04 container
docker run --rm \
    -u "$(id -u):$(id -g)" \
    -v "${REPO_ROOT}:/work" \
    -w /work/build/u-boot-xlnx \
    "${DOCKER_IMG}" \
    bash -exc '
        export ARCH=arm
        export CROSS_COMPILE=arm-linux-gnueabihf-
        rm -rf /work/build/uboot/obj
        mkdir -p /work/build/uboot/obj
        make O=/work/build/uboot/obj xilinx_zynq_virt_defconfig
        ./scripts/kconfig/merge_config.sh -m -O /work/build/uboot/obj \
            /work/build/uboot/obj/.config \
            /work/board/uboot/mizar_z7020.cfg
        make O=/work/build/uboot/obj olddefconfig
        make O=/work/build/uboot/obj -j"$(nproc)" u-boot.elf u-boot.dtb tools
        cp -f /work/build/uboot/obj/u-boot.elf /work/build/uboot/u-boot.elf
        cp -f /work/build/uboot/obj/u-boot.dtb /work/build/uboot/u-boot.dtb
        cp -f /work/build/uboot/obj/.config /work/build/uboot/uboot.config
    '

# Static audit of compiled u-boot.elf & u-boot.dtb
python3 - "${UBOOT_OUT}/u-boot.elf" "${UBOOT_OUT}/u-boot.dtb" <<'PY'
import pathlib, sys
elf = pathlib.Path(sys.argv[1]).read_bytes()
dtb = pathlib.Path(sys.argv[2]).read_bytes()
assert b"MicroPhase Mizar-Z7020" in dtb, "Mizar board model missing from u-boot.dtb"
assert b"MicroPhase Mizar-Z7020" in elf, "u-boot.dtb was NOT embedded in u-boot.elf!"
assert b"U-Boot 2024.01" in elf or b"U-Boot 2023" in elf or b"U-Boot 2024" in elf, "Unexpected U-Boot version"
print(f"VERIFIED u-boot.elf ({len(elf)} bytes) contains embedded Mizar-Z7020 DTB ({len(dtb)} bytes)")
PY

# Package BOOT.BIN using local Vitis 2026.1 bootgen
mkdir -p "${REPO_ROOT}/build/boot"
cp -f "${FSBL_ELF}" "${REPO_ROOT}/build/boot/fsbl.elf"
cp -f "${UBOOT_OUT}/u-boot.elf" "${REPO_ROOT}/build/boot/u-boot.elf"
cp -f "${REPO_ROOT}/board/fsbl/boot.bif" "${REPO_ROOT}/build/boot/boot.bif"
(cd "${REPO_ROOT}/build/boot" && "${BOOTGEN}" -arch zynq -image boot.bif -o i BOOT.BIN -w on)

ls -lh "${REPO_ROOT}/build/boot/BOOT.BIN"
sha256sum "${REPO_ROOT}/build/boot/BOOT.BIN" "${FSBL_ELF}" "${UBOOT_OUT}/u-boot.elf"
