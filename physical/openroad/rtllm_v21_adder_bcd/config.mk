# RTLRecipe research scenario; route identity before use.
export PLATFORM = sky130hd
export DESIGN_NAME = adder_bcd
export DESIGN_NICKNAME = rtllm_v21_adder_bcd
export VERILOG_FILES = $(abspath $(dir $(DESIGN_CONFIG))../../src/rtllm_v21_adder_bcd/adder_bcd.v)
export SDC_FILE = $(abspath $(dir $(DESIGN_CONFIG))constraint.sdc)
export DIE_AREA = 0 0 100 100
export CORE_AREA = 10 10 90 90
export PLACE_DENSITY = 0.50
