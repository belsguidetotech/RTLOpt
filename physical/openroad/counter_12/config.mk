
export PLATFORM = sky130hd

export DESIGN_NAME = verified_counter_12
export DESIGN_NICKNAME = counter_12

export VERILOG_FILES = ./designs/src/counter_12/verified_counter_12.v
export SDC_FILE = ./designs/sky130hd/counter_12/constraint.sdc

# Fixed physical floorplan for reproducible comparisons
export DIE_AREA = 0 0 70 70
export CORE_AREA = 5 5 65 65

export PLACE_DENSITY = 0.55
