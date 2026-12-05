# Build minimal Mizar-Z7020 hardware platform (.xsa) for FSBL generation
# Usage: vivado -mode batch -source build_mizar_base.tcl -tclargs <out_dir>

if {[llength $argv] != 1} {
    error "usage: build_mizar_base.tcl <out_dir>"
}
set out_dir [file normalize [lindex $argv 0]]
set script_dir [file dirname [file normalize [info script]]]
source [file join $script_dir mizar_ps7_preset.tcl]

file mkdir $out_dir
set proj_dir [file join $out_dir vivado_proj]
if {[file exists $proj_dir]} {
    file delete -force $proj_dir
}

set_param general.maxThreads 4
create_project mizar_base $proj_dir -part xc7z020clg400-2 -force
set_property target_language Verilog [current_project]

create_bd_design mizar_base
set ps [create_bd_cell -type ip -vlnv xilinx.com:ip:processing_system7:5.5 ps]
apply_mizar_z7020_ps7 $ps

foreach intf {DDR FIXED_IO} {
    make_bd_intf_pins_external [get_bd_intf_pins ps/$intf]
    set_property name $intf [get_bd_intf_ports ${intf}_0]
}

# Connect FCLK_CLK0 to enabled AXI master/slave clock pins so BD validates cleanly
connect_bd_net [get_bd_pins ps/FCLK_CLK0] [get_bd_pins ps/M_AXI_GP0_ACLK]
connect_bd_net [get_bd_pins ps/FCLK_CLK0] [get_bd_pins ps/S_AXI_HP0_ACLK]
connect_bd_net [get_bd_pins ps/FCLK_CLK0] [get_bd_pins ps/S_AXI_HP1_ACLK]

validate_bd_design
save_bd_design

# Verify critical resolved properties before exporting XSA
proc assert_prop {obj prop expected} {
    set actual [get_property $prop $obj]
    if {$actual ne $expected} {
        error "Property assertion failed: $prop = '$actual' (expected '$expected')"
    }
    puts "VERIFIED $prop = $actual"
}

assert_prop $ps CONFIG.PCW_ARMPLL_CTRL_FBDIV 40
assert_prop $ps CONFIG.PCW_DDRPLL_CTRL_FBDIV 32
assert_prop $ps CONFIG.PCW_IOPLL_CTRL_FBDIV 30
assert_prop $ps CONFIG.PCW_FCLK0_PERIPHERAL_DIVISOR0 5
assert_prop $ps CONFIG.PCW_FCLK0_PERIPHERAL_DIVISOR1 2
assert_prop $ps CONFIG.PCW_ENET0_GRP_MDIO_ENABLE 1
assert_prop $ps CONFIG.PCW_ENET0_GRP_MDIO_IO {MIO 52 .. 53}
assert_prop $ps CONFIG.PCW_USB0_PERIPHERAL_ENABLE 1
assert_prop $ps CONFIG.PCW_USB0_RESET_IO {MIO 46}
assert_prop $ps CONFIG.PCW_SD0_PERIPHERAL_ENABLE 1
assert_prop $ps CONFIG.PCW_SD0_GRP_CD_ENABLE 0
assert_prop $ps CONFIG.PCW_UART1_PERIPHERAL_ENABLE 1
assert_prop $ps CONFIG.PCW_UART1_UART1_IO {MIO 48 .. 49}
assert_prop $ps CONFIG.PCW_QSPI_PERIPHERAL_ENABLE 0
assert_prop $ps CONFIG.PCW_UIPARAM_DDR_PARTNO {MT41J256M16 RE-125}
assert_prop $ps CONFIG.PCW_UIPARAM_DDR_BUS_WIDTH {32 Bit}
assert_prop $ps CONFIG.PCW_DDR_RAM_HIGHADDR {0x3FFFFFFF}
assert_prop $ps CONFIG.PCW_S_AXI_HP0_DATA_WIDTH 64
assert_prop $ps CONFIG.PCW_S_AXI_HP1_DATA_WIDTH 64

set bd [get_files mizar_base.bd]
generate_target all $bd
add_files -norecurse [make_wrapper -files $bd -top]
set_property top mizar_base_wrapper [current_fileset]
update_compile_order -fileset sources_1

write_bd_tcl -force [file join $out_dir mizar_base_bd_exported.tcl]
write_hw_platform -fixed -force -file [file join $out_dir mizar_base.xsa]

puts "MIZAR_BASE_XSA_READY: [file join $out_dir mizar_base.xsa]"
