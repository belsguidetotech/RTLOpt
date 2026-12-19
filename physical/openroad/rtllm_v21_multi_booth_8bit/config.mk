# Reviewed draft; actual hosted routed identity qualification required.
export PLATFORM = sky130hd
export DESIGN_NAME = verified_multi_booth_8bit
export DESIGN_NICKNAME = rtllm_v21_multi_booth_8bit
export VERILOG_FILES = $(abspath $(dir $(DESIGN_CONFIG))../../src/rtllm_v21_multi_booth_8bit/verified_multi_booth_8bit.v)
export SDC_FILE = $(abspath $(dir $(DESIGN_CONFIG))constraint.sdc)
export DIE_AREA = 0 0 200 200
export CORE_AREA = 10 10 190 190
export PLACE_DENSITY = 0.50
