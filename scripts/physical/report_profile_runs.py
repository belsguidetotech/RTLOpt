"""Read two or more already verified physical comparison artifacts; never promote.

The trusted Evaluator/Coordinator owns the promotion decision. This CLI is
an explanatory summary that preserves exact source and settings identities.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from rtlbaseline.backends.physical_profiles import COMBINATIONAL_IO, metrics_for


def summarize(artifact_root: Path, run_ids: list[int]) -> list[dict]:
    results = []
    for run_id in run_ids:
        path = artifact_root / str(run_id) / "physical-evidence" / "comparison.json"
        if (
            path.is_symlink()
            or not path.is_file()
            or not path.resolve().is_relative_to(artifact_root.resolve())
        ):
            raise ValueError(f"Missing trusted comparison for run {run_id}: {path}")
        report = json.loads(path.read_text(encoding="utf-8"))
        if report.get("status") != "PASS" or report.get("run_id") != str(run_id):
            raise ValueError(f"Run {run_id} is not a passing, matching paired evaluation")
        if report.get("physical_profile") != COMBINATIONAL_IO:
            raise ValueError(f"Run {run_id} does not use combinational_io")
        metrics = report.get("metrics", {})
        if set(metrics) != set(metrics_for(COMBINATIONAL_IO)):
            raise ValueError(f"Run {run_id} has incomplete physical metrics")
        values = {}
        for key, item in metrics.items():
            if item.get("status") != "COMPARABLE":
                raise ValueError(f"Run {run_id} metric {key} is not comparable")
            before, after = item["baseline"], item["candidate"]
            if not all(isinstance(x, (float, int)) and math.isfinite(x) for x in (before, after)):
                raise ValueError(f"Run {run_id} metric {key} is invalid")
            values[key] = {"baseline": before, "candidate": after, "change": after - before}
        results.append(
            {
                "run_id": run_id,
                "candidate_rtl_sha256": report["candidate_rtl_sha256"],
                "golden_rtl_sha256": report["golden_rtl_sha256"],
                "settings_sha256": report["settings_sha256"],
                "metrics": values,
                "comparison_path": str(path),
            }
        )
    if len({r["settings_sha256"] for r in results}) != 1:
        raise ValueError("Cannot compare different physical settings")
    if len({r["golden_rtl_sha256"] for r in results}) != 1:
        raise ValueError("Cannot compare results with different golden RTL")
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact-dir", type=Path, default=Path("reports/physical_runs"))
    parser.add_argument("--run-ids", type=int, nargs="+", required=True)
    args = parser.parse_args()
    results = summarize(args.artifact_dir, args.run_ids)
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
