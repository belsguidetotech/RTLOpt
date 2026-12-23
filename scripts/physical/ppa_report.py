"""Results-only GitHub PPA transport. Never an independent evidence replay."""

import argparse
import csv
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time
import tomllib
from pathlib import Path

MARKER = "RTLRECIPE_PPA_RESULT_V1="
WORKFLOW = "rtlrecipe-candidate-ppa.yml"
GATES = ("compilation", "functional_simulation", "formal_equivalence", "generic_synthesis")
COMMON = {"final_stdcell_area_um2", "setup_wns_ns", "estimated_power_mw"}
PROFILES = {
    "single_clock": COMMON | {"hold_wns_ns", "estimated_fmax_mhz"},
    "combinational_io": COMMON,
    "multi_clock": {
        "final_stdcell_area_um2",
        "estimated_power_mw",
        "src_setup_wns_ns",
        "src_hold_wns_ns",
        "dst_setup_wns_ns",
        "dst_hold_wns_ns",
        "async_req_max_delay_slack_ns",
        "async_ack_max_delay_slack_ns",
        "async_data_max_delay_slack_ns",
        "src_to_dst_max_delay_slack_ns",
        "dst_to_src_max_delay_slack_ns",
    },
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def cmd(*args):
    return subprocess.check_output(args, text=True, timeout=180).strip()


def api(path):
    return json.loads(cmd("gh", "api", path))


# A dispatch receipt can become visible before the Actions read APIs agree.
# Retry only status reads of the same known run, never dispatch or validation.
RUN_STATUS_RETRY_DELAYS = (1, 2, 4, 8, 16, 30)
HTTP_404 = re.compile(r"\bHTTP\s+404\b")


def retry_run_status(lookup, run_id, error_type, *, sleep):
    for delay in (*RUN_STATUS_RETRY_DELAYS, None):
        try:
            return lookup()
        except error_type as exc:
            message = str(exc)
            if isinstance(exc, subprocess.CalledProcessError):
                message = exc.stderr or ""
            if not HTTP_404.search(message):
                raise
            if delay is None:
                print(
                    f"Run {run_id}: HTTP 404 retry window exhausted; inspect this run before resuming",
                    file=sys.stderr,
                    flush=True,
                )
                raise
            print(
                f"Run {run_id}: status HTTP 404; retrying same run in {delay}s",
                file=sys.stderr,
                flush=True,
            )
            sleep(delay)


def read_run_status(repo, run_id):
    def lookup():
        return json.loads(
            subprocess.check_output(
                ("gh", "api", f"repos/{repo}/actions/runs/{run_id}"),
                text=True,
                timeout=180,
                stderr=subprocess.PIPE,
            )
        )

    try:
        return retry_run_status(lookup, run_id, subprocess.CalledProcessError, sleep=time.sleep)
    except subprocess.CalledProcessError as exc:
        # Preserve the terminal gh diagnostic that was formerly inherited by the CLI.
        if exc.stderr:
            print(exc.stderr.rstrip(), file=sys.stderr, flush=True)
        raise


PHYSICAL_CHECK_COUNTS = (
    "setup_violations",
    "hold_violations",
    "detailed_route_drc_violations",
    "antenna_net_violations",
    "antenna_pin_violations",
)


def compact_physical_checks(report):
    """Retain numeric worker measurements, never raw layout or netlist artifacts."""
    return {
        label: {
            **{key: row["physical_ppa"][key] for key in PHYSICAL_CHECK_COUNTS},
            "implementation_equivalence": row["physical_ppa"]["implementation_equivalence"][
                "status"
            ],
            "synthesis_cell_area_um2": row["physical_ppa"]["synthesis_cell_area_um2"],
            "synthesis_cell_count": row["physical_ppa"]["synthesis_cell_count"],
            "synthesis_sha256": row["physical_ppa"]["evidence"]["synthesis"]["sha256"],
            "routing_metrics_sha256": row["physical_ppa"]["evidence"]["routing_metrics"]["sha256"],
            "final_metrics_sha256": row["physical_ppa"]["evidence"]["final_metrics"]["sha256"],
        }
        for label, row in report["physical_evidence"].items()
    }


def validate_physical_checks(checks):
    if not isinstance(checks, dict) or set(checks) != {"baseline", "candidate"}:
        raise ValueError("Missing paired physical checks")
    for row in checks.values():
        if any(type(row.get(k)) is not int or row[k] != 0 for k in PHYSICAL_CHECK_COUNTS):
            raise ValueError("Physical check did not pass or lacks an explicit count")
        if row.get("implementation_equivalence") != "PASS":
            raise ValueError("Missing final implementation equivalence")
        area = row.get("synthesis_cell_area_um2")
        count = row.get("synthesis_cell_count")
        if (
            type(area) not in (int, float)
            or not math.isfinite(area)
            or area <= 0
            or type(count) is not int
            or count < 0
        ):
            raise ValueError("Invalid synthesis area/count")
        for key in ("synthesis_sha256", "routing_metrics_sha256", "final_metrics_sha256"):
            if not re.fullmatch(r"[0-9a-f]{64}", str(row.get(key))):
                raise ValueError("Missing physical evidence digest")


def validate(result, expected):
    for key, value in expected.items():
        if result.get(key) != value:
            raise ValueError(f"Result identity mismatch: {key}")
    if result.get("schema_version") != "rtlrecipe.ppa_result.v1":
        raise ValueError("Unsupported result schema")
    if result.get("status") != "PASS":
        raise ValueError("Physical comparison did not pass")
    if result.get("verification_status") != "PASS" or result.get("gates") != dict.fromkeys(
        GATES, "PASS"
    ):
        raise ValueError("Verification gates did not pass")
    if result.get("evidence_level") != "worker_validated_results_only":
        raise ValueError("Unexpected evidence level")
    if result.get("energy", {}).get("status") != "NOT_MEASURED":
        raise ValueError("Unexpected energy claim")
    for key in ("settings_sha256", "verification_sha256", "manifest_sha256"):
        if not re.fullmatch(r"[0-9a-f]{64}", str(result.get(key))):
            raise ValueError(f"Invalid {key}")
    if "physical_checks" in result:
        validate_physical_checks(result["physical_checks"])
    metrics = result.get("metrics", {})
    required = PROFILES.get(result.get("physical_profile"))
    if required is None or set(metrics) != required:
        raise ValueError("Unexpected physical metric set")
    if result.get("physical_profile") == "multi_clock":
        if (
            result.get("qualification_only") is not True
            or result.get("candidate_rtl_sha256") != result.get("golden_rtl_sha256")
            or result.get("design_id") != "cdc_2phase_32"
            or result.get("clock_period_ns_by_port") != {"src_clk_i": 30.0, "dst_clk_i": 70.0}
        ):
            raise ValueError("Invalid F09 qualification identity")
        qualification = result.get("cdc_qualification", {})
        if set(qualification) != {"baseline", "candidate"}:
            raise ValueError("Missing paired CDC qualification")
        for item in qualification.values():
            if (
                item.get("status") != "PASS"
                or item.get("register_bits_by_clock") != {"src_clk_i": 35, "dst_clk_i": 36}
                or item.get("crossing_bit_counts")
                != {"async_req": 1, "async_ack": 1, "async_data": 32}
                or not all(
                    re.fullmatch(r"[0-9a-f]{64}", str(item.get(k)))
                    for k in ("sta_sha256", "spef_sha256")
                )
            ):
                raise ValueError("Missing or invalid CDC timing coverage")
        for key, metric in metrics.items():
            if key.endswith("_ns") and any(
                type(metric.get(k)) not in (float, int) or metric[k] < 0
                for k in ("baseline", "candidate")
            ):
                raise ValueError("CDC timing qualification violation")
    for key, metric in metrics.items():
        if metric.get("status") != "COMPARABLE" or metric.get("endpoint") != "post_route":
            raise ValueError(f"Invalid metric status or endpoint: {key}")
        if metric.get("settings_sha256") != result["settings_sha256"]:
            raise ValueError(f"Metric settings mismatch: {key}")
        base, cand, delta = (metric[name] for name in ("baseline", "candidate", "absolute_change"))
        if not all(type(v) in (int, float) and math.isfinite(v) for v in (base, cand, delta)):
            raise ValueError(f"Non-finite metric: {key}")
        if not math.isclose(delta, cand - base, rel_tol=1e-9, abs_tol=1e-9):
            raise ValueError(f"Invalid delta: {key}")
        pct = metric.get("relative_change_pct")
        if base == 0:
            if pct is not None:
                raise ValueError(f"Undefined percentage: {key}")
        elif type(pct) not in (int, float) or not math.isclose(
            pct, 100 * (cand - base) / base, rel_tol=1e-9, abs_tol=1e-9
        ):
            raise ValueError(f"Invalid percentage: {key}")
    return result


def markdown(result):
    lines = [
        "# RTLRecipe PPA report",
        "",
        f"Design: {result.get('design_id', 'unavailable')}",
        f"Status: {result['status']}",
        f"Run: {result.get('run_id')} / attempt {result.get('run_attempt')}",
        (
            "Evidence: worker-validated results only; no independent raw-evidence replay."
            if result.get("status") == "PASS"
            else "No successful PPA measurement is available."
        ),
        result.get("reason", ""),
        "",
        "| Metric | Unit | Baseline | Candidate | Change | Change (%) |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for key, metric in result.get("metrics", {}).items():
        if metric.get("status") == "COMPARABLE":
            vals = [
                metric.get(k)
                for k in ("baseline", "candidate", "absolute_change", "relative_change_pct")
            ]
            cells = ["N/A" if v is None else f"{v:.8g}" for v in vals]
            lines.append(f"| {key} | {metric['unit']} | " + " | ".join(cells) + " |")
    if result.get("qualification_only"):
        lines.extend(
            [
                "",
                "F09 identity-control qualification only; not an optimized candidate, CDC safety proof or global Fmax measurement.",
            ]
        )
    lines.extend(["", "Power uses default activity estimates. Energy/op is not measured.", ""])
    return "\n".join(lines)


def emit(comparison, verification):
    if not comparison.is_file():
        result = {
            "status": "UNAVAILABLE",
            "run_id": os.environ["GITHUB_RUN_ID"],
            "run_attempt": int(os.environ["GITHUB_RUN_ATTEMPT"]),
        }
    else:
        report = json.loads(comparison.read_text())
        proof = json.loads(verification.read_text())
        if sha(verification.read_bytes()) != report["verification_sha256"]:
            raise ValueError("Verification file hash mismatch")
        result = {key: value for key, value in report.items() if key != "physical_evidence"}
        if report["status"] == "PASS" and "physical_evidence" in report:
            result["physical_checks"] = compact_physical_checks(report)
        result.update(
            schema_version="rtlrecipe.ppa_result.v1",
            evidence_level="worker_validated_results_only",
            run_attempt=int(os.environ["GITHUB_RUN_ATTEMPT"]),
            verification_status=proof["status"],
            gates={gate: proof["stages"][gate]["status"] for gate in GATES},
            design_manifest_sha256=proof["manifest_sha256"],
            pins_sha256=proof["pins_sha256"],
            testbench_top=proof["testbench_top"],
            success_marker=proof["success_marker"],
        )
        if result["status"] == "PASS":
            validate(
                result,
                {"run_id": os.environ["GITHUB_RUN_ID"], "repo_commit": os.environ["GITHUB_SHA"]},
            )
    print(MARKER + json.dumps(result, separators=(",", ":"), allow_nan=False))


def parse_log(log):
    results = []
    for line in log.splitlines():
        match = re.search(r"(?:^|\s)" + MARKER + r"(\{.*\})\s*$", line)
        if match:
            results.append(json.loads(match.group(1)))
    if len(results) != 1:
        raise ValueError(f"Expected exactly one result record, got {len(results)}")
    return results[0]


def write_reports(directory, result):
    directory.mkdir(parents=True, exist_ok=False)
    (directory / "ppa_results.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    (directory / "ppa_report.md").write_text(markdown(result))
    fields = ["metric", "unit", "baseline", "candidate", "absolute_change", "relative_change_pct"]
    with (directory / "ppa_summary.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for name, metric in result.get("metrics", {}).items():
            if metric.get("status") == "COMPARABLE":
                writer.writerow({"metric": name, **{k: metric[k] for k in fields[1:]}})


def remote_run(args):
    # Read only committed inputs; never publish unreviewed RTL automatically.
    commit = cmd("git", "rev-parse", "HEAD")
    inputs = {
        "candidate_rtl": args.candidate,
        "manifest": args.manifest,
        "pins": args.pins,
        "testbench_top": args.testbench_top,
        "success_marker": args.success_marker,
    }
    blobs = {}
    for key in ("candidate_rtl", "manifest", "pins"):
        name = inputs[key]
        path = Path(name)
        if path.is_absolute() or ".." in path.parts or path.is_symlink() or not path.is_file():
            raise ValueError(f"Expected repository-relative file: {name}")
        blob = subprocess.check_output(["git", "show", f"{commit}:{name}"], timeout=30)
        if blob != path.read_bytes():
            raise ValueError(f"Uncommitted changes: {name}")
        blobs[key] = blob
    pins = tomllib.loads(blobs["pins"].decode())
    if args.output_dir.exists():
        raise FileExistsError(f"Report directory already exists: {args.output_dir}")
    if args.run_id is None:
        ref = api(f"repos/{args.repo}/git/ref/heads/{args.branch}")
        if ref["object"]["sha"] != commit:
            raise ValueError("Remote branch must point to the local reviewed commit")
        argv = ["gh", "workflow", "run", WORKFLOW, "--repo", args.repo, "--ref", args.branch]
        for key, value in inputs.items():
            argv.extend(["-f", f"{key}={value}"])
        response = cmd(*argv)
        match = re.search(r"/actions/runs/(\d+)", response)
        if not match:
            raise RuntimeError("Dispatch may have succeeded; inspect Actions and use --run-id")
        run_id = int(match.group(1))
    else:
        run_id = args.run_id
    print(f"Run ID: {run_id}", flush=True)
    deadline = time.monotonic() + args.timeout
    while True:
        run = read_run_status(args.repo, run_id)
        if (
            run["head_sha"] != commit
            or run["head_branch"] != args.branch
            or run["path"] != f".github/workflows/{WORKFLOW}"
            or run["event"] != "workflow_dispatch"
        ):
            raise ValueError("Wrong workflow, commit or branch")
        if run["status"] == "completed":
            break
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Run {run_id} not complete; resume with --run-id {run_id}")
        time.sleep(15)
    if run["conclusion"] != "success":
        failure = {
            "status": "UNAVAILABLE",
            "reason": f"Workflow concluded {run['conclusion']}; no successful PPA result",
            "design_id": pins["design"]["id"],
            "run_id": str(run_id),
            "run_attempt": run["run_attempt"],
            "repo_commit": commit,
            "candidate_rtl_sha256": sha(blobs["candidate_rtl"]),
            "metrics": {},
            "evidence_level": "none",
        }
        write_reports(args.output_dir, failure)
        raise RuntimeError(f"Run {run_id} concluded {run['conclusion']}; see {args.output_dir}")
    attempt = run["run_attempt"]
    log = cmd(
        "gh", "run", "view", str(run_id), "--repo", args.repo, "--attempt", str(attempt), "--log"
    )
    expected = {
        "run_id": str(run_id),
        "run_attempt": attempt,
        "repo_commit": commit,
        "candidate_path": args.candidate,
        "candidate_rtl_sha256": sha(blobs["candidate_rtl"]),
        "design_manifest_sha256": sha(blobs["manifest"]),
        "pins_sha256": sha(blobs["pins"]),
        "design_id": pins["design"]["id"],
        "golden_rtl_sha256": pins["design"]["rtl_sha256"],
        "physical_profile": pins["physical"].get("profile", "single_clock"),
        "orfs_commit": pins["source"]["commit"],
        "container_image": pins["container"]["image"],
        "testbench_top": args.testbench_top,
        "success_marker": args.success_marker,
    }
    result = validate(parse_log(log), expected)
    write_reports(args.output_dir, result)
    print(f"Reports: {args.output_dir}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    worker = sub.add_parser("emit")
    worker.add_argument("--comparison", type=Path, required=True)
    worker.add_argument("--verification", type=Path, required=True)
    run = sub.add_parser("run")
    for name in (
        "repo",
        "branch",
        "candidate",
        "manifest",
        "pins",
        "testbench-top",
        "success-marker",
    ):
        run.add_argument(f"--{name}", required=True)
    run.add_argument("--output-dir", required=True, type=Path)
    run.add_argument("--run-id", type=int)
    run.add_argument("--timeout", type=int, default=7200)
    args = parser.parse_args()
    if args.command == "emit":
        emit(args.comparison, args.verification)
    else:
        remote_run(args)


if __name__ == "__main__":
    main()
