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
      set connected [get_pins -of_objects $net]
      set drivers {}

      foreach pin $connected {
        set pname [get_full_name $pin]
        set cell [file dirname $pname]

        if {[string match "*/Q" $pname] &&
            [lsearch -exact $cells($launch) $cell] >= 0} {
          lappend drivers $pin
        }
      }

      set driver [rtlrecipe_cdc_one $drivers "$name/$i launching register"]
      set dname [get_full_name $driver]

      # Follow combinational fanout to sequential endpoints.
      set downstream [get_fanout -from $driver -flat -endpoints_only]
      set receivers {}

      foreach pin [lsort -unique [concat $connected $downstream]] {
        set pname [get_full_name $pin]
        set cell [file dirname $pname]

        if {[string match "*/D" $pname] &&
            [lsearch -exact $regs($capture) $pname] >= 0 &&
            [lsearch -exact $cells($capture) $cell] >= 0} {
          lappend receivers $pin
        }
      }

      if {[llength $receivers] == 0} {
        error "F09 missing receiving endpoint: $name/$i from=$dname"
      }

      set row {}

      foreach receiver $receivers {
        set rname [get_full_name $receiver]

        set measured [rtlrecipe_cdc_path "$name/$i/$rname" -from $driver -to $receiver -path_delay max]

        if {[lindex $measured 1] ne $dname ||
            [lindex $measured 2] ne $rname} {
          error "F09 crossing $name/$i timing endpoint mismatch"
        }

        if {[lindex $measured 0] < 0.0} {
          error "F09 crossing $name/$i negative timing slack"
        }

        if {[llength $row] == 0 ||
            [lindex $measured 0] < [lindex $row 0]} {
          set row $measured
        }

        puts "F09 ENDPOINT PASS $name/$i from=$dname to=$rname slack=[lindex $measured 0]"
      }

      puts "F09 CROSS PASS $name/$i receivers=[llength $receivers] worst_slack=[lindex $row 0]"
      rtlrecipe_cdc_write $fh [list CROSS $name $i $launch $capture [get_full_name $net] {*}$row]
    }
  }
  rtlrecipe_cdc_write $fh {END}
  close $fh
  puts "RTLRECIPE CDC post-route timing inventory complete"
}
rtlrecipe_cdc_report
