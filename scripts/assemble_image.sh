#!/usr/bin/env bash
# Assemble standalone flashable Mizar-Z7020 PYNQ 3.1.1 SD card image from official pynq_z2_v3.1.1.zip
# Preserves official Linux 6.6.10 zImage, kernel modules, zocl.ko, and XRT byte-for-byte.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
Z2_ZIP="${REPO_ROOT}/downloads/pynq_z2_v3.1.1.zip"
Z2_UNPACKED="${REPO_ROOT}/build/z2_audit/pynq_z2_v3.1.1.img"
REL_DIR="${REPO_ROOT}/build/release"
OUT_IMG="${REL_DIR}/mizar_z7020_pynq_v3.1.1.img"
BOOT_DIR="${REPO_ROOT}/build/boot"
DOCKER_IMG="${DOCKER_IMG:-mizar-pynq-builder:ubuntu22.04}"

mkdir -p "${REL_DIR}"

# Reuse already-unpacked Z2 image in-place to avoid duplicating 7.8 GiB on disk
if [[ "${1:-}" == "--from-zip" ]]; then
    rm -f "${OUT_IMG}"
    unzip -o -p "${Z2_ZIP}" pynq_z2_v3.1.1.img > "${OUT_IMG}"
elif [[ -f "${Z2_UNPACKED}" ]]; then
    echo "Moving unpacked Z2 base image into release workspace (saves 7.8 GiB disk)..."
    mv -f "${Z2_UNPACKED}" "${OUT_IMG}"
elif [[ ! -f "${OUT_IMG}" ]]; then
    if [[ ! -f "${Z2_ZIP}" ]]; then
        echo "ERROR: Missing ${Z2_ZIP}" >&2
        exit 1
    fi
    unzip -o -p "${Z2_ZIP}" pynq_z2_v3.1.1.img > "${OUT_IMG}"
else
    echo "Using existing ${OUT_IMG}..."
fi

# Confirm required boot artifacts exist
for f in BOOT.BIN image.ub boot.scr system.dtb zImage; do
    if [[ ! -f "${BOOT_DIR}/${f}" ]]; then
        echo "ERROR: Missing ${BOOT_DIR}/${f}" >&2
        exit 1
    fi
done

docker run --rm --privileged \
    -v "${REPO_ROOT}:/work" \
    "${DOCKER_IMG}" \
    bash -exc '
        IMG=/work/build/release/mizar_z7020_pynq_v3.1.1.img
        BOOT=/work/build/boot
        MNT_P1=/tmp/mizar_p1
        MNT_P2=/tmp/mizar_p2
        mkdir -p "$MNT_P1" "$MNT_P2"

        cleanup() {
            sync
            mountpoint -q "$MNT_P1" && umount "$MNT_P1" || true
            mountpoint -q "$MNT_P2" && umount "$MNT_P2" || true
            [ -n "${LOOP_DEV:-}" ] && losetup -d "$LOOP_DEV" || true
        }
        trap cleanup EXIT

        echo "=== 1. UPDATE & FSCK FAT32 BOOT PARTITION (p1) ==="
        LOOP_DEV=$(losetup --find --show --offset $((8*512)) --sizelimit $((266240*512)) "$IMG")
        mount -t vfat "$LOOP_DEV" "$MNT_P1"
        cp -f "$BOOT/BOOT.BIN" "$MNT_P1/BOOT.BIN"
        cp -f "$BOOT/image.ub" "$MNT_P1/image.ub"
        cp -f "$BOOT/boot.scr" "$MNT_P1/boot.scr"
        cp -f /work/board/dts/boot.py "$MNT_P1/boot.py"
        cat > "$MNT_P1/REVISION" <<REV
