# Minimal runtime cleanup audit

The review branch starts at freshly fetched `main` revision
`9624e739202c9a32a146e0f2cf6b4b7c43bc33dd`. The original tree remains accessible
by full Git revision. Before removals, the complete tree was archived with
`git archive`. All five frozen preregistrations' source files matched the
recorded hashes at their original commits. Separate source archives were also
verified against those hashes. Original receipts, failures, claims and artifact
paths are available in the [historical manifest](HISTORICAL_MANIFEST.json).
The original Counter12 reference baseline and retained external Actions
artifacts require their own authorized storage location.

| Active checkout | Before | After |
| --- | ---: | ---: |
| Tracked files | 1,166 | 126 |
| Production Python files | 100 | 40 |
| Production Python lines | 22,020 | 8,982 |
| Python test files | 72 | 33 |
| Python test lines | 12,259 | 6,109 |
| GitHub Actions workflows | 12 | 2 |
| Direct runtime dependencies | 5 | 4 |
| Direct development dependencies | 3 | 2 |
| Universal lock entries | 56 | 42 |

Production counts exclude tests and include all Python under the tracked tree,
including the 41 historical research modules with 11,619 lines. Counts are
newline counts. The cleanup removes legacy dataset and EDA adapters, duplicated
research and reporting commands, and benchmark-specific GitHub dispatch. Physical
replay and attachment now call the existing typed engines directly. The current
runtime retains Academy, Pydantic, PyYAML and Requests, plus pytest and Ruff for
development. Ollama and pre-commit were removed from the dependency groups.
The remaining dependency versions are unchanged and the pruned lock resolves
offline.

| Local check | Result |
| --- | --- |
| Import each of 40 retained runtime modules | PASS |
| Ruff lint and formatting | PASS |
| Complete suite against Python 3.14.2 | 271 passed, 1 skipped, 15 subtests passed |
| Real Icarus compilation and self-checking simulation, Yosys generic synthesis | PASS in Academy integration and in a fresh Counter12 CLI smoke baseline (13 generic cells) |
| Interface mismatch | PASS. Yosys elaborated both implementations and rejected an incompatible top-level interface |
| Mocked-model Academy trials | PASS. Tested isolated seeds, proof-gated improvement, verified no gain, repeated candidates, unavailable/failed/timed-out formal, inference timeout, and interrupted trial recovery |
| Evidence schemas and integrity | PASS. Trial declarations, ledgers, decisions, proposals, run metadata, evaluations and lessons validate. Changed source fingerprints are refused during recovery |
| EQY proof of the optimized fixture | SKIPPED. EQY is missing locally. An actual run recorded formal `UNAVAILABLE` and selected no candidate. CI uses the pinned OSS CAD Suite |
| Liberty mapping and routed PPA | SKIPPED. Matching Liberty was not selected and OpenROAD was unavailable locally. Hosted dispatch, replay and failure handling were exercised with mocks |
| Activity-based energy per operation | UNAVAILABLE. No activity, time window or representative operation count was measured |

The Counter12 smoke baseline is a fresh local verification check. The archived
reference campaign and its untracked originating baseline retain their own
provenance.
