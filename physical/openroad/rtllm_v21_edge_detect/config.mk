# RTLRecipe research scenario; route identity before use.
export PLATFORM = sky130hd
export DESIGN_NAME = verified_edge_detect
export DESIGN_NICKNAME = rtllm_v21_edge_detect
export VERILOG_FILES = $(abspath $(dir $(DESIGN_CONFIG))../../src/rtllm_v21_edge_detect/verified_edge_detect.v)
export SDC_FILE = $(abspath $(dir $(DESIGN_CONFIG))constraint.sdc)
export DIE_AREA = 0 0 70 70
export CORE_AREA = 10 10 60 60
export PLACE_DENSITY = 0.50
