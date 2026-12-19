# F09 fixed CDC32 identity qualification; invoked after RCX by pinned ORFS.
# Fail if any required mapped endpoint or timed path is absent. Never estimate
# a missing path, and never substitute global timing for per-domain evidence.
proc rtlrecipe_cdc_one {objects label} {
  if {[llength $objects] != 1} { error "F09 expected one $label, got [llength $objects]" }
  return [lindex $objects 0]
}
proc rtlrecipe_cdc_names {objects} {
  set names {}
  foreach obj $objects { lappend names [get_full_name $obj] }
  return $names
}
proc rtlrecipe_cdc_path {label args} {
  set paths [find_timing_paths -sort_by_slack {*}$args]
  if {[llength $paths] == 0} { error "F09 missing timed path: $label" }
  set best {}
  foreach p $paths {
    set slack [get_property $p slack]
    if {![string is double -strict $slack] || !(abs($slack) < 1.0e6)} {
      error "F09 invalid slack for $label: $slack"
    }
    if {[llength $best] == 0 || $slack < [lindex $best 0]} {
      set start [get_full_name [get_property $p startpoint]]
      set end [get_full_name [get_property $p endpoint]]
      if {$start eq "" || $end eq ""} { error "F09 empty timing endpoint: $label" }
      set best [list $slack $start $end]
    }
  }
  return $best
}
proc rtlrecipe_cdc_write {fh fields} {
  foreach x $fields {
    if {[regexp {[\t\r\n]} $x]} { error "F09 unexpected whitespace in field" }
  }
  puts $fh [join $fields "\t"]
}
proc rtlrecipe_cdc_report {} {
  global final_parasitics
  # source_step_tcl sources in its own scope, so RCX evidence also requires
  # the actual SPEF written and read by the pinned final_outputs.tcl.
  if {![file isfile $::env(RESULTS_DIR)/6_final.spef] || [file size $::env(RESULTS_DIR)/6_final.spef] == 0} {
    error "F09 requires final extracted SPEF"
  }
  if {![info exists final_parasitics] || $final_parasitics ne "rcx"} {
    error "F09 requires actual OpenRCX extraction (not estimated parasitics)"
  }
  if {[llength [all_clocks]] != 2} { error "F09 expected exactly two clocks" }
  set dest $::env(REPORTS_DIR)/rtlrecipe_cdc_sta.tsv
  if {[file exists $dest]} { error "F09 refusing stale timing output" }
  set fh [open $dest {WRONLY CREAT EXCL}]
  rtlrecipe_cdc_write $fh {RTLRECIPE_CDC_STA_V1 rcx ns}
  array set clk {}
  array set regs {}
  array set cells {}
  foreach {name period count} {src_clk_i 30 35 dst_clk_i 70 36} {
    set clk($name) [rtlrecipe_cdc_one [get_clocks $name] "clock $name"]
    set actual [get_property $clk($name) period]
    if {abs($actual - $period) > 1e-6} { error "F09 period mismatch for $name" }
    set regs($name) [rtlrecipe_cdc_names [all_registers -clock $clk($name) -data_pins]]
    set cells($name) [rtlrecipe_cdc_names [all_registers -clock $clk($name)]]
    if {[llength $cells($name)] != $count || [llength [lsort -unique $cells($name)]] != $count} {
      error "F09 mapped register inventory mismatch for $name: [llength $cells($name)]"
    }
    puts "F09 $name: [llength $cells($name)] register cells, [llength $regs($name)] data/control pins"
    rtlrecipe_cdc_write $fh [list CLOCK $name $actual $count]
    foreach {kind mode} {setup max hold min} {
      set row [rtlrecipe_cdc_path "$name/$kind" -from $clk($name) -to $clk($name) -path_delay $mode]
      rtlrecipe_cdc_write $fh [list INTRA $name $kind {*}$row]
    }
  }
  foreach name $cells(src_clk_i) {
    if {[lsearch -exact $cells(dst_clk_i) $name] >= 0} { error "F09 register belongs to both clocks" }
  }
  set all_cells [lsort -unique [rtlrecipe_cdc_names [all_registers]]]
  set domain_cells [lsort -unique [concat $cells(src_clk_i) $cells(dst_clk_i)]]
  if {[llength $all_cells] != 71 || $all_cells ne $domain_cells} {
    error "F09 unexpected mapped storage inventory"
  }
  foreach {launch capture} {src_clk_i dst_clk_i dst_clk_i src_clk_i} {
    set row [rtlrecipe_cdc_path "$launch/$capture" -from $clk($launch) -to $clk($capture) -path_delay max]
    rtlrecipe_cdc_write $fh [list DIRECTION $launch $capture {*}$row]
  }
  foreach {name launch capture width} {
    async_req src_clk_i dst_clk_i 1
    async_ack dst_clk_i src_clk_i 1
    async_data src_clk_i dst_clk_i 32
  } {
    for {set i 0} {$i < $width} {incr i} {
      # Synthesis may select a different alias of the same logical net. Both
      # recognized spellings are from the actual frozen CDC source. Never
      # accept an arbitrary similarly named net, or multiple matches.
      switch -- $name {
        async_req {set alias {i_cdc.i_src.req_src_q}}
        async_ack {set alias {i_cdc.i_dst.ack_dst_q}}
        async_data {set alias {i_cdc.i_src.data_src_q}}
      }
      set logical i_cdc.$name
      if {$width > 1} {
        append logical [format {[%d]} $i]
        append alias [format {[%d]} $i]
      }
      set nets {}
      foreach candidate [list $logical $alias] {
        # Bracket/dot characters are literal in mapped Verilog bus/flat names.
        set regex [string map [list "." {\.} {[} {\[} {]} {\]}] $candidate]
        foreach net [get_nets -quiet -regexp "^${regex}$"] { lappend nets $net }
      }
      set net [rtlrecipe_cdc_one [lsort -unique $nets] "$name/$i net"]
      puts "F09 DEBUG crossing=$name/$i net=[get_full_name $net]"

      set connected [get_pins -of_objects $net]
      set drivers {}
      set receivers {}

      foreach pin $connected {
        set pname [get_full_name $pin]
        puts "F09 DEBUG connected=$pname"

        if {[string match "*/Q" $pname]} {
          lappend drivers $pin
        }

        if {[string match "*/D" $pname] &&
            [lsearch -exact $regs($capture) $pname] >= 0} {
          lappend receivers $pin
        }
      }

      foreach driver $drivers {
        foreach receiver $receivers {
          set dname [get_full_name $driver]
          set rname [get_full_name $receiver]

          foreach {label options} [list               pin_to_pin [list -from $driver -to $receiver]               clock_to_pin [list -from $clk($launch) -to $receiver]               pin_to_clock [list -from $driver -to $clk($capture)]               endpoint_only [list -to $receiver]] {

            set paths [find_timing_paths {*}$options -path_delay max]

            puts "F09 DEBUG query=$label from=$dname to=$rname paths=[llength $paths]"

            foreach path $paths {
              puts "F09 DEBUG result start=[get_full_name [get_property $path startpoint]] end=[get_full_name [get_property $path endpoint]] slack=[get_property $path slack]"
            }
          }
        }
      }

      set row [rtlrecipe_cdc_path "$name/$i" -from $clk($launch) -through $net -to $clk($capture) -path_delay max]
      if {[lsearch -exact $regs($capture) [lindex $row 2]] < 0} {
        error "F09 crossing $name/$i does not terminate at a receiving register data pin"
      }
      rtlrecipe_cdc_write $fh [list CROSS $name $i $launch $capture [get_full_name $net] {*}$row]
    }
  }
  rtlrecipe_cdc_write $fh {END}
  close $fh
  puts "RTLRECIPE CDC post-route timing inventory complete"
}
rtlrecipe_cdc_report
