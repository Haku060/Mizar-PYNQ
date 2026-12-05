# U-Boot boot script for MicroPhase Mizar-Z7020 PYNQ 3.1.1 (SD card only; never touches QSPI/NAND)
# Compiled with: mkimage -C none -A arm -T script -d boot.cmd boot.scr

setenv fitimage_name image.ub
setenv fit_load_addr 0x10000000

echo "Mizar-Z7020 PYNQ 3.1.1 boot.scr: booting from mmc 0:1..."

if test -e mmc 0:1 /uEnv.txt; then
	echo "Loading /uEnv.txt from mmc 0:1..."
	fatload mmc 0:1 0x02080000 uEnv.txt
	env import -t 0x02080000 ${filesize}
	if test -n "${uenvcmd}"; then
		echo "Running uenvcmd..."
		run uenvcmd
	fi
fi

if test -e mmc 0:1 /${fitimage_name}; then
	echo "Loading /${fitimage_name} to ${fit_load_addr}..."
	fatload mmc 0:1 ${fit_load_addr} ${fitimage_name}
	bootm ${fit_load_addr}
fi

echo "ERROR: /${fitimage_name} not found on mmc 0:1"
