"""Compile and run self-checking RTL benchmark testbenches."""

import re
import tempfile
import time
from pathlib import Path

from rtlbaseline.backends.base import get_tool_version, run_tool, sha256_file
from rtlbaseline.config import DesignConfig
from rtlbaseline.native_expansion import native_case_count_ok
from rtlbaseline.native_pilot import validate_pilot
from rtlbaseline.oracle_dependencies import expand_oracle
from rtlbaseline.sv_bundle import materialize, simulation_command

FAILURE_MARKERS = ("========Failed========",)


def _simulator_output(log_file: str) -> str:
    """Read simulator output, excluding execution metadata."""
    log = Path(log_file).read_text(encoding="utf-8", errors="replace")
    start = "\n--- OUTPUT ---\n"
    end = "\n--- RESULT ---\n"

    if start not in log or end not in log:
        return ""

    return log.split(start, 1)[1].rsplit(end, 1)[0]


def simulate_rtl(
    config: DesignConfig,
    *,
    testbench_top: str,
    success_marker: str,
    log_dir: str | Path,
    failure_markers: tuple[str, ...] = FAILURE_MARKERS,
    timeout: float = 120,
    working_dir: str | Path | None = None,
) -> dict:
    """Validate RTL against a benchmark's self-checking testbench.

    A passing testbench is functional evidence, not a formal proof.
    """
    if len(config.testbenches) != 1:
        raise ValueError("Exactly one testbench is required for this evaluation")

    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", testbench_top):
        raise ValueError("Invalid testbench top module")

    if not success_marker or any(not marker for marker in failure_markers):
        raise ValueError("Simulation output markers must be nonempty")

    provenance = validate_pilot(
        config.manifest_path, testbench_top=testbench_top, success_marker=success_marker
    )
    if provenance is not None:
        failure_markers = tuple(dict.fromkeys((*failure_markers, *provenance["failure_markers"])))

    workdir = (
        Path(working_dir).resolve(strict=True)
        if working_dir is not None
        else config.manifest_path.parent
    )
    output_dir = Path(log_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    runtime_data = provenance.get("runtime_data", {}) if provenance else {}
    if runtime_data:
        # Isolate original file-backed test vectors from the repository and other attempts.
        workdir = Path(tempfile.mkdtemp(prefix="native_vectors_", dir=output_dir))
        for name, expected in runtime_data.items():
            source = config.manifest_path.parent / name
            if source.is_symlink() or sha256_file(source) != expected:
                raise ValueError(f"Native runtime data changed: {name}")
            (workdir / name).write_bytes(source.read_bytes())

    executable = output_dir / "functional_sim.vvp"
    testbench = config.testbenches[0]
    compiled_oracle = testbench
    if config.testbench_dependencies:
        compiled_oracle = output_dir / "oracle_expanded.sv"
        if compiled_oracle.is_symlink():
            raise ValueError("Unsafe materialized oracle path")
        compiled_oracle.write_text(
            expand_oracle(config.manifest_path.parent, testbench, config.testbench_dependencies),
            encoding="utf-8",
        )

    compile_command = [
        "iverilog",
        "-g2012",
        "-Wall",
        "-s",
        testbench_top,
        "-o",
        str(executable),
        *(str(path) for path in config.rtl_files),
        str(compiled_oracle),
    ]

    bundle_evidence = None
    if config.bundle is not None:
        if runtime_data:
            raise ValueError("Bundle runtime vectors require a separate pinned materialization")
        workdir, bundle_evidence = materialize(config, output_dir)
        compile_command = simulation_command(config, testbench_top)

    start = time.monotonic()
    compiled = run_tool(
        compile_command,
        cwd=workdir,
        log_dir=output_dir,
        name="simulation_compile",
        timeout=timeout,
    )

    report = {
        "status": compiled.status,
        "validation_kind": "BENCHMARK_TESTBENCH",
        "functional_correctness_proven": False,
        "tool": "verilator" if config.bundle else "iverilog/vvp",
        **(
            {
                "bundle": bundle_evidence,
                "verilator_version": get_tool_version(["verilator", "--version"], cwd=workdir),
            }
            if config.bundle
            else {"iverilog_version": get_tool_version(["iverilog", "-V"], cwd=workdir)}
        ),
        "testbench": {
            "path": str(testbench),
            "sha256": sha256_file(testbench),
            "top_module": testbench_top,
        },
        **(
            {
                "oracle_dependencies": {
                    str(path.relative_to(config.manifest_path.parent)): digest
                    for path, digest in config.testbench_dependencies
                },
                "expanded_oracle_sha256": sha256_file(compiled_oracle),
            }
            if config.testbench_dependencies
            else {}
        ),
        **({"native_pilot_provenance": provenance} if provenance is not None else {}),
        "compilation": compiled.to_dict(),
        "execution": None,
        "success_marker": success_marker,
        "success_marker_found": False,
        "failure_markers_found": [],
    }

    if compiled.status != "PASS":
        return report

    remaining = timeout - (time.monotonic() - start)
    if remaining <= 0:
        report.update(status="TIMEOUT", reason="Compilation exhausted the simulation budget")
        return report

    executed = run_tool(
        [str(workdir / "obj_dir" / f"V{testbench_top}")]
        if config.bundle
        else ["vvp", str(executable)],
        cwd=workdir,
        log_dir=output_dir,
        name="simulation_run",
        timeout=remaining,
    )

    output = _simulator_output(executed.log_file)

    failures = [marker for marker in failure_markers if marker in output]
    success = success_marker in output
    if provenance and not native_case_count_ok(
        output, provenance.get("expected_native_case_count")
    ):
        success = False
    if runtime_data:
        for name, expected in runtime_data.items():
            if sha256_file(workdir / name) != expected:
                raise ValueError(f"Native runtime data changed during simulation: {name}")
        report["native_runtime_data_sha256"] = runtime_data
        validate_pilot(
            config.manifest_path, testbench_top=testbench_top, success_marker=success_marker
        )

    report["execution"] = executed.to_dict()
    report["success_marker_found"] = success
    report["failure_markers_found"] = failures

    report["status"] = (
        executed.status
        if executed.status != "PASS"
        else "PASS"
        if success and not failures
        else "FAIL"
    )

    return report