Board: MicroPhase Mizar-Z7020 (xc7z020clg400-2, 1GiB DDR3, 33.333333 MHz PS_CLK)
Base:  PYNQ 3.1.1 (Carlisle, upstream pynq_z2_v3.1.1.zip, Linux 6.6.10-xilinx-v2024.1, XRT 202410.2.17.0)
Boot:  Mizar FSBL (Vitis 2026.1) + U-Boot (u-boot-xlnx xilinx-v2024.1) + Mizar DTB
Build: $(date -u +%Y-%m-%dT%H:%M:%SZ)
REV
        ls -la "$MNT_P1"
        umount "$MNT_P1"
        sync
        fsck.vfat -n "$LOOP_DEV"
        # Static boot-chain check on p1
        mount -o ro "$LOOP_DEV" "$MNT_P1"
        cmp "$BOOT/BOOT.BIN" "$MNT_P1/BOOT.BIN"
        cmp "$BOOT/image.ub" "$MNT_P1/image.ub"
        cmp "$BOOT/boot.scr" "$MNT_P1/boot.scr"
        dumpimage -T flat_dt -p 0 -o /tmp/zImage.final "$MNT_P1/image.ub" >/dev/null
        FINAL_ZIMG_SHA=$(sha256sum /tmp/zImage.final | awk "{print \$1}")
        ORIG_ZIMG_SHA=$(sha256sum /work/build/z2_audit/extracted/zImage | awk "{print \$1}")
        [ "$FINAL_ZIMG_SHA" = "$ORIG_ZIMG_SHA" ]
        echo "[CHECK OK] Final IMG image.ub kernel-0 matches official zImage byte-for-byte ($FINAL_ZIMG_SHA)!"
        ! grep -qi "BaseOverlay" "$MNT_P1/boot.py"
        echo "[CHECK OK] Final IMG p1/boot.py contains no PYNQ-Z2 BaseOverlay!"
        umount "$MNT_P1"
        losetup -d "$LOOP_DEV"
        LOOP_DEV=""

        echo "=== 2. UPDATE & FSCK EXT4 ROOTFS PARTITION (p2) ==="
        LOOP_DEV=$(losetup --find --show --offset $((268288*512)) --sizelimit $((16015520*512)) "$IMG")
        mount -t ext4 "$LOOP_DEV" "$MNT_P2"

        # Record pre-patch SHA-256 of zocl.ko and XRT libraries
        sha256sum "$MNT_P2/lib/modules/6.6.10-xilinx-v2024.1-g3c0eca68c652/updates/zocl.ko" > /tmp/xrt_before.sha256
        find "$MNT_P2/usr/lib" -maxdepth 1 -name "libxrt*.so*" -type f | sort | xargs sha256sum >> /tmp/xrt_before.sha256

        # Apply strict DT+SLCR clock patch to pynq/ps.py (no silent 50 MHz fallback)
        PS_PY="$MNT_P2/usr/local/share/pynq-venv/lib/python3.10/site-packages/pynq/ps.py"
        patch --batch --forward "$PS_PY" < /work/board/patches/pynq_ps_clk_dt.patch
        rm -f "$MNT_P2/usr/local/share/pynq-venv/lib/python3.10/site-packages/pynq/__pycache__"/ps.*.pyc

        # Unit-test the patched ps.py logic directly
        python3 - "$PS_PY" <<PY
import pathlib, struct, tempfile, types, sys
ps_src = pathlib.Path(sys.argv[1]).read_text()
assert "DEFAULT_SRC_CLK_MHZ = 50.0" not in ps_src, "Hardcoded 50 MHz fallback still present!"
assert "refusing to silently fall back to 50.0 MHz" in ps_src

# Execute module in isolated namespace to test _ClocksZynq._read_dt_ps_clk_mhz and divisor math
ns = {"__name__": "pynq.ps_test"}
exec(compile(ps_src, sys.argv[1], "exec"), ns)
CZ = ns["_ClocksZynq"]

# 1. Missing DT path must raise RuntimeError (no silent 50 MHz fallback)
orig_paths = CZ.DT_PS_CLK_PATHS
CZ.DT_PS_CLK_PATHS = ("/nonexistent/ps-clk-frequency",)
try:
    CZ._read_dt_ps_clk_mhz()
    raise AssertionError("Expected RuntimeError when DT node is missing!")
except RuntimeError as exc:
    assert "50.0 MHz" in str(exc)
    print("[TEST OK] Missing DT ps-clk-frequency raises RuntimeError:", exc)

# 2. Valid 33.333333 MHz DT node must return exact 33.333333 MHz
with tempfile.TemporaryDirectory() as td:
    dt_file = pathlib.Path(td) / "ps-clk-frequency"
    dt_file.write_bytes(struct.pack(">I", 33333333))
    CZ.DT_PS_CLK_PATHS = (str(dt_file),)
    mhz = CZ._read_dt_ps_clk_mhz()
    assert abs(mhz - 33.333333) < 1e-6, f"Got {mhz}"
    print(f"[TEST OK] DT 33333333 Hz -> {mhz:.6f} MHz")

    # Verify divisor selection at 100 MHz on 1000 MHz IO_PLL (30 * 33.333333)
    dummy = object.__new__(CZ)
    d0, d1 = dummy._get_2_divisors(mhz * 30, 100.0, 6, 6)
    assert d0 * d1 == 10, f"Expected div0*div1=10 for 100 MHz, got {d0}*{d1}={d0*d1}"
    print(f"[TEST OK] 100 MHz target on 1000 MHz IO_PLL -> div0={d0}, div1={d1} (actual={mhz*30/(d0*d1):.6f} MHz)")
