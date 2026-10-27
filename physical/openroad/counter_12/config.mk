# RTLOpt: RTLLM counter_12 physical implementation
#
# Technology: SKY130 HD
# RTL top: verified_counter_12
#
# The design files are resolved relative to this config.mk.
# This supports both native ORFS runs and the Docker-mounted
# GitHub Actions workflow.

export PLATFORM = sky130hd

export DESIGN_NAME = verified_counter_12
export DESIGN_NICKNAME = counter_12

# RTL source: designs/src/counter_12/verified_counter_12.v
export VERILOG_FILES = $(abspath $(dir $(DESIGN_CONFIG))../../src/counter_12/verified_counter_12.v)

# Timing constraints: alongside this config.mk
export SDC_FILE = $(abspath $(dir $(DESIGN_CONFIG))constraint.sdc)

# Initial fixed floorplan, in micrometers.
# Keep these parameters identical across baseline and
# optimized candidates for controlled comparisons.
export DIE_AREA = 0 0 70 70
export CORE_AREA = 5 5 65 65

# Target placement density
export PLACE_DENSITY = 0.55
