# Experiment-defined scenario; not upstream constraints.
create_clock -name Clk -period 40.0 [get_ports Clk]
set_clock_uncertainty 0.1 [get_clocks Clk]
set_input_delay -clock Clk -max 2.0 [get_ports {dataIn* RW EN Rst}]
set_input_delay -clock Clk -min 0.0 [get_ports {dataIn* RW EN Rst}]
set_output_delay -clock Clk -max 2.0 [all_outputs]
set_output_delay -clock Clk -min 0.0 [all_outputs]
set_input_transition 0.1 [get_ports {dataIn* RW EN Rst}]
set_load 0.01 [all_outputs]
