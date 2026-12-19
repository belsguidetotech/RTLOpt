# Reviewed draft; actual hosted routed identity qualification required.
export PLATFORM = sky130hd
export DESIGN_NAME = LIFObuffer
export DESIGN_NICKNAME = rtllm_v21_lifobuffer
export VERILOG_FILES = $(abspath $(dir $(DESIGN_CONFIG))../../src/rtllm_v21_lifobuffer/LIFObuffer.v)
export SDC_FILE = $(abspath $(dir $(DESIGN_CONFIG))constraint.sdc)
export DIE_AREA = 0 0 160 160
export CORE_AREA = 10 10 150 150
export PLACE_DENSITY = 0.50
