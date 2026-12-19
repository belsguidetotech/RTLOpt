# Reviewed draft; actual hosted routed identity qualification required.
export PLATFORM = sky130hd
export DESIGN_NAME = fixed_point_subtractor
export DESIGN_NICKNAME = rtllm_v21_fixed_point_substractor
export VERILOG_FILES = $(abspath $(dir $(DESIGN_CONFIG))../../src/rtllm_v21_fixed_point_substractor/fixed_point_subtractor.v)
export SDC_FILE = $(abspath $(dir $(DESIGN_CONFIG))constraint.sdc)
export DIE_AREA = 0 0 250 250
export CORE_AREA = 10 10 240 240
export PLACE_DENSITY = 0.50
