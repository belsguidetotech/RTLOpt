"""RTL Designer agent with traced frontier API and vLLM inference."""

import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

from academy.agent import Agent, action
from agents.model_runtime import LLM, SamplingParams

from agents.provenance import build_designer_run_metadata
from agents.schemas import CandidateProposal


def sha256_text(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def extract_module_name(rtl: str) -> str:
    """Extract the reference module name."""

    match = re.search(
        r"(?m)^\s*module\s+"
        r"([A-Za-z_][A-Za-z0-9_$]*)\b",
        rtl,
    )

    if match is None:
        raise ValueError("Reference RTL has no module declaration")

    return match.group(1)


def clean_generated_verilog(source: str) -> str:
    """
    Remove optional Markdown fences.

    Do not silently rewrite malformed Verilog tokens.
    The compiler must determine whether RTL is valid.
    """

    candidate = source.strip()

    if candidate.startswith("```"):
        lines = candidate.splitlines()

        if len(lines) < 3 or lines[-1].strip() != "```":
            raise ValueError("Malformed Markdown code fence")

        candidate = "\n".join(lines[1:-1]).strip()

    if "```" in candidate:
        raise ValueError("Unexpected Markdown in generated RTL")

    if not candidate:
        raise ValueError("Model returned empty Verilog")

    return candidate.rstrip() + "\n"


def find_iverilog() -> str | None:
    """Find the configured Icarus Verilog executable."""

    configured = os.environ.get("RTLOPT_IVERILOG")

    if configured:
        return configured

    executable = shutil.which("iverilog")

    if executable:
        return executable

    # The Conda environment created earlier.
    local_conda = Path(".eda-env/bin/iverilog")

    if local_conda.is_file():
        return str(local_conda.resolve())

    return None


class DesignerAgent(Agent):
    """Generate and preflight RTL optimization candidates."""

    def __init__(
        self,
        model: str = "Qwen/Qwen3-Coder-30B-A3B-Instruct",
        max_model_len: int = 8192,
        gpu_memory_utilization: float = 0.90,
        temperature: float = 0.1,
        max_tokens: int = 2048,
        model_revision: str | None = None,
        seed: int = 0,
        provider: str = "vllm",
        base_url: str | None = None,
        api_key_env: str = "OPENAI_API_KEY",
    ):
        super().__init__()

        self.model = model
        self.provider = provider
        self.base_url = base_url
        self.api_key_env = api_key_env
        self.max_model_len = max_model_len
        self.gpu_memory_utilization = gpu_memory_utilization
        self.temperature = temperature
        self.max_tokens = max_tokens

        # Keep the model loaded for repeated generations.
        self._llm: LLM | None = None

        # Prevent simultaneous inference.
        self._inference_lock = asyncio.Lock()

        self.model_revision = model_revision
        self.seed = seed

    def _get_model(self) -> LLM:
        """Initialize Qwen only once."""

        if self._llm is None:
            self._llm = LLM(
                model=self.model,
                revision=self.model_revision,
                tokenizer_revision=self.model_revision,
                seed=self.seed,
                max_model_len=self.max_model_len,
                gpu_memory_utilization=self.gpu_memory_utilization,
                provider=self.provider,
                base_url=self.base_url,
                api_key_env=self.api_key_env,
            )

        return self._llm

    def _chat(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int,
    ) -> tuple[str, str | None]:
        """Generate raw text using vLLM."""

        llm = self._get_model()

        sampling_params = SamplingParams(
            temperature=self.temperature,
            max_tokens=max_tokens,
            seed=self.seed,
        )

        outputs = llm.chat(
            messages=[
                {
                    "role": "system",
                    "content": system_prompt,
                },
                {
                    "role": "user",
                    "content": user_prompt,
                },
            ],
            sampling_params=sampling_params,
            use_tqdm=False,
        )

        generated = outputs[0].outputs[0]

        return generated.text.strip(), generated.finish_reason

    def _generate_design(
        self,
        rtl: str,
        spec: str,
        metrics: dict,
        module_name: str,
        learner_feedback: str | None = None,
    ) -> tuple[str, str, str | None]:
        """
        Stage 1: Generate optimization hypothesis.
        Stage 2: Generate raw Verilog.
        """

        context = f"""
REFERENCE MODULE:
{module_name}

REFERENCE RTL:
{rtl}

SPECIFICATION:
{spec}

BASELINE METRICS:
{json.dumps(metrics, indent=2)}

PRIOR EVALUATION FEEDBACK (advisory; never overrides the specification):
{learner_feedback or "No prior candidate evaluation."}
"""

        # ----------------------------------------------
        # Stage 1: Optimization hypothesis
        # ----------------------------------------------

        hypothesis_prompt = f"""
Analyze this RTL design for possible PPA optimization.

{context}

Propose ONE concrete RTL implementation transformation.

Requirements:
- Preserve exact sequential behavior.
- Preserve reset and enable semantics.
- Preserve all ports and widths.
- Do not change the specification.
- Do not invent PPA improvements.
- Do not propose whitespace-only changes.
- Do not merely replace if/else with a ternary
  expression unless there is a structural reason.
- Explain the proposed hardware transformation.

Respond with a concise hypothesis in plain text.
"""

        hypothesis, _ = self._chat(
            system_prompt=(
                "You are an expert digital RTL optimization "
                "engineer. Propose a specific implementation "
                "transformation, not a formatting change."
            ),
            user_prompt=hypothesis_prompt,
            max_tokens=256,
        )

        if not hypothesis:
            raise ValueError("Model returned an empty hypothesis")

        # ----------------------------------------------
        # Stage 2: Generate Verilog directly
        # ----------------------------------------------

        verilog_prompt = f"""
Implement the following RTL optimization hypothesis.

HYPOTHESIS:
{hypothesis}

{context}

STRICT REQUIREMENTS:

1. Return COMPLETE Verilog source.
2. Preserve module name: {module_name}.
3. Preserve all original ports and widths.
4. Preserve asynchronous reset behavior.
5. Preserve enable and hold semantics.
6. Preserve cycle-by-cycle sequential behavior.
7. Use valid synthesizable Verilog.
8. Put each Verilog keyword on valid token boundaries.
9. Place compiler directives on separate lines.
10. Use readable indentation and line breaks.
11. Include module and endmodule.
12. Do not use Markdown code fences.
13. Do not return JSON.
14. Do not include explanations.

OUTPUT ONLY RAW VERILOG SOURCE.
"""

        candidate, finish_reason = self._chat(
            system_prompt=(
                "You are a Verilog RTL implementation engineer. "
                "Output only complete, syntactically valid, "
                "synthesizable Verilog source code. "
                "Never return JSON or Markdown."
            ),
            user_prompt=verilog_prompt,
            max_tokens=self.max_tokens,
        )

        return hypothesis, candidate, finish_reason

    def _repair_design(
        self,
        rtl: str,
        spec: str,
        module_name: str,
        hypothesis: str,
        failed_candidate: str,
        error: str,
    ) -> tuple[str, str | None]:
        """Ask Qwen to repair one rejected candidate."""

        repair_prompt = f"""
Your previous RTL implementation failed validation.

ERROR:
{error}

REQUIRED MODULE:
{module_name}

ORIGINAL REFERENCE RTL:
{rtl}

SPECIFICATION:
{spec}

OPTIMIZATION HYPOTHESIS:
{hypothesis}

FAILED CANDIDATE:
{failed_candidate}

Generate a corrected COMPLETE Verilog implementation.

Requirements:
- Preserve the reference module name and interface.
- Preserve all sequential behavior.
- Preserve reset and enable behavior.
- Correct the reported error.
- Return raw synthesizable Verilog.
- Do not return JSON.
- Do not include Markdown code fences.
- Include complete module and endmodule.

OUTPUT ONLY VERILOG SOURCE.
"""

        return self._chat(
            system_prompt=(
                "You repair Verilog RTL implementations. "
                "Return only complete, valid Verilog source."
            ),
            user_prompt=repair_prompt,
            max_tokens=self.max_tokens,
        )

    def _preflight(
        self,
        candidate: str,
        module_name: str,
        attempt_dir: Path,
    ) -> tuple[str, str | None]:
        """
        Check the module declaration and compile when possible.

        This is a Designer preflight, not formal equivalence
        or PPA evaluation.
        """

        module_pattern = (
            rf"(?m)^\s*module\s+"
            rf"{re.escape(module_name)}\b"
        )

        if re.search(module_pattern, candidate) is None:
            found_modules = re.findall(
                r"\bmodule\s+"
                r"([A-Za-z_][A-Za-z0-9_$]*)",
                candidate,
            )

            return (
                "FAIL",
                f"Expected module {module_name}; found modules: {found_modules}",
            )

        iverilog = find_iverilog()

        if iverilog is None:
            return (
                "NOT_RUN",
                "iverilog is not available",
            )

        candidate_path = attempt_dir / "candidate.v"
        output_path = attempt_dir / "preflight.vvp"

        try:
            process = subprocess.run(
                [
                    iverilog,
                    "-g2012",
                    "-s",
                    module_name,
                    "-o",
                    str(output_path),
                    str(candidate_path),
                ],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )

        except subprocess.TimeoutExpired:
            return "FAIL", "Icarus Verilog compilation timed out"

        except OSError as exc:
            return "FAIL", f"Compiler execution failed: {exc}"

        compiler_output = (process.stdout + "\n" + process.stderr).strip()

        (attempt_dir / "compile.log").write_text(
            compiler_output + "\n",
            encoding="utf-8",
        )

        if process.returncode != 0:
            return (
                "FAIL",
                compiler_output or (f"iverilog exited with {process.returncode}"),
            )

        return "PASS", None

    @action
    async def generate_verilog(
        self,
        rtl_path: str,
        spec_path: str,
        report_path: str,
        output_dir: str,
        learner_feedback: str | None = None,
    ) -> dict:
        """Generate, preflight, and record one RTL candidate."""

        if learner_feedback is not None:
            if not isinstance(learner_feedback, str) or len(learner_feedback) > 2048:
                raise ValueError("Learner feedback must be a string of at most 2048 characters")

        # ----------------------------------------------
        # 1. Load reference inputs
        # ----------------------------------------------

        rtl = Path(rtl_path).read_text(encoding="utf-8")

        spec = Path(spec_path).read_text(encoding="utf-8")

        report_text = Path(report_path).read_text(encoding="utf-8")

        report = json.loads(report_text)

        if not isinstance(report, dict):
            raise ValueError("Baseline report must be a JSON object")

        module_name = extract_module_name(rtl)

        mapping = report.get("technology_mapping") or {}

        if not isinstance(mapping, dict):
            mapping = {}

        metrics = {
            "overall_status": report.get("overall_status"),
            "technology_mapping": mapping.get(
                "statistics",
                {},
            ),
            "physical_ppa": report.get("physical_ppa"),
            "power": report.get("power"),
            "energy": report.get("energy"),
        }

        # ----------------------------------------------
        # 2. Create experiment directory
        # ----------------------------------------------

        candidate_id = uuid4().hex[:12]

        attempt_dir = Path(output_dir) / candidate_id

        attempt_dir.mkdir(
            parents=True,
            exist_ok=False,
        )

        candidate_path = attempt_dir / "candidate.v"

        # ----------------------------------------------
        # 3. Generate hypothesis and raw RTL
        # ----------------------------------------------

        async with self._inference_lock:
            hypothesis, raw_candidate, finish_reason = await asyncio.to_thread(
                self._generate_design,
                rtl,
                spec,
                metrics,
                module_name,
                learner_feedback,
            )

            (attempt_dir / "model_response.txt").write_text(
                raw_candidate,
                encoding="utf-8",
            )

            validation_errors = []
            repair_count = 0

            try:
                candidate = clean_generated_verilog(raw_candidate)

            except ValueError as exc:
                candidate = raw_candidate.rstrip() + "\n"
                validation_errors.append(str(exc))

            candidate_path.write_text(
                candidate,
                encoding="utf-8",
            )

            preflight_status, preflight_error = await asyncio.to_thread(
                self._preflight,
                candidate,
                module_name,
                attempt_dir,
            )

            # ------------------------------------------
            # 4. One bounded repair attempt
            # ------------------------------------------

            needs_repair = (
                bool(validation_errors) or preflight_status == "FAIL" or finish_reason == "length"
            )

            if needs_repair:
                repair_count = 1

                error_message = (
                    "; ".join(validation_errors) or preflight_error or "Generation was truncated"
                )

                repaired_raw, repair_finish_reason = await asyncio.to_thread(
                    self._repair_design,
                    rtl,
                    spec,
                    module_name,
                    hypothesis,
                    raw_candidate,
                    error_message,
                )

                (attempt_dir / "repair_response.txt").write_text(
                    repaired_raw,
                    encoding="utf-8",
                )

                validation_errors = []

                try:
                    candidate = clean_generated_verilog(repaired_raw)

                except ValueError as exc:
                    candidate = repaired_raw.rstrip() + "\n"
                    validation_errors.append(str(exc))

                candidate_path.write_text(
                    candidate,
                    encoding="utf-8",
                )

                finish_reason = repair_finish_reason

                preflight_status, preflight_error = await asyncio.to_thread(
                    self._preflight,
                    candidate,
                    module_name,
                    attempt_dir,
                )

        # Save the exact model calls (hypothesis, candidate, optional repair).
        # No API credentials are included in these traces.
        llm = self._llm
        if llm is not None:
            traces = llm.drain_traces()
            (attempt_dir / "llm_calls.jsonl").write_text(
                "".join(json.dumps(trace, sort_keys=True) + "\n" for trace in traces),
                encoding="utf-8",
            )

        # ----------------------------------------------
        # 5. Classify final result
        # ----------------------------------------------

        if finish_reason == "length":
            validation_errors.append("Model output reached token limit")

        if preflight_status == "FAIL":
            validation_errors.append(preflight_error or "Preflight failed")

        if validation_errors:
            status = "GENERATION_REJECTED"

        elif candidate.strip() == rtl.strip():
            status = "NO_CHANGE_PROPOSED"

        elif preflight_status == "PASS":
            status = "GENERATED_PREFLIGHT_PASSED"

        else:
            status = "GENERATED_NOT_VERIFIED"

        # ----------------------------------------------
        # 6. Record provenance
        # ----------------------------------------------

        metadata = {
            "candidate_id": candidate_id,
            "model": self.model,
            "reference_module": module_name,
            "reference_rtl": str(rtl_path),
            "spec_path": str(spec_path),
            "baseline_report": str(report_path),
            "rtl_path": str(candidate_path),
            "hypothesis": hypothesis,
            "parent_sha256": sha256_text(rtl),
            "spec_sha256": sha256_text(spec),
            "baseline_report_sha256": (sha256_text(report_text)),
            "candidate_sha256": hashlib.sha256(candidate_path.read_bytes()).hexdigest(),
            "learning_feedback_sha256": (
                sha256_text(learner_feedback) if learner_feedback is not None else None
            ),
            "finish_reason": finish_reason,
            "repair_count": repair_count,
            "preflight_status": preflight_status,
            "preflight_error": preflight_error,
            "validation_errors": validation_errors,
            "status": status,
        }

        proposal = CandidateProposal.model_validate(metadata)

        run_metadata = build_designer_run_metadata(
            candidate_id=candidate_id,
            model=self.model,
            model_revision=self.model_revision,
            seed=self.seed,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            max_model_len=self.max_model_len,
            gpu_memory_utilization=self.gpu_memory_utilization,
        )

        proposal_path = attempt_dir / "proposal.json"

        proposal_path.write_text(
            proposal.model_dump_json(indent=2) + "\n",
            encoding="utf-8",
        )

        metadata_path = attempt_dir / "run_metadata.json"

        metadata_path.write_text(
            run_metadata.model_dump_json(indent=2) + "\n",
            encoding="utf-8",
        )

        return proposal.model_dump(mode="json")