CZ.DT_PS_CLK_PATHS = orig_paths
PY

        # Remove ALL PYNQ-Z2 exclusive bitstreams and overlays
        rm -rf "$MNT_P2/usr/local/share/pynq-venv/lib/python3.10/site-packages/pynq/overlays/base"
        rm -rf "$MNT_P2/usr/local/share/pynq-venv/lib/python3.10/site-packages/pynq/overlays/logictools"
        # Verify zero .bit files remain in pynq-venv or /home/xilinx (before copying Mizar tests)
        LEFTOVER_BITS=$(find "$MNT_P2/usr/local/share/pynq-venv" "$MNT_P2/home/xilinx" -name "*.bit" 2>/dev/null || true)
        if [ -n "$LEFTOVER_BITS" ]; then
            echo "ERROR: Leftover Z2 bitstreams found: $LEFTOVER_BITS" >&2
            exit 1
        fi
        echo "[CHECK OK] Zero PYNQ-Z2 .bit files remain in rootfs!"

        # Update hostname & board environment cleanly
        echo "mizar-pynq" > "$MNT_P2/etc/hostname"
        cat > "$MNT_P2/etc/hosts" <<HOSTS
127.0.0.1    localhost
127.0.1.1    mizar-pynq
HOSTS
        if ! grep -q "^BOARD=" "$MNT_P2/etc/environment"; then
            echo "BOARD=Mizar-Z7020" >> "$MNT_P2/etc/environment"
        fi

        # Stage Mizar-Z7020 acceptance tests on rootfs (/home/xilinx/mizar_tests)
        mkdir -p "$MNT_P2/home/xilinx/mizar_tests/dma_loopback" "$MNT_P2/home/xilinx/mizar_tests/attention_f7"
        cp -f /work/build/dma_loopback/dma_loopback.bit "$MNT_P2/home/xilinx/mizar_tests/dma_loopback/"
        cp -f /work/build/dma_loopback/dma_loopback.hwh "$MNT_P2/home/xilinx/mizar_tests/dma_loopback/"
        cp -f /work/tests/dma_loopback/test_dma_loopback.py "$MNT_P2/home/xilinx/mizar_tests/dma_loopback/"
        cp -f /work/tests/attention_f7/validate_board_pynq3.py "$MNT_P2/home/xilinx/mizar_tests/attention_f7/"
        cp -f /work/tests/attention_f7/batch_board_pynq3.py "$MNT_P2/home/xilinx/mizar_tests/attention_f7/"
        chown -R 1000:1000 "$MNT_P2/home/xilinx/mizar_tests"

        # Verify zocl.ko and XRT libraries are 100% untouched byte-for-byte
        sha256sum "$MNT_P2/lib/modules/6.6.10-xilinx-v2024.1-g3c0eca68c652/updates/zocl.ko" > /tmp/xrt_after.sha256
        find "$MNT_P2/usr/lib" -maxdepth 1 -name "libxrt*.so*" -type f | sort | xargs sha256sum >> /tmp/xrt_after.sha256
        diff -u /tmp/xrt_before.sha256 /tmp/xrt_after.sha256
        cp -f /tmp/xrt_after.sha256 /work/build/release/xrt_zocl_preserved.sha256
        echo "[CHECK OK] zocl.ko and all XRT shared libraries preserved byte-for-byte!"

        umount "$MNT_P2"
        sync

        echo "=== 3. EXT4 FILESYSTEM INTEGRITY CHECK (e2fsck) ==="
        e2fsck -fn "$LOOP_DEV"
        losetup -d "$LOOP_DEV"
        LOOP_DEV=""
    '

# Generate SHA256SUMS for final deliverable artifacts
echo "Computing final SHA-256 checksums..."
(
    cd "${REL_DIR}"
    sha256sum mizar_z7020_pynq_v3.1.1.img > SHA256SUMS
    cd "${BOOT_DIR}"
    sha256sum BOOT.BIN image.ub boot.scr system.dtb zImage >> "${REL_DIR}/SHA256SUMS"
    cd "${REPO_ROOT}/build/dma_loopback"
    sha256sum dma_loopback.bit dma_loopback.hwh >> "${REL_DIR}/SHA256SUMS"
)
cat "${REL_DIR}/SHA256SUMS"
df -h / /home
du -sh "${REPO_ROOT}" "${REPO_ROOT}/downloads" "${REPO_ROOT}/build"
