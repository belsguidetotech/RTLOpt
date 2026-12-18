create_clock -name virtual_adder_io -period 40.0
set_clock_uncertainty 0.1 [get_clocks virtual_adder_io]
set_input_delay -clock virtual_adder_io -max 2.0 [all_inputs]
set_input_delay -clock virtual_adder_io -min 0.0 [all_inputs]
set_output_delay -clock virtual_adder_io -max 2.0 [all_outputs]
set_output_delay -clock virtual_adder_io -min 0.0 [all_outputs]
set_input_transition 0.1 [all_inputs]
set_load 0.01 [all_outputs]
