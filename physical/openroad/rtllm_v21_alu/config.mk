# Reviewed draft; actual hosted routed identity qualification required.
export PLATFORM = sky130hd
export DESIGN_NAME = verified_alu
export DESIGN_NICKNAME = rtllm_v21_alu
export VERILOG_FILES = $(abspath $(dir $(DESIGN_CONFIG))../../src/rtllm_v21_alu/verified_alu.v)
export SDC_FILE = $(abspath $(dir $(DESIGN_CONFIG))constraint.sdc)
export DIE_AREA = 0 0 350 350
export CORE_AREA = 10 10 340 340
export PLACE_DENSITY = 0.50
