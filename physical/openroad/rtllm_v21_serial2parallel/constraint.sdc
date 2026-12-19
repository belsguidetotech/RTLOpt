# Research timing scenario (ns/pF), NOT an upstream specification.
create_clock -name clk -period 10.0 [get_ports clk]
set_input_delay -clock clk -max 1.0 [get_ports {rst_n din_serial din_valid}]
set_input_delay -clock clk -min 0.0 [get_ports {rst_n din_serial din_valid}]
set_output_delay -clock clk -max 1.0 [all_outputs]
set_output_delay -clock clk -min 0.0 [all_outputs]
set_input_transition 0.1 [get_ports {rst_n din_serial din_valid}]
set_load 0.01 [all_outputs]
