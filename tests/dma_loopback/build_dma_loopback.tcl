# Build Mizar-Z7020 AXI DMA Loopback test overlay (PYNQ 3.1.1 acceptance)
# Usage: vivado -mode batch -source build_dma_loopback.tcl -tclargs <out_dir>

if {[llength $argv] != 1} {
    error "usage: build_dma_loopback.tcl <out_dir>"
}
set out_dir [file normalize [lindex $argv 0]]
set script_dir [file dirname [file normalize [info script]]]
set repo_root [file normalize [file join $script_dir ../..]]
source [file join $repo_root board vivado mizar_ps7_preset.tcl]

file mkdir $out_dir
set proj_dir [file join $out_dir vivado_proj]
if {[file exists $proj_dir]} {
    file delete -force $proj_dir
}

set_param general.maxThreads 4
create_project dma_loopback $proj_dir -part xc7z020clg400-2 -force
set_property target_language Verilog [current_project]

create_bd_design dma_loopback
set ps [create_bd_cell -type ip -vlnv xilinx.com:ip:processing_system7:5.5 ps]
apply_mizar_z7020_ps7 $ps
# Single HP0 port is sufficient for loopback; keep 64-bit width matching FSBL
set_property -dict [list CONFIG.PCW_USE_S_AXI_HP1 {0} CONFIG.PCW_IRQ_F2P_INTR {0}] $ps

foreach intf {DDR FIXED_IO} {
    make_bd_intf_pins_external [get_bd_intf_pins ps/$intf]
    set_property name $intf [get_bd_intf_ports ${intf}_0]
}

set rst [create_bd_cell -type ip -vlnv xilinx.com:ip:proc_sys_reset:5.0 rst]
set one [create_bd_cell -type ip -vlnv xilinx.com:ip:xlconstant:1.1 one]
set_property -dict [list CONFIG.CONST_WIDTH 1 CONFIG.CONST_VAL 1] $one
connect_bd_net [get_bd_pins one/dout] [get_bd_pins rst/dcm_locked]
connect_bd_net [get_bd_pins ps/FCLK_RESET0_N] [get_bd_pins rst/ext_reset_in]

set dma [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_dma:7.1 dma_loopback]
set_property -dict [list \
    CONFIG.c_include_sg {0} \
    CONFIG.c_include_mm2s {1} \
    CONFIG.c_include_s2mm {1} \
    CONFIG.c_sg_length_width {23} \
    CONFIG.c_m_axi_mm2s_data_width {64} \
    CONFIG.c_m_axi_s2mm_data_width {64} \
    CONFIG.c_m_axis_mm2s_tdata_width {32} \
    CONFIG.c_s_axis_s2mm_tdata_width {32} \
    CONFIG.c_mm2s_burst_size {16} \
    CONFIG.c_s2mm_burst_size {16} \
] $dma

set fifo [create_bd_cell -type ip -vlnv xilinx.com:ip:axis_data_fifo:2.0 axis_fifo]
set_property -dict [list \
    CONFIG.FIFO_DEPTH {1024} \
    CONFIG.TDATA_NUM_BYTES {4} \
    CONFIG.HAS_TLAST {1} \
    CONFIG.HAS_TKEEP {1} \
] $fifo

set sc_ctrl [create_bd_cell -type ip -vlnv xilinx.com:ip:smartconnect:1.0 sc_ctrl]
set_property -dict [list CONFIG.NUM_SI {1} CONFIG.NUM_MI {1}] $sc_ctrl

set sc_data [create_bd_cell -type ip -vlnv xilinx.com:ip:smartconnect:1.0 sc_data]
set_property -dict [list CONFIG.NUM_SI {2} CONFIG.NUM_MI {1}] $sc_data

# Interfaces
connect_bd_intf_net [get_bd_intf_pins ps/M_AXI_GP0] [get_bd_intf_pins sc_ctrl/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins sc_ctrl/M00_AXI] [get_bd_intf_pins dma_loopback/S_AXI_LITE]

