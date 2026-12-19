# Reviewed draft; actual hosted routed identity qualification required.
export PLATFORM = sky130hd
export DESIGN_NAME = verified_adder_8bit
export DESIGN_NICKNAME = rtllm_v21_adder_8bit
export VERILOG_FILES = $(abspath $(dir $(DESIGN_CONFIG))../../src/rtllm_v21_adder_8bit/verified_adder_8bit.v)
export SDC_FILE = $(abspath $(dir $(DESIGN_CONFIG))constraint.sdc)
export DIE_AREA = 0 0 100 100
export CORE_AREA = 10 10 90 90
export PLACE_DENSITY = 0.50
