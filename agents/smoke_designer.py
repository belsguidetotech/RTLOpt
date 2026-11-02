import json
from pathlib import Path
from uuid import uuid4

from ollama import chat

root = Path("benchmarks/open_source/rtllm/counter_12")

rtl = (root / "verified_counter_12.v").read_text()

spec = (root / "design_description.txt").read_text()

report_path = Path("reports/baselines/rtllm/counter_12/rebuilt/baseline_report.json")

report = json.loads(report_path.read_text())

metrics = {
    "technology_mapping": report.get("technology_mapping"),
    "physical_ppa": report.get("physical_ppa"),
    "power": report.get("power"),
    "energy": report.get("energy"),
}

prompt = f"""
You are an expert RTL optimization engineer.

Your task is to investigate whether thr provided RTL can be improved under existing functional constraints.

Analyze:
1. State register requirements.
2. Combinational logic structure.
3. Critical-path contributors.
4. Reset and enable logic.
5. Technology mapping and baseline PPA.

Propose one concrete, synthesizable RTL transformation.

Your hypothesis must explain:
- What logic changes.
- Why the transformation might improve area, delay, or power.
- What correctness risks exist.
- How EDA evaluation will test the hypothesis.

Do not claim a PPA improvement without measurements.

If no viable transformation is identified, report that explicitly rather than rewriting the same RTL.

Return the required JSON struture.

Requirements:
- Preserve the original module name and port interface.
- Preserve all sequential behavior.
- Preserve asynchronous reset and enable/hold semantics.
- Do not modify the specification.
- Do not assume an optimization improves PPA without EDA results.
- Generate synthesizable Verilog.
- The "verilog" field must contain raw Verilog source.
- Do not include Markdown code fenes.
- Do not include explanations inside the Verilog source.
- Return valid JSON matching the required schema.
- The "hypothesis" field must explain a concrete RTL transformation.
- The "verilog" field must contain raw synthesizable Verilog.
- Preserve the original interface and sequential behavior.
- If no meaningful optimization can be proposed, explain why.
- Do not claim PPA improvements without measurements.

SPECIFICATION:
{spec}

REFERENCE VERILOG:
{rtl}

BASELINE REPORT:
{json.dumps(metrics, indent=2)}

Return JSON with two keys:
1. "hypothesis": explain the proposed transformation.
2. "verilog": complete candidate Verilog source.
"""

DESIGNER_SCHEMA = {
    "type": "object",
    "properties": {
        "hypothesis": {
            "type": "string",
        },
        "verilog": {
            "type": "string",
        },
    },
    "required": ["hypothesis", "verilog"],
    "additionalProperties": False,
}

response = chat(
    model="qwen2.5-coder:7b",
    messages=[
        {
            "role": "system",
            "content": (
                "You are an RTL optimization engineer. "
                "Return a JSON object containing exactly "
                "two fields: hypothesis and verilog."
            ),
        },
        {"role": "user", "content": prompt},
    ],
    format=DESIGNER_SCHEMA,
    options={
        "temperature": 0,
        "num_ctx": 8192,
        "num_predict": 4096,
    },
)

raw_response = response.message.content

print("raw llm response:")
print(raw_response)

print("prompt tokens:", response.prompt_eval_count)
print("generated tokens:", response.eval_count)
print("completion reason:", response.done_reason)

try:
    result = json.loads(raw_response)
except json.JSONDecodeError as exc:
    raise ValueError(
        "Designer generated incomplete or invalid JSON.\n"
        f"completion reason: {response.done_reason}\n"
        f"generated tokens: {response.eval_count}\n"
        f"last 300 characters: {raw_response[-300:]}"
    ) from exc

hypothesis = result["hypothesis"]

candidate = result["verilog"].strip()

if candidate.startswith("```"):
    lines = candidate.splitlines()
    if len(lines) < 3 or lines[-1].strip() != "```":
        raise ValueError("Wrong Verilog code fence")
    candidate = "\n".join(lines[1:-1]).strip()
if "```" in candidate:
    raise ValueError("Unexpected Markdown in generated RTL")
candidate += "\n"

if not candidate.strip() or "module verified_counter_12" not in candidate:
    raise ValueError("Candidate lacks the expected RTL module")

if candidate.strip() == rtl.strip():
    raise ValueError("Model returned unchanged RTL")

attempt_id = uuid4().hex[:12]

output_dir = Path("experiments/counter_12") / attempt_id

output_dir.mkdir(parents=True, exist_ok=False)

(output_dir / "candidate.v").write_text(candidate)

(output_dir / "proposal.json").write_text(
    json.dumps(
        {
            "model": "gemma3:4b",
            "hypothesis": hypothesis,
            "status": "GENERATED_NOT_VERIFIED",
        },
        indent=2,
    )
)

print("Hypothesis:", hypothesis)
print("Candidate:", output_dir / "candidate.v")
