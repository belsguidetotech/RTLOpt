# crossbar

Four-input/four-output combinational unicast crossbar. Each input has an 8-bit word, valid bit and 2-bit destination in flattened vectors (lane i occupies bits i*width +: width). Each output independently selects the lowest numbered valid input targeting it. out_valid marks the selection, out_data is selected data even if output not ready; otherwise zero. in_ready is asserted only for winning valid inputs whose selected output is ready. No storage, no fairness guarantee, no multicast.
