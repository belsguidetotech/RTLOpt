# Reviewed draft; actual hosted routed identity qualification required.
export PLATFORM = sky130hd
export DESIGN_NAME = verified_pe
export DESIGN_NICKNAME = rtllm_v21_pe
export VERILOG_FILES = $(abspath $(dir $(DESIGN_CONFIG))../../src/rtllm_v21_pe/verified_pe.v)
export SDC_FILE = $(abspath $(dir $(DESIGN_CONFIG))constraint.sdc)
export DIE_AREA = 0 0 750 750
export CORE_AREA = 10 10 740 740
export PLACE_DENSITY = 0.50
