# F17: explicit hosted temperature omission

The default remains to transmit the legacy configured temperature. For a pinned
hosted endpoint that does not accept the temperature parameter, explicitly set
`RTLOPT_LLM_SEND_TEMPERATURE=0` and `RTLOPT_LEARNER_SEND_TEMPERATURE=0`.
The Learner inherits the Designer's flag unless independently overridden.
Only 0 and 1 are accepted. Omission is not permitted for the local vLLM backend.

The adapter omits the request key entirely; it does not set it to null or zero.
Inference events record `temperature_parameter_sent` and
`temperature_requested` (null when omitted), including transport/HTTP failures.
Experiment model settings freeze the configured numeric temperature and send
flag. Reflection receipts freeze both as well. The numeric setting in legacy
run metadata is not evidence of transmission. New ablation receipts must match
the frozen temperature policy for every recorded Designer and Learner call,
including reflection-format corrections. The audit retains compatibility with
historical F16 records that do not have the new frozen flag.

No model-specific automatic routing or parameter fallback is implemented.
Provider restrictions, seed policy, budgets, F16 correction behavior, and
evaluation/physical admission gates are unchanged.

## Offline qualification

```bash
python -m unittest discover -s tests -p test_f17_temperature.py -v
ruff check agents scripts tests
ruff format --check agents scripts tests
```

Run the existing repository tests on the full checkout before qualification.
Use fresh study IDs at the new committed revision. Existing F16 study receipts
must remain bound to the original runtime and remain historical controls.
