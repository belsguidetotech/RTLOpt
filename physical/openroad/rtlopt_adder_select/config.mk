export PLATFORM = sky130hd
export DESIGN_NAME = adder_select
export DESIGN_NICKNAME = rtlopt_adder_select
export VERILOG_FILES = $(abspath $(dir $(DESIGN_CONFIG))../../src/rtlopt_adder_select/adder_select.v)
export SDC_FILE = $(abspath $(dir $(DESIGN_CONFIG))constraint.sdc)
export DIE_AREA = 0 0 300 300
export CORE_AREA = 10 10 290 290
export PLACE_DENSITY = 0.50