connect_bd_intf_net [get_bd_intf_pins dma_loopback/M_AXIS_MM2S] [get_bd_intf_pins axis_fifo/S_AXIS]
connect_bd_intf_net [get_bd_intf_pins axis_fifo/M_AXIS] [get_bd_intf_pins dma_loopback/S_AXIS_S2MM]

connect_bd_intf_net [get_bd_intf_pins dma_loopback/M_AXI_MM2S] [get_bd_intf_pins sc_data/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins dma_loopback/M_AXI_S2MM] [get_bd_intf_pins sc_data/S01_AXI]
connect_bd_intf_net [get_bd_intf_pins sc_data/M00_AXI] [get_bd_intf_pins ps/S_AXI_HP0]

# Addresses
assign_bd_address -offset 0x40400000 -range 64K -target_address_space [get_bd_addr_spaces ps/Data] [get_bd_addr_segs dma_loopback/S_AXI_LITE/Reg]
assign_bd_address [get_bd_addr_segs ps/S_AXI_HP0/HP0_DDR_LOWOCM] -target_address_space [get_bd_addr_spaces dma_loopback/Data_MM2S]
assign_bd_address [get_bd_addr_segs ps/S_AXI_HP0/HP0_DDR_LOWOCM] -target_address_space [get_bd_addr_spaces dma_loopback/Data_S2MM]

# Clocks & Resets (100 MHz FCLK0)
foreach pin {ps/M_AXI_GP0_ACLK ps/S_AXI_HP0_ACLK rst/slowest_sync_clk sc_ctrl/aclk sc_data/aclk \
             axis_fifo/s_axis_aclk dma_loopback/s_axi_lite_aclk dma_loopback/m_axi_mm2s_aclk dma_loopback/m_axi_s2mm_aclk} {
    connect_bd_net [get_bd_pins ps/FCLK_CLK0] [get_bd_pins $pin]
}
foreach pin {sc_ctrl/aresetn sc_data/aresetn axis_fifo/s_axis_aresetn dma_loopback/axi_resetn} {
    connect_bd_net [get_bd_pins rst/peripheral_aresetn] [get_bd_pins $pin]
}

validate_bd_design
save_bd_design

set bd [get_files dma_loopback.bd]
generate_target all $bd
add_files -norecurse [make_wrapper -files $bd -top]
set_property top dma_loopback_wrapper [current_fileset]
update_compile_order -fileset sources_1

launch_runs impl_1 -jobs 4 -to_step write_bitstream
wait_on_run impl_1
if {![string match "*Complete*" [get_property STATUS [get_runs impl_1]]]} {
    error "dma_loopback impl failed: [get_property STATUS [get_runs impl_1]]"
}

open_run impl_1
report_timing_summary -file [file join $out_dir route_timing.rpt]
report_utilization -file [file join $out_dir route_utilization.rpt]

set fclk [get_clocks -quiet clk_fpga_0]
if {[llength $fclk] != 1 || abs([get_property PERIOD $fclk] - 10.0) > 0.001} {
    error "Expected clk_fpga_0 at 100 MHz (10.0 ns)"
}
foreach delay {max min} {
    set paths [get_timing_paths -delay_type $delay -max_paths 1]
    set slack [get_property SLACK $paths]
    puts "DMA_LOOPBACK_${delay}_slack_ns=$slack"
    if {$slack < 0} {
        error "dma_loopback $delay timing failed: $slack ns"
    }
}

file copy -force [glob -directory [get_property DIRECTORY [get_runs impl_1]] *.bit] [file join $out_dir dma_loopback.bit]
set hwh [file join $proj_dir dma_loopback.gen sources_1 bd dma_loopback hw_handoff dma_loopback.hwh]
file copy -force $hwh [file join $out_dir dma_loopback.hwh]
puts "DMA_LOOPBACK_EXPORTED: $out_dir"
