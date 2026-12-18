# Local derived contract — review pending

31 writable 32-bit registers, zero register hardwired to zero, two asynchronous reads, rising-edge writes, asynchronous active-high reset and initial stack pointer register 29 = 0x7fc. Write forwarding remains active on a matching nonzero address even during reset, as in the upstream RTL. Test uses two-state inputs.
