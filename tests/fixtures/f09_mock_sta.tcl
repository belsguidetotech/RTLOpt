# Tcl execution harness only: emulate the command surface without claiming STA.
set root [lindex $argv 0]
set mode [lindex $argv 1]
set hook [lindex $argv 2]
set ::env(RESULTS_DIR) $root/results
set ::env(REPORTS_DIR) $root/reports
file mkdir $::env(RESULTS_DIR) $::env(REPORTS_DIR)
set f [open $::env(RESULTS_DIR)/6_final.spef w]; puts $f MOCK; close $f
set final_parasitics rcx
if {$mode eq "no_rcx"} { set final_parasitics global_routing }
proc all_clocks {} {return {src_clk_i dst_clk_i}}
proc get_clocks {name} {return [list $name]}
proc get_full_name {obj} {return $obj}
proc all_registers {args} {
  set r {}
  set clocks {src_clk_i dst_clk_i}
  set i [lsearch -exact $args -clock]
  if {$i>=0} {set clocks [list [lindex $args [expr {$i+1}]]]}
  foreach c $clocks {
    set n [expr {$c eq "src_clk_i" ? 35 : 36}]
    if {$::mode eq "wrong_count" && $c eq "src_clk_i"} {incr n -1}
    for {set j 0} {$j<$n} {incr j} {
      if {[lsearch -exact $args -data_pins] >= 0} {
        lappend r $c/$j/D $c/$j/RESET_B
      } else {
        lappend r $c/$j
      }
    }
  }
  return $r
}
proc get_nets {args} {
  set pattern [lindex $args end]
  set names {i_cdc.async_req i_cdc.async_ack}
  for {set i 0} {$i<32} {incr i} {lappend names [format {i_cdc.async_data[%d]} $i]}
  set r {}
  foreach n $names {if {[regexp $pattern $n]} {lappend r $n}}
  return $r
}
# Mock connectivity and endpoint queries.
# This tests hook behavior, not real STA.
proc get_pins {args} {
  set i [lsearch -exact $args -of_objects]
  if {$i < 0} {
    error "F09 mock requires -of_objects"
  }

  set net [lindex $args [expr {$i+1}]]
  set launch src_clk_i
  set capture dst_clk_i
  set index 0

  if {$net eq "i_cdc.async_ack"} {
    set launch dst_clk_i
    set capture src_clk_i
  } elseif {[regexp {async_data\[([0-9]+)\]} $net -> bit]} {
    set index [expr {$bit+1}]
  }

  if {[string match "i_cdc.async_data*" $net]} {
    return [list "$launch/$index/Q" "mux/$index/A"]
  }

  return [list "$launch/$index/Q" "$capture/$index/D"]
}

proc get_fanout {args} {
  set i [lsearch -exact $args -from]

  if {$i < 0 ||
      [lsearch -exact $args -flat] < 0 ||
      [lsearch -exact $args -endpoints_only] < 0} {
    error "F09 invalid fanout query"
  }

  set driver [lindex $args [expr {$i+1}]]

  if {![regexp {^(src_clk_i|dst_clk_i)/([0-9]+)/Q$} $driver -> launch index]} {
    error "F09 unexpected driver: $driver"
  }

  set capture [expr {$launch eq "src_clk_i" ? "dst_clk_i" : "src_clk_i"}]

  return [list "$capture/$index/D"]
}

proc find_timing_paths {args} {
  set launch [lindex $args [expr {[lsearch -exact $args -from]+1}]]
  set capture [lindex $args [expr {[lsearch -exact $args -to]+1}]]

  if {[lsearch -exact $args -through] >= 0} {
    error "F09 mock rejects legacy through query"
  }

  if {[string match "*/Q" $launch] &&
      [string match "*/D" $capture]} {

    if {$::mode eq "missing_bit" &&
        $capture eq "dst_clk_i/32/D"} {
      return {}
    }

    return [list [list 3.0 $launch $capture]]
  }

  return [list [list 1.0 $launch/0/Q $capture/0/D]]
}
proc get_property {obj prop} {
  switch -- $prop {
    period {return [expr {$obj eq "src_clk_i" ? 30.0 : 70.0}]}
    slack {return [lindex $obj 0]}
    startpoint {return [lindex $obj 1]}
    endpoint {return [lindex $obj 2]}
    default {error "unexpected property $prop"}
  }
}
source $hook
