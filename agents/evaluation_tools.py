"""Candidate-aware adapters for the existing rtlbaseline EDA stages.
These wrappers retain each stages's raw status and evidence.
The evaluator agen will interpret those results under an evaluationpolicy in a later step.
"""

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agents.candidate_validation import ValidatedCandidate, validate_candidate
from agents.schemas import EvaluationRequest
from rtlbaseline.runner import synthesize_mapped
from rtlbaseline.stages.compile import compile_rtl
from rtlbaseline.stages.equivalence import check_equivalence
from rtlbaseline.stages.simulation import FAILURE_MARKERS, simulate_rtl
from rtlbaseline.stages.synthesis import synthesize_generic


@dataclass(frozen=True)
class CandidateToolAdapter:
    """Revalidate the candidate before each existing EDA stage runs."""

    validated: ValidatedCandidate

    @classmethod
    def from_request(
        cls, request: EvaluationRequest, *, candidate_root: str | Path
    ) -> "CandidateToolAdapter":
        return cls(validate_candidate(request, candidate_root=candidate_root))

    def _checked(self, log_dir: str | Path, timeout: float) -> tuple[ValidatedCandidate, Path]:
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("EDA timeout must be a positive finite number")
        current = validate_candidate(
            self.validated.request, candidate_root=self.validated.candidate_root
        )
        if current.candidate_files != self.validated.candidate_files:
            raise ValueError("Candidate file paths changed since initial validation")
        output = Path(log_dir).resolve()
        benchmark = current.reference_config.manifest_path.parent.resolve()
        if output.is_relative_to(benchmark) or benchmark.is_relative_to(output):
            raise ValueError("EDA output directory overlaps frozen benchmark inputs")
        if not output.is_relative_to(current.candidate_root) or output == current.candidate_root:
            raise ValueError("EDA output directory must be inside the candidate attempt diretocyr")
        return current, output

    def _check_unchanged(self) -> None:
        """Reject a tool result if any candidate or frozen input changed during execution."""
        validate_candidate(self.validated.request, candidate_root=self.validated.candidate_root)

    def run_compilation(self, *, log_dir: str | Path, timeout: float = 120) -> dict[str, Any]:
        current, output = self._checked(log_dir, timeout)
        result = compile_rtl(
            current.candidate_config,
            log_dir=output,
            timeout=timeout,
            working_dir=current.candidate_root,
        )
        self._check_unchanged()
        return result

    def run_simulation(
        self,
        *,
        testbench_top: str,
        success_marker: str,
        log_dir: str | Path,
        failure_markers: tuple[str, ...] = FAILURE_MARKERS,
        timeout: float = 120,
    ) -> dict[str, Any]:
        current, output = self._checked(log_dir, timeout)
        result = simulate_rtl(
            current.candidate_config,
            testbench_top=testbench_top,
            success_marker=success_marker,
            log_dir=output,
            failure_markers=failure_markers,
            timeout=timeout,
            working_dir=current.candidate_root,
        )
        self._check_unchanged()
        return result

    def run_formal(
        self, *, log_dir: str | Path, timeout: float = 300, depth: int = 12
    ) -> dict[str, Any]:
        current, output = self._checked(log_dir, timeout)
        result = check_equivalence(
            current.reference_config,
            candidate_files=current.candidate_config.rtl_files,
            log_dir=output,
            timeout=timeout,
            depth=depth,
        )
        self._check_unchanged()
        return result

    def run_generic_synthesis(self, *, log_dir: str | Path, timeout: float = 300) -> dict[str, Any]:
        """
        Run generic synthesis (e.g. Yosys) on the validated RTL file.
        Return a dict with synthesis results (area, cell count, etc.).
        """
        current, output = self._checked(log_dir, timeout)
        synthres = synthesize_generic(
            current.candidate_config,
            log_dir=output,
            timeout=timeout,
            working_dir=current.candidate_root,
        )
        self._check_unchanged()
        return synthres

    def run_mapped_synthesis(
        self, *, liberty: str | Path, log_dir: str | Path, timeout: float = 300
    ) -> dict[str, Any]:
        current, output = self._checked(log_dir, timeout)
        if current.reference_config.bundle is not None:
            raise ValueError("Bundle mapped synthesis is not supported; use routed PPA")
        lib = Path(liberty).resolve(strict=True)
        if not lib.is_file() or lib.is_relative_to(current.candidate_root):
            raise ValueError("The Liberty file must be a trusted file outside the candidate root")
        result = synthesize_mapped(
            current.candidate_config,
            liberty=lib,
            log_dir=output,
            timeout=timeout,
            working_dir=current.candidate_root,
        )
        self._check_unchanged()
        return result
