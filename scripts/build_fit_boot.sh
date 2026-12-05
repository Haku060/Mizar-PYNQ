#!/usr/bin/env bash
# Compile Mizar-Z7020 Linux DTB, repack FIT image.ub with untouched official zImage,
# and compile Mizar SD-only boot.scr.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ZIMAGE_SRC="${REPO_ROOT}/build/z2_audit/extracted/zImage"
BOOT_OUT="${REPO_ROOT}/build/boot"
DOCKER_IMG="${DOCKER_IMG:-mizar-pynq-builder:ubuntu22.04}"

if [[ ! -f "${ZIMAGE_SRC}" ]]; then
    echo "ERROR: Missing untouched official zImage at ${ZIMAGE_SRC}" >&2
    exit 1
fi

mkdir -p "${BOOT_OUT}"
ZIMAGE_SHA_BEFORE="$(sha256sum "${ZIMAGE_SRC}" | awk '{print $1}')"
cp -f "${ZIMAGE_SRC}" "${BOOT_OUT}/zImage"
cp -f "${REPO_ROOT}/board/dts/mizar-z7020.dts" "${BOOT_OUT}/mizar-z7020.dts"
cp -f "${REPO_ROOT}/board/dts/image_mizar.its" "${BOOT_OUT}/image_mizar.its"
cp -f "${REPO_ROOT}/board/dts/boot.cmd" "${BOOT_OUT}/boot.cmd"

docker run --rm \
    -u "$(id -u):$(id -g)" \
    -v "${REPO_ROOT}:/work" \
    -w /work/build/boot \
    "${DOCKER_IMG}" \
    bash -exc '
        # Compile DTB with symbols (-@) so dynamic device-tree overlays work cleanly
        dtc -@ -I dts -O dtb -o system.dtb mizar-z7020.dts
        # Repack FIT image.ub using untouched official zImage + Mizar system.dtb
        mkimage -f image_mizar.its image.ub
        # Compile Mizar SD-only boot.scr (uncompressed U-Boot script!)
        mkimage -C none -A arm -T script -n "Mizar-Z7020 boot script" -d boot.cmd boot.scr
        mkimage -l boot.scr | grep -q "uncompressed"
        # Verify FIT integrity and extract kernel-0 back out to prove byte-for-byte preservation
        dumpimage -l image.ub
        dumpimage -T flat_dt -p 0 -o zImage.verify image.ub
        dumpimage -T flat_dt -p 1 -o system.dtb.verify image.ub
        dtc -I dtb -O dts -o system.verify.dts system.dtb.verify 2>/dev/null
    '

# Verify byte-for-byte zImage preservation
ZIMAGE_SHA_AFTER="$(sha256sum "${BOOT_OUT}/zImage.verify" | awk '{print $1}')"
if [[ "${ZIMAGE_SHA_BEFORE}" != "${ZIMAGE_SHA_AFTER}" ]]; then
    echo "ERROR: zImage SHA-256 mismatch! before=${ZIMAGE_SHA_BEFORE} after=${ZIMAGE_SHA_AFTER}" >&2
    exit 1
fi
echo "VERIFIED zImage byte-for-byte identical: ${ZIMAGE_SHA_AFTER}"

# Static audit of compiled Mizar DTB
python3 - "${BOOT_OUT}/system.verify.dts" <<'PY'
import pathlib, re, sys
dts = pathlib.Path(sys.argv[1]).read_text()

checks = [
    ('board model', 'model = "MicroPhase Mizar-Z7020";'),
    ('pynq_board', 'pynq_board = "Mizar-Z7020";'),
    ('33.333 MHz PS_CLK', 'ps-clk-frequency = <0x1fca055>;'),
    ('1 GiB DDR3', 'reg = <0x00 0x40000000>;'),
    ('UART1 serial0 alias', 'serial0 = "/axi/serial@e0001000";'),
    ('stdout-path', 'stdout-path = "serial0:115200n8";'),
    ('RTL8211E PHY addr 1', 'ethernet-phy@1'),
    ('SD0 broken-cd', 'broken-cd;'),
    ('SD0 has-cd=0', 'xlnx,has-cd = <0x00>;'),
    ('USB0 host mode', 'dr_mode = "host";'),
    ('USB0 ulpi-phy', 'compatible = "ulpi-phy";'),
    ('XRT zocl node', 'compatible = "xlnx,zocl";'),
    ('FPGA Manager region', 'compatible = "fpga-region";'),
    ('UIO fabric node', 'compatible = "generic-uio";'),
    ('CMA 128M bootargs', 'cma=128M'),
    ('console ttyPS0', 'console=ttyPS0,115200'),
]
for label, needle in checks:
    assert needle in dts, f"DTB static audit FAILED: missing {label} ({needle!r})"
    print(f"  [OK] {label}")

# Negative assertions (no PYNQ-Z2 leftovers!)
for bad_label, bad in [
    ('PYNQ-Z2 board name', 'Pynq-Z2'),
    ('50 MHz PS_CLK', '0x2faf080'),
    ('512 MiB DDR', 'reg = <0x00 0x20000000>;'),
    ('Z2 enet-reset MIO9', 'enet-reset ='),
    ('Z2 audio-codec-ctrl', 'audio-codec-ctrl'),
    ('Z2 qspi-boot partition', 'qspi-boot'),
    ('Z2 UART0 alias', 'serial0 = "/axi/serial@e0000000";'),
]:
    assert bad not in dts, f"DTB static audit FAILED: forbidden Z2 item present: {bad_label} ({bad!r})"
    print(f"  [OK] absent: {bad_label}")

# Verify uart0 & qspi are disabled and uart1 is okay
def node_block(name):
    m = re.search(rf"{re.escape(name)}\s*\{{(.*?)\n\t\t\}};", dts, re.S)
    assert m, f"Node {name} not found"
    return m.group(1)

assert 'status = "disabled";' in node_block("serial@e0000000"), "UART0 must be disabled"
assert 'status = "okay";' in node_block("serial@e0001000"), "UART1 must be okay"
assert 'status = "disabled";' in node_block("spi@e000d000"), "QSPI must be disabled"
assert 'status = "disabled";' in node_block("i2c@e0004000"), "I2C0 must be disabled"
assert 'status = "disabled";' in node_block("i2c@e0005000"), "I2C1 must be disabled"
print("PASS: Mizar-Z7020 compiled DTB passed all positive and negative static checks!")
PY

rm -f "${BOOT_OUT}/zImage.verify" "${BOOT_OUT}/system.dtb.verify" "${BOOT_OUT}/system.verify.dts"
sha256sum "${BOOT_OUT}/BOOT.BIN" "${BOOT_OUT}/image.ub" "${BOOT_OUT}/boot.scr" "${BOOT_OUT}/system.dtb" "${BOOT_OUT}/zImage"
