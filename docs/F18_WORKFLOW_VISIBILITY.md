# F18 — Bounded GitHub Actions run-visibility recovery

Base: F17 (`00627da`). Scope: transport only.

## Observation

The mixed Sonnet 5.5 Designer / Sonnet 4.6 Learner pilot was interrupted
during arm B when a status lookup immediately after dispatch returned HTTP 404
for run 50922235896. That same run subsequently succeeded and its report was
collected separately by run ID. Earlier, the Kimi identity-worker run
50909618388 exhibited the same transient visibility failure. The recovered
worker report is not a completed or qualified ablation campaign.

## Change

- Retry an explicit HTTP 404 **only** on read-only status lookups of an already
  known run ID (candidate orchestration and identity/report transport).
- At most seven lookups per status read, with six waits of 1, 2, 4, 8, 16 and
  30 seconds (61 seconds of backoff, plus existing CLI execution timeouts).
- Print the dispatched run ID before candidate provenance validation.
- Never retry a dispatch; retain the existing DISPATCH_INTENT/adoption protocol.
- Other failures, persistent 404, invalid JSON and provenance mismatches still
  fail closed. Keep commit/branch/workflow checks, run attempt checks,
  immutable report validation, and correctness/PPA gates unchanged.

## Qualification

Run the regression tests and normal project checks. Preserve the interrupted
F17 pilot and separately recovered worker result without retroactive
qualification. Create a fresh F18 pilot with the same role configuration,
attempt budget, sampling protocol and benchmark. Only a complete, independently
identity-qualified A/B/C pilot can authorize a full study at the F18 revision.
A negative optimization outcome is not an infrastructure failure.
