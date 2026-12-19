# Reviewed draft; actual hosted routed identity qualification required.
export PLATFORM = sky130hd
export DESIGN_NAME = verified_adder_16bit
export DESIGN_NICKNAME = rtllm_v21_adder_16bit
export VERILOG_FILES = $(abspath $(dir $(DESIGN_CONFIG))../../src/rtllm_v21_adder_16bit/verified_adder_16bit.v)
export SDC_FILE = $(abspath $(dir $(DESIGN_CONFIG))constraint.sdc)
export DIE_AREA = 0 0 140 140
export CORE_AREA = 10 10 130 130
export PLACE_DENSITY = 0.50
