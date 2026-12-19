# Reviewed draft; actual hosted routed identity qualification required.
export PLATFORM = sky130hd
export DESIGN_NAME = verified_pulse_detect
export DESIGN_NICKNAME = rtllm_v21_pulse_detect
export VERILOG_FILES = $(abspath $(dir $(DESIGN_CONFIG))../../src/rtllm_v21_pulse_detect/verified_pulse_detect.v)
export SDC_FILE = $(abspath $(dir $(DESIGN_CONFIG))constraint.sdc)
export DIE_AREA = 0 0 120 120
export CORE_AREA = 10 10 110 110
export PLACE_DENSITY = 0.50
