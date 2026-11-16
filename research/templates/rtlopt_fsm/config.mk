# RTLRecipe / RTL-OPT FSM: pinned physical baseline and candidate settings.
# The paired runner overrides VERILOG_FILES and DESIGN_NICKNAME in each wrapper.
export PLATFORM = sky130hd
export DESIGN_NAME = fsm
export DESIGN_NICKNAME = rtlopt_fsm
export VERILOG_FILES = $(abspath $(dir $(DESIGN_CONFIG))../../src/rtlopt_fsm/fsm.v)
export SDC_FILE = $(abspath $(dir $(DESIGN_CONFIG))constraint.sdc)
# Identical, fixed floorplan for both reference and candidate.
export DIE_AREA = 0 0 100 100
export CORE_AREA = 5 5 95 95
export PLACE_DENSITY = 0.55
