# Draft fixed floorplan in micrometers; validate routed baseline before campaign use.
# The paired runner overrides VERILOG_FILES and DESIGN_NICKNAME for both sides.
export PLATFORM = sky130hd
export DESIGN_NAME = prim_secded_39_32_enc
export DESIGN_NICKNAME = opentitan_secded_39_32
export VERILOG_FILES = $(abspath $(dir $(DESIGN_CONFIG))../../src/opentitan_secded_39_32/prim_secded_39_32_enc.v)
export SDC_FILE = $(abspath $(dir $(DESIGN_CONFIG))constraint.sdc)
export DIE_AREA = 0 0 150 150
export CORE_AREA = 10 10 140 140
export PLACE_DENSITY = 0.50
