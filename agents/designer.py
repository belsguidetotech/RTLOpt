"""
read verilog, spec, report
generate optimization hypothesis and verilog directly using llm or call coding agent
"""

import hashlib
import json
from pathlib import Path
from uuid import uuid4

from academy.agent import Agent, action
from ollama import AsyncClient


class DesignerAgent(Agent):
    def __init__(self, model: str = "gemma3:4b", host: str = "http://127.0.0.1:11434"):
        super().__init__()
        self.model = model
        self.host = host

    @action
    async def generate_verilog(
        self, rtl_path: str, spec_path: str, report_path: str, output_dir: str
    ) -> dict:
        rtl = Path(rtl_path).read_text(encoding="utf-8")
        spec = Path(spec_path).read_text(encoding="utf-8")
        report = json.loads(Path(report_path).read_text(encoding="utf-8"))
        metrics = {
            "overall_status": report.get("overall_status"),
            "technology_mapping": report.get("technology_mapping", {}).get("statistics", {}),
            "physical_ppa": report.get("physical_ppa", {}),
            "power": report.get("power", {}),
            "energy": report.get("energy", {}),
        }
        prompt = f"""
You are an RTL optimization engineer.

TASK:
Optimize the implementation while preserving its exact externally observable sequential behavior.

RULES: 
- Preserve the module name and ports.
- Preserve reset and enable behavior.
- Preserve cycle-by-cycle functional behavior.
- Do not change the specification or testbench.
- Do not invent PPA or energy measurement.
- Generate synthesizable Verilog.

REFERENCE RTL:
{rtl}

SPECIFICATION:
{spec}

BASELINE METRICS:
{json.dumps(metrics, indent=2)}

Return a JSON object containing exactly:
- "hypothesis": a concise optimization rationale
- "verilog": the complete candidate Verilog source
"""
        client = AsyncClient(host=self.host, timeout=180)
        response = await client.chat(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": ("You are an expert RTL designer. Return valid JSON only."),
                },
                {"role": "user", "content": prompt},
            ],
            format="json",
            options={
                "temperature": 0.1,
                "num_predict": 4096,
            },
        )
        result = json.loads(response.message.content or "{}")
        hypothesis = result.get("hypothesis")
        verilog = result.get("verilog")
        if not isinstance(hypothesis, str) or not hypothesis:
            raise ValueError("Model omitted optimization hypothesis")
        if not isinstance(verilog, str) or "module" not in verilog:
            raise ValueError("Model did not return Verilog source")
        candidate_id = uuid4().hex[:12]
        destination = Path(output_dir)
        destination.mkdir(parents=True, exist_ok=True)
        candidate_path = destination / f"{candidate_id}.v"
        candidate_path.write_text(
            verilog.rstrip() + "\n",
            encoding="utf-8",
        )
        return {
            "candidate_id": candidate_id,
            "rtl_path": str(candidate_path),
            "model": self.model,
            "hypothesis": hypothesis,
            "parent_sha256": hashlib.sha256(rtl.encode("utf-8")).hexdigest(),
            "candidate_sha256": hashlib.sha256(candidate_path.read_bytes()).hexdigest(),
            "status": "GENERATED_NOT_VERIFIED",
        }
