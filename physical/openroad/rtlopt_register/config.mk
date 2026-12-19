# Draft fixed floorplan in micrometers; validate routed baseline before campaign use.
# The paired runner overrides VERILOG_FILES and DESIGN_NICKNAME for both sides.
export PLATFORM = sky130hd
export DESIGN_NAME = register
export DESIGN_NICKNAME = rtlopt_register
export VERILOG_FILES = $(abspath $(dir $(DESIGN_CONFIG))../../src/rtlopt_register/register.v)
export SDC_FILE = $(abspath $(dir $(DESIGN_CONFIG))constraint.sdc)
export DIE_AREA = 0 0 600 600
export CORE_AREA = 10 10 590 590
export PLACE_DENSITY = 0.55
