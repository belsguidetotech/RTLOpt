# D18 — Blocking direct-mapped read cache subsystem
Single-clock read-only cache with four lines, two 16-bit words per line and an
8-bit word address. Line index = address[2:1], tag = address[7:3], word offset =
address[0]. A backing memory returns a 32-bit line; low word corresponds to
an even address. There are no writes, dirty bits, coherence or multiple outstanding
requests. Backing memory is immutable for the duration of a run.

All transfers occur at rising edges on valid && ready with rst=0. Client request
and response, memory line request and response each use ready/valid. The cache
accepts a request only in idle. A hit returns the selected cached word without a
memory request. A miss sends exactly one request for address[7:1], waits for one
line, replaces the selected line, and returns the selected word. No new client
request is accepted until the previous response retires. Requests and responses
are stable while stalled. Inactive memory address and response data are zero.
Reset is synchronous active-high and invalidates all lines; reset is applied
when idle in this initial benchmark contract (no in-flight memory transaction).
Exact cycle-level handshake and latency of the golden RTL are the initial
optimization contract. A future transaction-equivalence track may allow changed
hit or miss latency. No CDC, caches with writes or realistic memory macros claimed.
