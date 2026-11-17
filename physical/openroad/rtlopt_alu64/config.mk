export PLATFORM = sky130hd
export DESIGN_NAME = alu_64bit
export DESIGN_NICKNAME = rtlopt_alu64
export VERILOG_FILES = $(abspath $(dir $(DESIGN_CONFIG))../../src/rtlopt_alu64/alu_64bit.v)
export SDC_FILE = $(abspath $(dir $(DESIGN_CONFIG))constraint.sdc)
export DIE_AREA = 0 0 300 300
export CORE_AREA = 10 10 290 290
export PLACE_DENSITY = 0.50
