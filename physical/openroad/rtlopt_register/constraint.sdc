# Draft research timing scenario: ns / pF, not an operating specification.
create_clock -name clk -period 40.0 [get_ports clk]
set_clock_uncertainty 0.1 [get_clocks clk]
set_input_delay -clock clk -max 2.0 [get_ports {read_addr1* read_addr2* write_addr* write_data* reg_write}]
set_input_delay -clock clk -min 0.0 [get_ports {read_addr1* read_addr2* write_addr* write_data* reg_write}]
set_output_delay -clock clk -max 2.0 [all_outputs]
set_output_delay -clock clk -min 0.0 [all_outputs]
set_input_transition 0.1 [get_ports {read_addr1* read_addr2* write_addr* write_data* reg_write}]
set_load 0.01 [all_outputs]
# Exclude asynchronous reset from data-path timing; reset safety is a separate obligation.
set_false_path -from [get_ports reset]
