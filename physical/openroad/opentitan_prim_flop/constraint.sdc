# Draft research timing scenario: ns / pF, not an operating specification.
create_clock -name clk_i -period 40.0 [get_ports clk_i]
set_clock_uncertainty 0.1 [get_clocks clk_i]
set_input_delay -clock clk_i -max 2.0 [get_ports {d_i*}]
set_input_delay -clock clk_i -min 0.0 [get_ports {d_i*}]
set_output_delay -clock clk_i -max 2.0 [all_outputs]
set_output_delay -clock clk_i -min 0.0 [all_outputs]
set_input_transition 0.1 [get_ports {d_i*}]
set_load 0.01 [all_outputs]
# Exclude asynchronous reset from data-path timing; reset safety is a separate obligation.
set_false_path -from [get_ports rst_ni]
