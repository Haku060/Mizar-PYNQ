#!/usr/bin/env bash
# End-to-end reproducible build script for MicroPhase Mizar-Z7020 PYNQ 3.1.1 SD image.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VIVADO="${VIVADO:-/home/haku/tools/Xilinx/2026.1/Vivado/bin/vivado}"
VITIS="${VITIS:-/home/haku/tools/Xilinx/2026.1/Vitis/bin/vitis}"
Z2_URL="https://download.amd.com/opendownload/pynq/pynq_z2_v3.1.1.zip"
Z2_ZIP="${REPO_ROOT}/downloads/pynq_z2_v3.1.1.zip"
Z2_ZIP_SHA256="d7774bb6c56b79ea67e4dbfadca443c51ae6152b8c71799e79dd81e4782d6b03"

echo "[1/7] Ensure Docker builder image..."
docker build -t mizar-pynq-builder:ubuntu22.04 "${REPO_ROOT}/board/docker"

echo "[2/7] Ensure official PYNQ-Z2 v3.1.1 base archive..."
mkdir -p "${REPO_ROOT}/downloads"
if [[ ! -f "${Z2_ZIP}" ]]; then
    curl -L --fail --retry 3 -C - -o "${Z2_ZIP}" "${Z2_URL}"
fi
echo "${Z2_ZIP_SHA256}  ${Z2_ZIP}" | sha256sum -c -

echo "[3/7] Extract official zImage from base image if not present..."
if [[ ! -f "${REPO_ROOT}/build/z2_audit/extracted/zImage" ]]; then
    mkdir -p "${REPO_ROOT}/build/z2_audit/extracted"
    unzip -o -d "${REPO_ROOT}/build/z2_audit" "${Z2_ZIP}"
    docker run --rm -u "$(id -u):$(id -g)" -v "${REPO_ROOT}:/work" mizar-pynq-builder:ubuntu22.04 bash -ec '
        dd if=/work/build/z2_audit/pynq_z2_v3.1.1.img of=/work/build/z2_audit/extracted/p1.fat bs=512 skip=8 count=266240 status=none
        mcopy -i /work/build/z2_audit/extracted/p1.fat ::/image.ub /work/build/z2_audit/extracted/image.ub
        rm -f /work/build/z2_audit/extracted/p1.fat
        dumpimage -T flat_dt -p 0 -o /work/build/z2_audit/extracted/zImage /work/build/z2_audit/extracted/image.ub
    '
fi

echo "[4/7] Build Mizar-Z7020 XSA & FSBL + audit ps7_init.c..."
"${VIVADO}" -mode batch -nojournal -log "${REPO_ROOT}/build/vivado_xsa.log" \
    -source "${REPO_ROOT}/board/vivado/build_mizar_base.tcl" \
    -tclargs "${REPO_ROOT}/build/xsa"
"${VITIS}" -s "${REPO_ROOT}/board/fsbl/build_fsbl.py" \
    "${REPO_ROOT}/build/xsa/mizar_base.xsa" \
    "${REPO_ROOT}/build/fsbl"
python3 "${REPO_ROOT}/scripts/audit_fsbl_ps7_init.py" "${REPO_ROOT}/build/fsbl/fsbl_ps7_init.c"

echo "[5/7] Build Mizar-Z7020 U-Boot (xilinx-v2024.1) & BOOT.BIN..."
bash "${REPO_ROOT}/scripts/build_uboot.sh"

echo "[6/7] Build Mizar-Z7020 DTB, FIT image.ub, boot.scr & DMA Loopback overlay..."
bash "${REPO_ROOT}/scripts/build_fit_boot.sh"
if [[ ! -f "${REPO_ROOT}/build/dma_loopback/dma_loopback.bit" ]]; then
    "${VIVADO}" -mode batch -nojournal -log "${REPO_ROOT}/build/vivado_dma_loopback.log" \
        -source "${REPO_ROOT}/tests/dma_loopback/build_dma_loopback.tcl" \
        -tclargs "${REPO_ROOT}/build/dma_loopback"
fi

echo "[7/7] Assemble final flashable Mizar-Z7020 PYNQ 3.1.1 SD image & run fsck/SHA256 checks..."
bash "${REPO_ROOT}/scripts/assemble_image.sh"
