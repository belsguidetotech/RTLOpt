# Frozen paired baseline/candidate ORFS settings for RTL-OPT MAC.
export PLATFORM = sky130hd
export DESIGN_NAME = mac
export DESIGN_NICKNAME = rtlopt_mac
export VERILOG_FILES = $(abspath $(dir $(DESIGN_CONFIG))../../src/rtlopt_mac/mac.v)
export SDC_FILE = $(abspath $(dir $(DESIGN_CONFIG))constraint.sdc)
export DIE_AREA = 0 0 200 200
export CORE_AREA = 5 5 195 195
export PLACE_DENSITY = 0.55
