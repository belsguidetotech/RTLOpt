# Reviewed draft; actual hosted routed identity qualification required.
export PLATFORM = sky130hd
export DESIGN_NAME = verified_adder_32bit
export DESIGN_NICKNAME = rtllm_v21_adder_32bit
export VERILOG_FILES = $(abspath $(dir $(DESIGN_CONFIG))../../src/rtllm_v21_adder_32bit/verified_adder_32bit.v)
export SDC_FILE = $(abspath $(dir $(DESIGN_CONFIG))constraint.sdc)
export DIE_AREA = 0 0 180 180
export CORE_AREA = 10 10 170 170
export PLACE_DENSITY = 0.50
