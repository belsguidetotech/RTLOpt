
# 10 ns clock target (100 MHz)
create_clock -name clk -period 10.0 [get_ports clk]

# Input timing assumptions
set_input_delay -clock clk -max 1.0 \
    [get_ports {rst_n valid_count}]

set_input_delay -clock clk -min 0.0 \
    [get_ports {rst_n valid_count}]

# Output timing assumptions
set_output_delay -clock clk -max 1.0 \
    [all_outputs]

set_output_delay -clock clk -min 0.0 \
    [all_outputs]

# Electrical loading assumptions
set_input_transition 0.1 \
    [get_ports {rst_n valid_count}]

set_load 0.01 [all_outputs]
