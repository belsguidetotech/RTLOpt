# Experiment-defined scenario; not upstream constraints.
create_clock -name clk -period 40.0 [get_ports clk]
set_clock_uncertainty 0.1 [get_clocks clk]
set_input_delay -clock clk -max 2.0 [get_ports {rst_n write_en write_addr* write_data* read_en read_addr*}]
set_input_delay -clock clk -min 0.0 [get_ports {rst_n write_en write_addr* write_data* read_en read_addr*}]
set_output_delay -clock clk -max 2.0 [all_outputs]
set_output_delay -clock clk -min 0.0 [all_outputs]
set_input_transition 0.1 [get_ports {rst_n write_en write_addr* write_data* read_en read_addr*}]
set_load 0.01 [all_outputs]
