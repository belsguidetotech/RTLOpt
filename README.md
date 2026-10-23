# RTLOpt — Verified Energy-Aware RTL Optimization

Research prototype for energy-aware RTL optimization using AI agents.

## Current infrastructure

- OpenRTLSet dataset exploration
- Verilog RTL baseline extraction
- Icarus Verilog compilation
- Yosys generic synthesis
- Combinational simulation smoke testing
- JSON evaluation reporting

## Setup

Python dependencies:
pip install -r requirements.txt

EDA tools on macOS:
brew install icarus-verilog yosys

## Run

1. python veri.py
2. python simulate.py

The results are saved in reports/baseline_report.json.

## Current baseline

Design: wideexpr_00701
Compilation: PASS
Generic synthesis: PASS
Generic logic cells: 338

Note: Smoke testing does not prove functional correctness.
Technology-specific PPA has not yet been measured.

## Planned work

- Formal equivalence verification
- Commercial EDA integration
- PPA and energy evaluation
- ACADEMY-based RTL optimization agents
- Feedback-driven agent improvement