# RTLOpt: RTLLM counter_12 timing constraints
#
# Top module: verified_counter_12
# Technology: SKY130 HD
#
# Clock: clk
# Reset: rst_n (asynchronous, active-low)
# Count enable: valid_count
# Outputs: out[3:0]
#
# Units:
#   Time: nanoseconds
#   Capacitance: picofarads
#
# These constraints define an initial measurement scenario.
# They are not a claim about the maximum operating frequency.

# ------------------------------------------------------------
# 1. Clock constraint
# ------------------------------------------------------------

create_clock \
    -name clk \
    -period 10.0 \
    [get_ports clk]

# ------------------------------------------------------------
# 2. Input delays
# ------------------------------------------------------------

set_input_delay \
    -clock clk \
    -max 1.0 \
    [get_ports {rst_n valid_count}]

set_input_delay \
    -clock clk \
    -min 0.0 \
    [get_ports {rst_n valid_count}]

# ------------------------------------------------------------
# 3. Output delays
# ------------------------------------------------------------

set_output_delay \
    -clock clk \
    -max 1.0 \
    [all_outputs]

set_output_delay \
    -clock clk \
    -min 0.0 \
    [all_outputs]

# ------------------------------------------------------------
# 4. Input slew assumptions
# ------------------------------------------------------------

set_input_transition \
    0.1 \
    [get_ports {rst_n valid_count}]

# ------------------------------------------------------------
# 5. Output load assumptions
# ------------------------------------------------------------

set_load \
    0.01 \
    [all_outputs]
