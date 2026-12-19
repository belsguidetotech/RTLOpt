# Draft fixed floorplan in micrometers; validate routed baseline before campaign use.
# The paired runner overrides VERILOG_FILES and DESIGN_NICKNAME for both sides.
export PLATFORM = sky130hd
export DESIGN_NAME = prim_flop
export DESIGN_NICKNAME = opentitan_prim_flop
export VERILOG_FILES = $(abspath $(dir $(DESIGN_CONFIG))../../src/opentitan_prim_flop/prim_flop.v)
export SDC_FILE = $(abspath $(dir $(DESIGN_CONFIG))constraint.sdc)
export DIE_AREA = 0 0 60 60
export CORE_AREA = 5 5 55 55
export PLACE_DENSITY = 0.45
