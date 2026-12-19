# Reviewed draft; actual hosted routed identity qualification required.
export PLATFORM = sky130hd
export DESIGN_NAME = aes
export DESIGN_NICKNAME = secworks_aes
export VERILOG_FILES = $(abspath $(dir $(DESIGN_CONFIG))../../src/secworks_aes/aes.v)
export SDC_FILE = $(abspath $(dir $(DESIGN_CONFIG))constraint.sdc)
export DIE_AREA = 0 0 1800 1800
export CORE_AREA = 10 10 1790 1790
export PLACE_DENSITY = 0.50
