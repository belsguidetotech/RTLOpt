"""Adapt rtlbaseline execution stages for candidate evaluation."""

from dataclasses import replace
from pathlib import Path
from typing import Any

from agents.context import artifact_ref
from agents.schemas import ToolRunResult, VerificationResult
from rtlbaseline.config import DesignConfig
from rtlbaseline.stages.compile import compile_rtl
from rtlbaseline.stages.equivalence import check_equivalence
from rtlbaseline.stages.simulation import simulate_rtl


def normalize_tool_run(
    execution: dict[str, Any],
    *,
    tool: str,
    working_directory: Path,
    tool_version: str | None = None,
    timeout_seconds: float | None = None,
) -> ToolRunResult:
    """Convert a rtlbaseline execution record into a typed result."""
    return ToolRunResult(
        tool=tool,
        status=execution["status"],
        command=tuple(execution["command"]),
        working_directory=str(working_directory.resolve()),
        tool_version=tool_version,
        started_at_utc=execution["started_at_utc"],
        duration_seconds=execution["duration_seconds"],
        timeout_seconds=timeout_seconds,
        exit_code=execution["returncode"],
        log=artifact_ref(execution["log_file"]),
        error=execution.get("error"),
    )


class RTLBaselineAdapter:
    """Run existing rtlbaseline stages against a candidate RTL file."""

    def __init__(
        self, reference: DesignConfig, *, output_dir: str | Path, timeout_seconds: float = 120
    ):
        if timeout_seconds <= 0:
            raise ValueError("Timeout must be positive")
        self.reference = reference
        self.output_dir = Path(output_dir).resolve()
        self.timeout_seconds = timeout_seconds

    def candidate_config(self, candidate_path: str | Path) -> DesignConfig:
        """Create an isolated configuration using candidate RTL."""
        candidate = Path(candidate_path).resolve(strict=True)
        if not candidate.is_file():
            raise FileNotFoundError(candidate)
        if candidate.suffix.lower() not in {".v", ".sv"}:
            raise ValueError("Candidate must be a Verilog file")
        return replace(
            self.reference,
            rtl_files=(candidate,),
        )

    def compile_candidate(self, candidate_path: str | Path) -> VerificationResult:
        """Compile and elaborate candidate RTL."""
        config = self.candidate_config(candidate_path)
        result = compile_rtl(
            config,
            log_dir=self.output_dir / "compilation",
            timeout=self.timeout_seconds,
        )
        execution = normalize_tool_run(
            result["execution"],
            tool="iverilog",
            working_directory=config.manifest_path.parent,
            tool_version=result.get("tool_version"),
            timeout_seconds=self.timeout_seconds,
        )
        return VerificationResult(
            stage="compilation",
            status=result["status"],
            method="Icarus Verilog compilation and elaboration",
            tool_runs=(execution,),
            reason=(
                None if result["status"] == "PASS" else execution.error or "RTL compilation failed"
            ),
        )

    def simulate_candidate(
        self,
        candidate_path: str | Path,
        *,
        testbench_top: str,
        success_marker: str,
    ) -> VerificationResult:
        """Run the reference testbench against candidate RTL."""
        config = self.candidate_config(candidate_path)
        result = simulate_rtl(
            config,
            testbench_top=testbench_top,
            success_marker=success_marker,
            log_dir=self.output_dir / "simulation",
            timeout=self.timeout_seconds,
        )
        runs = [
            normalize_tool_run(
                result["compilation"],
                tool="iverilog",
                working_directory=config.manifest_path.parent,
                tool_version=result.get("iverilog_version"),
                timeout_seconds=self.timeout_seconds,
            )
        ]
        if result["execution"] is not None:
            runs.append(
                normalize_tool_run(
                    result["execution"],
                    tool="vvp",
                    working_directory=config.manifest_path.parent,
                    timeout_seconds=self.timeout_seconds,
                )
            )
        reason = None
        if result["status"] != "PASS":
            if result["failure_markers_found"]:
                reason = "Testbench failure markers detected: " + ", ".join(
                    result["failure_markers_found"]
                )
            elif (
                result["execution"] is not None
                and result["execution"]["status"] == "PASS"
                and not result["success_marker_found"]
            ):
                reason = "Expected testbench success marker was not found"
            else:
                reason = next(
                    (run.error for run in reversed(runs) if run.error),
                    "Simulation compilation or execution failed",
                )
        return VerificationResult(
            stage="simulation",
            status=result["status"],
            method="Finite self-checking RTL testbench",
            tool_runs=tuple(runs),
            reason=reason,
        )

    def formal_equivalence(
        self,
        candidate_path: str | Path,
    ) -> VerificationResult:
        """Require formal equivalence in both directions."""

        candidate = self.candidate_config(candidate_path).rtl_files[0]

        # Golden reference -> candidate
        forward = check_equivalence(
            self.reference,
            candidate_files=[candidate],
            log_dir=self.output_dir / "formal_equivalence" / "forward",
            timeout=self.timeout_seconds,
        )

        # Candidate -> golden reference
        reverse_reference = replace(
            self.reference,
            rtl_files=(candidate,),
        )

        reverse = check_equivalence(
            reverse_reference,
            candidate_files=self.reference.rtl_files,
            log_dir=self.output_dir / "formal_equivalence" / "reverse",
            timeout=self.timeout_seconds,
        )

        results = {
            "forward": forward,
            "reverse": reverse,
        }

        tool_runs = []
        evidence = []

        for direction, raw_result in results.items():
            execution = raw_result.get("execution")
            configuration = raw_result.get("configuration")
            proof_status = raw_result.get("proof_status")

            if execution is not None:
                if configuration is None:
                    raise ValueError(f"{direction} EQY execution missing configuration")

                config_path = Path(configuration["path"])

                tool_runs.append(
                    normalize_tool_run(
                        execution,
                        tool=f"eqy-{direction}",
                        working_directory=config_path.parent,
                        timeout_seconds=self.timeout_seconds,
                    )
                )

                evidence.append(artifact_ref(config_path))

            if proof_status is not None:
                evidence.append(artifact_ref(proof_status["path"]))

            proof_directory = raw_result.get("eqy_output_directory")

            if proof_directory is not None:
                partition_list = Path(proof_directory) / "partition.list"

                if partition_list.is_file():
                    evidence.append(artifact_ref(partition_list))

        statuses = {direction: result["status"] for direction, result in results.items()}

        # Both directions must pass.
        if all(status == "PASS" for status in statuses.values()):
            status = "PASS"

        elif "ERROR" in statuses.values():
            status = "ERROR"

        elif "TIMEOUT" in statuses.values():
            status = "TIMEOUT"

        elif "UNAVAILABLE" in statuses.values():
            status = "UNAVAILABLE"

        else:
            status = "NOT_PROVEN"

        reason = None

        if status != "PASS":
            reason = (
                f"Forward: {forward['status']} "
                f"({forward.get('reason')}); "
                f"Reverse: {reverse['status']} "
                f"({reverse.get('reason')})"
            )

        # Reject a PASS if EQY generated no proof partitions.
        if status == "PASS":
            for direction, raw_result in results.items():
                proof_directory = raw_result.get("eqy_output_directory")

                if proof_directory is None:
                    status = "ERROR"
                    reason = f"{direction} EQY proof directory missing"
                    break

                partition_list = Path(proof_directory) / "partition.list"

                if (
                    not partition_list.is_file()
                    or not partition_list.read_text(encoding="utf-8").strip()
                ):
                    status = "ERROR"
                    reason = f"{direction} EQY generated no proof partitions"
                    break

        return VerificationResult(
            stage="formal_equivalence",
            status=status,
            method="Bidirectional EQY formal equivalence",
            tool_runs=tuple(tool_runs),
            evidence=tuple(evidence),
            reason=reason,
        )
