# Experiment-defined scenario; not upstream constraints.
create_clock -name CLK -period 40.0 [get_ports CLK]
set_clock_uncertainty 0.1 [get_clocks CLK]
set_input_delay -clock CLK -max 2.0 [get_ports {IN RST}]
set_input_delay -clock CLK -min 0.0 [get_ports {IN RST}]
set_output_delay -clock CLK -max 2.0 [all_outputs]
set_output_delay -clock CLK -min 0.0 [all_outputs]
set_input_transition 0.1 [get_ports {IN RST}]
set_load 0.01 [all_outputs]
