# RTLRecipe RTL-OPT FSM reproducible timing scenario; units ns / pF.
# The 10ns clock and IO assumptions are research inputs, not measured operating specifications.
create_clock -name clk -period 10.0 [get_ports clk]
set_clock_uncertainty 0.1 [get_clocks clk]
set_input_delay -clock clk -max 1.0 [get_ports {start data_in*}]
set_input_delay -clock clk -min 0.0 [get_ports {start data_in*}]
set_output_delay -clock clk -max 1.0 [all_outputs]
set_output_delay -clock clk -min 0.0 [all_outputs]
set_input_transition 0.1 [get_ports {start data_in*}]
set_load 0.01 [all_outputs]
# Asynchronous reset is not a synchronous data path.
set_false_path -from [get_ports rst_n]
