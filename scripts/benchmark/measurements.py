"""Opt-in, read-only supplemental benchmark measurements on audited RTL.

Run outside the campaign checkout/evidence. No model calls, no candidate edits,
no regenerated tests. Supplemental tool runs do not change campaign verdicts.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import tomllib
from pathlib import Path

from rtlbaseline.backends.base import get_tool_version, run_tool, sha256_file

SCHEMA = "rtlrecipe.benchmark.measurement-policy.v1"
TOOLS = {
    "verilator": ["--version"],
    "verilator_coverage": ["--version"],
    "yosys": ["-V"],
}
METHOD = "rtlrecipe.local-supplement.v1"


def task(status, reason, **metadata):
    return {"status": status, "reason": reason, **metadata}


def tool_identity(name, cwd):
    exe = shutil.which(name)
    if exe is None:
        return None
    version = get_tool_version([exe, *TOOLS[name]], cwd=cwd)
    if not version:
        return None
    return {"version": version, "executable_sha256": sha256_file(Path(exe).resolve())}


def build_tool_identity(path, cwd):
    # Preserve the invocation name (clang++ may be a symlink to clang).
    exe = Path(path).absolute()
    if not exe.is_file() or not re.fullmatch(r"/[A-Za-z0-9_./+@-]+", str(exe)):
        raise ValueError("Coverage build tool must be an absolute, Make-safe executable path")
    version = get_tool_version([str(exe), "--version"], cwd=cwd)
    if not version:
        raise ValueError(f"Cannot identify coverage build tool: {exe}")
    return {"path": str(exe), "version": version, "executable_sha256": sha256_file(exe)}


def freeze(
    output: Path, liberty: Path | None, *, cxx: Path | None = None, make: Path | None = None
):
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    pins = {
        "schema_version": SCHEMA,
        "method": METHOD,
        "tools": {name: tool_identity(name, output.parent) for name in TOOLS},
        "liberty": None,
    }
    if cxx is not None:
        make = make or shutil.which("make")
        if make is None:
            raise ValueError("Coverage build requires GNU make")
        pins["coverage_build"] = {
            "cxx": build_tool_identity(cxx, output.parent),
            "make": build_tool_identity(make, output.parent),
        }
    elif make is not None:
        raise ValueError("--make requires --cxx")
    if liberty is not None:
        liberty = liberty.resolve(strict=True)
        pins["liberty"] = {"path": str(liberty), "sha256": sha256_file(liberty)}
    with output.open("x", encoding="utf-8") as stream:
        json.dump(pins, stream, indent=2)
        stream.write("\n")
    return pins


def log_output(path):
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    return text.split("\n--- OUTPUT ---\n", 1)[1].rsplit("\n--- RESULT ---\n", 1)[0]


def lint_counts(output):
    counts = {}
    for line in output.splitlines():
        match = re.match(r"^%(Warning|Error)(?:-([A-Z0-9_]+))?:", line)
        if match:
            key = match.group(1) + ":" + (match.group(2) or "UNCLASSIFIED")
            counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items()))


def line_coverage(info, rtl_files, cwd):
    """Read unique instrumented DUT source lines only, not oracle/harness lines."""
    wanted = {Path(p).resolve() for p in rtl_files}
    current = None
    points = {}
    for line in info.splitlines():
        if line.startswith("SF:"):
            current = (cwd / line[3:]).resolve()
        elif line.startswith("DA:") and current in wanted:
            number, count, *_ = line[3:].split(",")
            key = (current, int(number))
            hits = int(count)
            if key[1] <= 0 or hits < 0:
                raise ValueError("Invalid coverage record")
            points[key] = max(points.get(key, 0), hits)
        elif line == "end_of_record":
            current = None
    if not points:
        return None
    hit = sum(count > 0 for count in points.values())
    return {
        "instrumented_dut_lines": len(points),
        "hit_dut_lines": hit,
        "line_coverage_pct": 100 * hit / len(points),
        "source_files_with_points": len({key[0] for key in points}),
        "dut_source_file_count": len(wanted),
    }


def artifact(path):
    path = Path(path)
    return {"path": str(path), "sha256": sha256_file(path)}


def execution_evidence(result):
    return {
        "status": result.status,
        "returncode": result.returncode,
        "duration_seconds": result.duration_seconds,
        "log": artifact(result.log_file),
    }


def suppressed_quality(config):
    # Do not reward candidate-provided lint/coverage pragmas.
    pattern = r"(?i)\b(?:verilator\s+(?:lint_off|coverage_off)|coverage\s+off)\b"
    return any(re.search(pattern, p.read_text(errors="replace")) for p in config.rtl_files)


class MeasurementPass:
    def __init__(self, policy_path, output, repo):
        self.policy_path = Path(policy_path).resolve(strict=True)
        self.policy_sha = sha256_file(self.policy_path)
        self.policy = json.loads(self.policy_path.read_text())
        if (
            self.policy.get("schema_version") != SCHEMA
            or self.policy.get("method") != METHOD
            or set(self.policy.get("tools", {})) != set(TOOLS)
        ):
            raise ValueError("Invalid supplemental measurement policy")
        self.root = Path(output).resolve()
        self.repo = Path(repo).resolve(strict=True)
        if self.root.is_relative_to(self.repo) or self.repo.is_relative_to(self.root):
            raise ValueError("Supplemental output must be disjoint from original checkout")
        self.root.mkdir(parents=True, exist_ok=False)

    def check_tool(self, name, cwd):
        expected = self.policy["tools"][name]
        if expected is None:
            return False
        if tool_identity(name, cwd) != expected:
            raise ValueError(f"Supplemental tool identity changed: {name}")
        if sha256_file(self.policy_path) != self.policy_sha:
            raise ValueError("Supplemental policy changed")
        return True

    def coverage_build_command(self, cwd):
        if sha256_file(self.policy_path) != self.policy_sha:
            raise ValueError("Supplemental policy changed")
        pins = self.policy.get("coverage_build")
        if pins is None:
            return None
        if set(pins) != {"cxx", "make"}:
            raise ValueError("Invalid coverage build policy")
        for role in ("cxx", "make"):
            expected = pins[role]
            if build_tool_identity(expected["path"], cwd) != expected:
                raise ValueError(f"Coverage build tool identity changed: {role}")
        cxx = pins["cxx"]["path"]
        make = pins["make"]["path"]
        return [
            "/usr/bin/env",
            "-u",
            "MAKEFLAGS",
            "-u",
            "MFLAGS",
            "-u",
            "GNUMAKEFLAGS",
            f"MAKE={make}",
            "verilator",
            "-MAKEFLAGS",
            f"CXX={cxx}",
            "-MAKEFLAGS",
            f"LINK={cxx}",
        ]

    def lint(self, cfg, directory):
        if not self.check_tool("verilator", directory):
            return task("NOT_MEASURED", "Verilator absent at measurement policy freeze")
        if suppressed_quality(cfg):
            return task("NOT_MEASURED", "RTL contains a lint/coverage suppression directive")
        cmd = [
            "verilator",
            "--lint-only",
            "--timing",
            "--Wall",
            "-Wno-fatal",
            "--top-module",
            cfg.top_module,
            "--Mdir",
            str(directory / "obj_dir"),
            *(str(p) for p in cfg.rtl_files),
        ]
        result = run_tool(cmd, cwd=directory, log_dir=directory, name="lint", timeout=120)
        self.check_tool("verilator", directory)
        counts = lint_counts(log_output(result.log_file))
        return task(
            "MEASURED" if result.status == "PASS" else result.status,
            "Diagnostics only; no universal quality threshold",
            diagnostics=counts,
            warning_count=sum(v for k, v in counts.items() if k.startswith("Warning:")),
            error_count=sum(v for k, v in counts.items() if k.startswith("Error:")),
            evidence=execution_evidence(result),
        )

    def coverage(self, cfg, directory, experiment, native):
        from rtlbaseline.native_expansion import native_case_count_ok
        from rtlbaseline.oracle_dependencies import expand_oracle
        from rtlbaseline.stages.simulation import FAILURE_MARKERS

        if not all(
            self.check_tool(name, directory) for name in ("verilator", "verilator_coverage")
        ):
            return task("NOT_MEASURED", "Pinned Verilator/coverage tools unavailable")
        build_command = self.coverage_build_command(directory)
        if build_command is None:
            return task("NOT_MEASURED", "Coverage build C++ compiler and make are not pinned")
        if len(cfg.testbenches) != 1 or suppressed_quality(cfg):
            return task("NOT_MEASURED", "Unsupported oracle or RTL coverage suppression")
        testbench = cfg.testbenches[0]
        if cfg.testbench_dependencies:
            testbench = directory / "oracle_expanded.sv"
            testbench.write_text(
                expand_oracle(
                    cfg.manifest_path.parent, cfg.testbenches[0], cfg.testbench_dependencies
                ),
                encoding="utf-8",
            )
        runtime_data = native.get("runtime_data", {})
        for name, digest in runtime_data.items():
            path = cfg.manifest_path.parent / name
            target = directory / name
            if (
                not target.resolve().is_relative_to(directory)
                or path.is_symlink()
                or sha256_file(path) != digest
            ):
                raise ValueError("Original runtime data not verified")
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                raise ValueError("Runtime data would overwrite supplemental output")
            target.write_bytes(path.read_bytes())
        top = experiment.testbench_top
        obj = directory / "obj_dir"
        result = run_tool(
            [
                *build_command,
                "--binary",
                "--timing",
                "--assert",
                "--coverage-line",
                "-Wno-fatal",
                "-j",
                "1",
                "--top-module",
                top,
                "--Mdir",
                str(obj),
                *(str(p) for p in cfg.rtl_files),
                str(testbench),
            ],
            cwd=directory,
            log_dir=directory,
            name="coverage_build",
            timeout=300,
        )
        self.coverage_build_command(directory)
        evidence = {
            "build": execution_evidence(result),
            "pinned_host_build": self.policy["coverage_build"],
        }
        if result.status != "PASS":
            return task(
                "NOT_MEASURED",
                "Supplemental coverage build failed; inspect tool/compiler log",
                evidence=evidence,
            )
        data = directory / "coverage.dat"
        sim = run_tool(
            [str(obj / f"V{top}"), f"+verilator+coverage+file+{data}"],
            cwd=directory,
            log_dir=directory,
            name="coverage_run",
            timeout=120,
        )
        evidence["simulation"] = execution_evidence(sim)
        for name, digest in runtime_data.items():
            if sha256_file(directory / name) != digest:
                raise ValueError("Coverage run modified original runtime-data copy")
        output = log_output(sim.log_file)
        if (
            sim.status != "PASS"
            or experiment.success_marker not in output
            or any(marker in output for marker in (*FAILURE_MARKERS, *native["failure_markers"]))
            or not native_case_count_ok(output, native.get("expected_native_case_count"))
            or not data.is_file()
        ):
            return task(
                "NOT_MEASURED",
                "Original oracle did not pass in coverage simulator",
                evidence=evidence,
            )
        info = directory / "coverage.info"
        exported = run_tool(
            ["verilator_coverage", "--annotate-min", "1", "--write-info", str(info), str(data)],
            cwd=directory,
            log_dir=directory,
            name="coverage_export",
            timeout=120,
        )
        evidence["export"] = execution_evidence(exported)
        for name in ("verilator", "verilator_coverage"):
            self.check_tool(name, directory)
        if exported.status != "PASS" or not info.is_file():
            return task("NOT_MEASURED", "Coverage export unavailable", evidence=evidence)
        counts = line_coverage(info.read_text(), cfg.rtl_files, directory)
        if counts is None:
            return task("NOT_MEASURED", "No DUT line coverage points", evidence=evidence)
        return task(
            "PARTIAL",
            "Original stimulus, instrumented DUT line coverage; no assertion proof",
            **counts,
            assertions_enabled=True,
            assertion_coverage="NOT_MEASURED",
            evidence={**evidence, "coverage_data": artifact(data), "coverage_info": artifact(info)},
        )

    def mapped(self, reference, candidate, directory, pins):
        from rtlbaseline.runner import synthesize_mapped

        lib = self.policy["liberty"]
        if lib is None or not self.check_tool("yosys", directory):
            return task("NOT_MEASURED", "Pinned Liberty mapping inputs unavailable")
        if lib["sha256"] != pins["technology"]["liberty_sha256"]:
            return task("NOT_MEASURED", "Mapping library differs from frozen physical scenario")
        path = Path(lib["path"])
        if sha256_file(path) != lib["sha256"]:
            raise ValueError("Frozen measurement Liberty changed")
        pair = {}
        for label, cfg in (("baseline", reference), ("candidate", candidate)):
            output = directory / label
            output.mkdir()
            pair[label] = synthesize_mapped(
                cfg, liberty=path, log_dir=output, working_dir=output, timeout=300
            )
        self.check_tool("yosys", directory)
        if sha256_file(path) != lib["sha256"]:
            raise ValueError("Frozen measurement Liberty changed during mapping")
        if any(row["status"] != "PASS" for row in pair.values()):
            return task("NOT_MEASURED", "Paired Liberty mapping did not pass", mapping=pair)
        base, cand = (
            pair[label]["statistics"]["standard_cell_area_um2"]
            for label in ("baseline", "candidate")
        )
        if not all(type(x) in (int, float) and math.isfinite(x) and x > 0 for x in (base, cand)):
            raise ValueError("Invalid paired mapped area")
        return task(
            "MEASURED",
            "Paired pre-layout Liberty mapped area; not routed area",
            metric={
                "status": "COMPARABLE",
                "unit": "um2",
                "endpoint": "pre_layout_mapped",
                "baseline": base,
                "candidate": cand,
                "absolute_change": cand - base,
                "relative_change_pct": 100 * (cand - base) / base,
                "liberty_sha256": lib["sha256"],
                "measurement_policy_sha256": self.policy_sha,
            },
            mapping=pair,
        )

    def __call__(self, request, experiment, path, contract, native, grades):
        from agents.candidate_validation import validate_candidate
        from rtlbaseline.native_pilot import validate_pilot

        candidate_root = path.parent / request.candidate.candidate_id
        valid = validate_candidate(request, candidate_root=candidate_root)
        if valid.reference_config.bundle is not None:
            return {
                k: task("NOT_MEASURED", "Supplemental bundle measurement not supported")
                for k in ("T03", "T05", "T08")
                if grades[k]["status"] == "NOT_MEASURED"
            }
        identity = f"{experiment.campaign_id}/{request.candidate.candidate_id}"
        if not re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_-]+", identity):
            raise ValueError("Unsafe measurement identity")
        out = self.root / identity
        out.mkdir(parents=True, exist_ok=False)
        results = {}
        plans = []
        if grades["T03"]["status"] == "NOT_MEASURED":

            def compare_lint(directory):
                pair = {}
                for name, cfg in (
                    ("baseline", valid.reference_config),
                    ("candidate", valid.candidate_config),
                ):
                    dest = directory / name
                    dest.mkdir()
                    pair[name] = self.lint(cfg, dest)
                status = (
                    "MEASURED"
                    if all(x["status"] == "MEASURED" for x in pair.values())
                    else "PARTIAL"
                    if any(x["status"] == "MEASURED" for x in pair.values())
                    else "NOT_MEASURED"
                )
                return task(status, "Paired Verilator lint diagnostics", paired=pair)

            plans.append(("T03", compare_lint))
        if grades["T04"]["status"] == "PASS" and grades["T05"]["status"] == "NOT_MEASURED":
            plans.append(
                (
                    "T05",
                    lambda dest: self.coverage(valid.candidate_config, dest, experiment, native),
                )
            )
        if (
            grades["T06"]["status"] == "PROVED"
            and grades["T04"]["status"] == "PASS"
            and grades["T07"]["status"] == "PASS"
            and grades["T08"]["status"] == "NOT_MEASURED"
        ):
            pins = tomllib.loads((self.repo / contract["pins"]).read_text())
            plans.append(
                (
                    "T08",
                    lambda dest: self.mapped(
                        valid.reference_config, valid.candidate_config, dest, pins
                    ),
                )
            )
        for tid, fn in plans:
            directory = out / tid
            directory.mkdir()
            try:
                row = fn(directory)
            except (OSError, RuntimeError, ValueError, KeyError) as exc:
                row = task("ERROR", str(exc))
            # Any mutation of original inputs invalidates the overall audit.
            validate_candidate(request, candidate_root=candidate_root)
            validate_pilot(
                valid.reference_config.manifest_path,
                root=self.repo,
                testbench_top=experiment.testbench_top,
                success_marker=experiment.success_marker,
                pins=self.repo / contract["pins"],
            )
            row["measurement_policy_sha256"] = self.policy_sha
            row["evidence_scope"] = METHOD
            results[tid] = row
        (out / "supplement.json").write_text(
            json.dumps(
                {
                    "schema_version": "rtlrecipe.benchmark.supplement.v1",
                    "campaign_id": request.campaign_id,
                    "candidate_id": request.candidate.candidate_id,
                    "candidate_rtl": [ref.model_dump() for ref in request.candidate.rtl_files],
                    "original_manifest_sha256": request.design_context.manifest.sha256,
                    "original_pins_sha256": contract["pins_sha256"],
                    "policy_sha256": self.policy_sha,
                    "tasks": results,
                },
                indent=2,
                allow_nan=False,
            )
            + "\n",
            encoding="utf-8",
        )
        return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["freeze"])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--liberty", type=Path)
    parser.add_argument("--cxx", type=Path, help="Explicit compatible C++ compiler for Verilator")
    parser.add_argument(
        "--make", type=Path, help="Explicit GNU make (defaults to PATH make when --cxx is set)"
    )
    args = parser.parse_args()
    print(json.dumps(freeze(args.output, args.liberty, cxx=args.cxx, make=args.make), indent=2))


if __name__ == "__main__":
    main()

