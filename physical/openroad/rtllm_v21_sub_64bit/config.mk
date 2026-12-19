# Reviewed draft; actual hosted routed identity qualification required.
export PLATFORM = sky130hd
export DESIGN_NAME = sub_64bit
export DESIGN_NICKNAME = rtllm_v21_sub_64bit
export VERILOG_FILES = $(abspath $(dir $(DESIGN_CONFIG))../../src/rtllm_v21_sub_64bit/sub_64bit.v)
export SDC_FILE = $(abspath $(dir $(DESIGN_CONFIG))constraint.sdc)
export DIE_AREA = 0 0 220 220
export CORE_AREA = 10 10 210 210
export PLACE_DENSITY = 0.50
