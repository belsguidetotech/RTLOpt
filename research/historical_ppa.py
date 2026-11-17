"""Audit three historical GitHub paired-ORFS runs; never convert them to trial n.

Inputs are downloaded GitHub Actions artifacts, with exact SHA-bound
comparison and verification JSON. The resulting case-study table and SVG
are distinct from prospective three-arm and generalization evidence.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
from xml.sax.saxutils import escape

CASES = {
    "mac": {
        "run_id": 43984573596,
        "design_id": "rtlopt_mac",
        "candidate": "2c6c5b06ade8",
        "comparison_sha256": "afabb26fddd416aa537b11cce82f91398b6a0f7318dadf84e96e89b6f0c0169f",
        "verification_sha256": "17cd3e7cdd804afce0cd3f866d15b2c46f36cebb31c1a21f5dbb80d469812963",
    },
    "alu_first": {
        "run_id": 43993092399,
        "design_id": "rtlopt_alu64",
        "candidate": "efaa30878809",
        "comparison_sha256": "bc7cf0cbba42acd8b62b1b92b9040cf11a79936f7a460727f3375d0e65cd4be7",
        "verification_sha256": "f1dc31bd4efe8047d2fe7b543016787699a6a15760a62cb7959cefe1a713f801",
    },
    "alu_second": {
        "run_id": 43994784913,
        "design_id": "rtlopt_alu64",
        "candidate": "f530cb87c22f",
        "comparison_sha256": "0fef4850d37e618f7de3095f720a6ba53f18f73f6bc70823a80584fd3c4a2db4",
        "verification_sha256": "3482b87695eb2a92d5863a2a6287713be67e75b5004e808d07a5539126b134f6",
    },
}
FIELDS = (
    "run_id",
    "design_id",
    "candidate_id",
    "formal_and_local_status",
    "physical_status",
    "area_baseline_um2",
    "area_candidate_um2",
    "area_delta_pct",
    "power_baseline_mw",
    "power_candidate_mw",
    "power_delta_pct",
    "setup_wns_baseline_ns",
    "setup_wns_candidate_ns",
    "setup_wns_delta_ns",
    "estimated_fmax_delta_pct",
    "result_category",
    "energy_status",
    "evidence_url",
    "comparison_sha256",
)


def _digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def audit_case(root: Path, spec: dict) -> dict:
    base = root / "physical-evidence"
    comparison_path = base / "comparison.json"
    verification_path = base / "verification" / "verification.json"
    cbytes, vbytes = comparison_path.read_bytes(), verification_path.read_bytes()
    if (
        _digest(cbytes) != spec["comparison_sha256"]
        or _digest(vbytes) != spec["verification_sha256"]
    ):
        raise ValueError("Original GitHub artifact SHA-256 changed")
    c, v = json.loads(cbytes), json.loads(vbytes)
    if (
        str(c.get("run_id")) != str(spec["run_id"])
        or c.get("design_id") != spec["design_id"]
        or spec["candidate"] not in c.get("candidate_path", "")
        or c.get("verification_sha256") != _digest(vbytes)
        or c.get("status") != "PASS"
        or v.get("status") != "PASS"
        or c.get("candidate_rtl_sha256") != v.get("candidate_sha256")
        or c.get("golden_rtl_sha256") != v.get("golden_sha256")
    ):
        raise ValueError("Historical paired PPA identity or verification mismatch")
    m = c["metrics"]
    for key in ("final_stdcell_area_um2", "estimated_power_mw", "setup_wns_ns"):
        if m[key].get("status") != "COMPARABLE" or m[key].get("endpoint") != "post_route":
            raise ValueError("Missing comparable post-route physical metric: " + key)
        if m[key].get("settings_sha256") != c["settings_sha256"]:
            raise ValueError("Physical setting identity mismatch")
    area, power, timing = (m["final_stdcell_area_um2"], m["estimated_power_mw"], m["setup_wns_ns"])
    fmax = m.get("estimated_fmax_mhz")
    category = (
        "PARETO_IMPROVEMENT"
        if area["absolute_change"] <= 0
        and power["absolute_change"] <= 0
        and timing["absolute_change"] >= 0
        and (area["absolute_change"] < 0 or power["absolute_change"] < 0)
        else "AREA_POWER_TIMING_TRADEOFF"
    )
    return {
        "run_id": spec["run_id"],
        "design_id": spec["design_id"],
        "candidate_id": spec["candidate"],
        "formal_and_local_status": v["status"],
        "physical_status": c["status"],
        "area_baseline_um2": area["baseline"],
        "area_candidate_um2": area["candidate"],
        "area_delta_pct": area["relative_change_pct"],
        "power_baseline_mw": power["baseline"],
        "power_candidate_mw": power["candidate"],
        "power_delta_pct": power["relative_change_pct"],
        "setup_wns_baseline_ns": timing["baseline"],
        "setup_wns_candidate_ns": timing["candidate"],
        "setup_wns_delta_ns": timing["absolute_change"],
        "estimated_fmax_delta_pct": fmax["relative_change_pct"] if fmax else None,
        "result_category": category,
        "energy_status": c["energy"]["status"],
        "evidence_url": f"https://github.com/belsguidetotech/RTLOpt/actions/runs/{spec['run_id']}",
        "comparison_sha256": spec["comparison_sha256"],
    }


def figure_svg(rows: list[dict]) -> str:
    """Measured percent area and estimated-power changes; separate timed WNS labels."""
    chunks = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="980" height="360" viewBox="0 0 980 360">',
        '<rect x="0" y="0" width="980" height="360" fill="white"/>',
        '<text x="24" y="34" font-size="21" font-family="Arial" fill="#14273c">Historical verified paired PPA case studies</text>',
        '<text x="24" y="56" font-size="12" font-family="Arial" fill="#48556b">Real OpenROAD results · not independent agent-ablation trials · power is estimated, not energy</text>',
    ]
    for i, row in enumerate(rows):
        y = 100 + i * 82
        label = f"{row['design_id']} / {row['candidate_id']}"
        chunks.append(
            f'<text x="24" y="{y}" font-size="14" font-family="Arial" fill="#172a42">{escape(label)}</text>'
        )
        for j, (name, value) in enumerate(
            (("Area", row["area_delta_pct"]), ("Est. power", row["power_delta_pct"]))
        ):
            by = y + 13 + j * 18
            width = min(400, abs(value) * 17)
            chunks.extend(
                (
                    f'<rect x="365" y="{by - 12}" width="{width:.2f}" height="13" rx="2" fill="{["#2c5b89", "#32948f"][j]}"/>',
                    f'<text x="780" y="{by}" font-size="12" font-family="Arial" fill="#334155">{name} {value:+.2f}%</text>',
                )
            )
        chunks.append(
            f'<text x="24" y="{y + 47}" font-size="11" font-family="Arial" fill="#48556b">'
            + f"Δ setup WNS {row['setup_wns_delta_ns']:+.4f} ns · {row['result_category']}</text>"
        )
    chunks.append("</svg>")
    return "\n".join(chunks)


def export(cases: dict[str, Path], output: Path) -> list[dict]:
    if set(cases) != set(CASES):
        raise ValueError("All three source artifacts are required")
    rows = [audit_case(cases[key], spec) for key, spec in CASES.items()]
    output.mkdir(parents=True, exist_ok=False)
    with (output / "historical_paired_ppa.csv").open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    with (output / "historical_paired_ppa.json").open("x", encoding="utf-8") as f:
        json.dump(
            {
                "kind": "HISTORICAL_VERIFIED_PHYSICAL_CASE_STUDIES_NOT_INDEPENDENT_TRIALS",
                "rows": rows,
                "independent_agent_optimization_trials": 0,
                "activity_based_energy_observations": 0,
            },
            f,
            indent=2,
        )
    (output / "figure_historical_paired_ppa.svg").write_text(figure_svg(rows), encoding="utf-8")
    return rows


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    for key in CASES:
        p.add_argument("--" + key.replace("_", "-"), type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    dirs = {k: getattr(args, k) for k in CASES}
    print(json.dumps({"verified_historical_cases": len(export(dirs, args.output))}))


if __name__ == "__main__":
    main()
