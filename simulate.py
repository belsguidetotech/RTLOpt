"""generate and run a combinational RTL smoke test."""

import json
import math
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPORTS = ROOT / "reports"

baseline = json.loads((REPORTS / "baseline_report.json").read_text())

netlist = json.loads((REPORTS / "generic_netlist.json").read_text())

top = baseline["top_module"]

ports = netlist["modules"][top]["ports"]

if any(p["direction"] == "inout" for p in ports.values()):
    raise ValueError("Inout ports need a custom testbench.")

inputs = [name for name, p in ports.items() if p["direction"] == "input"]

outputs = [name for name, p in ports.items() if p["direction"] == "output"]

lines = [
    "`timescale 1ns/1ps",
    "module tb;",
    " integer seed = 12345;",
    " integer i;",
]

# declare signals using actual port widths
for name, port in ports.items():
    width = len(port["bits"])
    kind = "reg" if port["direction"] == "input" else "wire"
    lines.append(f" {kind} [{width - 1}:0] {name};")

connections = ", ".join(f".{name}({name})" for name in ports)
lines.append(f" {top} dut ({connections});")
lines.extend(
    [
        " initial begin",
        ' $dumpfile("reports/smoke.vcd");',
        " $dumpvars(0, tb);",
        " for (i = 0; i < 100; i = i + 1) begin",
    ]
)

for name in inputs:
    width = len(ports[name]["bits"])
    chunks = math.ceil(width / 32)
    random_bits = ", ".join("$random(seed)" for _ in range(chunks))
    lines.append(f" {name} = {{{random_bits}}};")
lines.append(" #1;")

for name in outputs:
    lines.append(f' if ((^{name}) === 1\'bx) $fatal(1, "Unknown output: {name}, vector %0d", i);')
lines.extend(
    [
        " end",
        ' $display("SMOKE PASS: 100 input vectors");',
        " $finish;",
        " end",
        "endmodule",
    ]
)
testbench = REPORTS / "tb_auto.sv"
testbench.write_text("\n".join(lines), encoding="utf-8")

commands = [
    (
        "sim_compile.log",
        [
            "iverilog",
            "-g2012",
            "-s",
            "tb",
            "-o",
            "reports/smoke.out",
            "baseline.v",
            "reports/tb_auto.sv",
        ],
    ),
    (
        "simulation.log",
        ["vvp", "reports/smoke.out"],
    ),
]

for log_name, command in commands:
    print("Running:", " ".join(command))
    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    (REPORTS / log_name).write_text(
        result.stdout + "\n" + result.stderr,
        encoding="utf-8",
    )
    if result.returncode != 0:
        print(f"FAIL: inspect reports/{log_name}")
        print(result.stderr)
        raise SystemExit(result.returncode)
    print(f"PASS: {log_name}")

baseline["functional_simulation"] = {
    "status": "STIMULUS_SMOKE_PASS",
    "vectors": 100,
    "seed": 12345,
    "waveform": "reports/smoke.vcd",
    "functional_correctness_proven": False,
}

(REPORTS / "baseline_report.json").write_text(json.dumps(baseline, indent=2))

print("Simulation: PASS")
print("Waveform: reports/smoke.vcd")
