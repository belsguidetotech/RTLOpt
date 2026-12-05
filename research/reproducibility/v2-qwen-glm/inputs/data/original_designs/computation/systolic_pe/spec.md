# systolic_pe

A single signed INT8 multiply-accumulate processing element (not a complete systolic array). Synchronous active-high reset zeros both registered forwarded operands and signed 32-bit accumulator. On each enabled rising edge, forward a,b and add their signed product to acc modulo 2^32. Otherwise all outputs hold. No additional latency or saturation. All ports and signedness are fixed.
