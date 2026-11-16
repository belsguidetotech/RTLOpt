# Research constraints for RTL-OPT pipelined signed MAC.
create_clock -name clk -period 20.0 [get_ports clk]
set_clock_uncertainty 0.1 [get_clocks clk]
set_input_delay -clock clk -max 1.0 [get_ports {a* b* reset}]
set_input_delay -clock clk -min 0.0 [get_ports {a* b* reset}]
set_output_delay -clock clk -max 1.0 [all_outputs]
set_output_delay -clock clk -min 0.0 [all_outputs]
set_input_transition 0.1 [get_ports {a* b* reset}]
set_load 0.01 [all_outputs]
