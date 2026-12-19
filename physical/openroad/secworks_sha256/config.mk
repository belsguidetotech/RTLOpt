# Reviewed draft; actual hosted routed identity qualification required.
export PLATFORM = sky130hd
export DESIGN_NAME = sha256
export DESIGN_NICKNAME = secworks_sha256
export VERILOG_FILES = $(abspath $(dir $(DESIGN_CONFIG))../../src/secworks_sha256/sha256.v)
export SDC_FILE = $(abspath $(dir $(DESIGN_CONFIG))constraint.sdc)
export DIE_AREA = 0 0 1200 1200
export CORE_AREA = 10 10 1190 1190
export PLACE_DENSITY = 0.50
