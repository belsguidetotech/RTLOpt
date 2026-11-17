source $::env(SCRIPTS_DIR)/synth.tcl
puts [exec -- $::env(PYTHON_EXE) /work/rtlrecipe_normalize_mapped_netlist.py $::env(RESULTS_DIR)/1_2_yosys.v]
