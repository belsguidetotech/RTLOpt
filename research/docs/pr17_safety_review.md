# PR #17: safety review and remaining experimental work

This review hardens the preregistered live-trial implementation; it does not
convert the frozen offline checkpoint into new live observations.

## Physical dispatch reconciliation

The trial-level INTENT may survive process termination before physical automation
persists its own session. Re-running the dispatch operation for an unreceipted trial
could create a second remote GitHub Actions run. Live trial recovery therefore uses
`recover_physical` only when a persisted physical session identifies a positive
run ID and has reached DISPATCHED or later. Missing session, unconfirmed
DISPATCH_INTENT, malformed evidence or unknown run identity are fail-closed and
require explicit operator reconciliation. PhysicalAutomation still validates the
frozen input digest, exact revision/run, artifacts and evaluation on resumption.
No auto-adoption or second dispatch is permitted by the trial runner.

## Interpretation of synthetic recovery measurements

The recovery summary now keeps the following categories distinct:
completed synthetic workloads, correctness rejections, safety blocks, and
stateless recomputation after discarding missing/tampered evidence.
The original `completed_or_safely_rejected` count is retained for compatibility,
but is not a completion/safety score. Synthetic callbacks and timing repetitions
are not EDA runs or independent RTL optimization trials. Recovered/new evidence
after stateless restart is not re-use of the missing/tampered original evidence.

## Frozen data and reporting

The previously generated offline raw evidence and figures remain immutable.
The new recovery columns will appear when the reporting generator runs against
those inputs in a **new** results directory; historical checkpoint hashes in
`research/results/dac/manifests/report_inputs.json` identify the original report
generator snapshot and must not be overwritten to conceal the source revision.
Table II contains no measured optimization improvements; Figure 2 and Figure 4
remain pending real formally verified paired post-route PPA measurements.

## Remaining merge and experiment gates

- Independent CI on the PR branch (source changes and tests)
- Live smoke test of the trial executor with an approved inference backend
- Audited Counter12 golden-matched baseline report and EQY
- Explicit model pricing / token budget approval and remote physical runner quota
- Real physical dispatch/adoption and resumption audit; no remote jobs run here
- Full implementation/evidence for unavailable 14-check formal, physical, coverage
  and activity-based energy stages

Do not claim new routed PPA, proven equivalence, actual EDA recovery speedup or
measured energy from the synthetic/offline checkpoint.
