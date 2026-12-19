"""Assemble auditable baseline results without inventing unmeasured metrics."""

import json
import os
import platform
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from rtlbaseline.backends.base import sha256_file
from rtlbaseline.config import DesignConfig


def _evidence(path: Path | None) -> dict[str, str] | None:
    if path is None:
        return None
    return {"path": str(path), "sha256": sha256_file(path)}


def build_baseline_report(
    config: DesignConfig,
    *,
    compilation: dict[str, Any],
    simulation: dict[str, Any],
    synthesis: dict[str, Any],
    technology_mapping: dict[str, Any] | None = None,
    physical_evaluation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a report from executed stages and their recorded tool outputs."""
    core = {
        "compilation": compilation,
        "simulation": simulation,
        "generic_synthesis": synthesis,
    }
    for name, evidence in core.items():
        if not isinstance(evidence, dict) or not isinstance(evidence.get("status"), str):
            raise ValueError(f"Missing stage status: {name}")

    mapped = technology_mapping or {
        "status": "NOT_RUN",
        "reason": "Technology-mapped synthesis was not requested.",
    }
    if not isinstance(mapped.get("status"), str):
        raise ValueError("Missing technology-mapping status")

    core_passed = all(item["status"] == "PASS" for item in core.values())
    mapping_status = mapped["status"]
    if physical_evaluation is not None:
        if (
            not isinstance(physical_evaluation, dict)
            or not isinstance(physical_evaluation.get("physical_ppa"), dict)
            or not isinstance(physical_evaluation.get("power"), dict)
            or not isinstance(physical_evaluation.get("reproducibility"), dict)
        ):
            raise ValueError("Invalid physical evaluation structure")
        physical_status = physical_evaluation["physical_ppa"].get("status")
        if physical_status not in {"PASS", "FAIL"}:
            raise ValueError("Missing or invalid physical evaluation status")

    if not core_passed:
        overall_status = "BASELINE_EVALUATION_FAILED"
    elif mapping_status not in {"PASS", "NOT_RUN", "NOT_MEASURED"}:
        overall_status = "GENERIC_BASELINE_VALIDATED_MAPPING_FAILED"
    elif physical_evaluation is not None:
        prefix = "MAPPED" if mapping_status == "PASS" else "GENERIC"
        completion = (
            "COMPLETE" if physical_evaluation["physical_ppa"]["status"] == "PASS" else "FAILED"
        )
        overall_status = f"{prefix}_BASELINE_VALIDATED_PHYSICAL_PPA_{completion}"
    elif mapping_status == "PASS":
        overall_status = "MAPPED_BASELINE_VALIDATED_PHYSICAL_PPA_PENDING"
    else:
        overall_status = "GENERIC_BASELINE_VALIDATED_PHYSICAL_PPA_PENDING"

    return {
        "schema_version": "1.0",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "overall_status": overall_status,
        "design": {
            "id": config.design_id,
            "source": config.source,
            "source_kind": config.source_kind,
            "revision": config.source_revision,
            "top_module": config.top_module,
            "manifest": _evidence(config.manifest_path),
            "rtl_files": [_evidence(p) for p in config.rtl_files],
            "specification": _evidence(config.specification),
            "testbenches": [_evidence(p) for p in config.testbenches],
            "constraints": _evidence(config.constraints),
            "workload": _evidence(config.workload),
            **(
                {
                    "bundle": {
                        "editable_rtl": config.bundle.editable,
                        "input_sha256": dict(config.bundle.pins),
                        "include_dirs": list(config.bundle.includes),
                        "sim_parameters": dict(config.bundle.sim_parameters),
                    }
                }
                if config.bundle
                else {}
            ),
        },
        "compilation": compilation,
        "functional_validation": {
            "status": simulation["status"],
            "method": "finite self-checking benchmark testbench",
            "functional_correctness_formally_proven": False,
            "testbench_result": simulation,
        },
        "generic_synthesis": synthesis,
        "technology_mapping": mapped,
        "formal_equivalence": {
            "status": "NOT_APPLICABLE",
            "reason": "No separate optimized RTL candidate was supplied.",
        },
        "physical_ppa": (
            physical_evaluation["physical_ppa"]
            if physical_evaluation is not None
            else {
                "status": "NOT_MEASURED",
                "placed_cell_area_um2": None,
                "routed_core_area_um2": None,
                "critical_path_delay_ns": None,
                "setup_wns_ns": None,
                "reason": "Physical implementation and static timing analysis have not run.",
            }
        ),
        "power": (
            physical_evaluation["power"]
            if physical_evaluation is not None
            else {
                "status": "NOT_MEASURED",
                "power_mw": None,
                "reason": "No mapped activity-aware power analysis has been run.",
            }
        ),
        "energy": {
            "status": "NOT_MEASURED",
            "energy_pj_per_operation": None,
            "reason": "Requires power, operation definition, and workload activity.",
        },
        "reproducibility": {
            "python_version": platform.python_version(),
            "host_platform": platform.platform(),
            "tool_versions": {
                "iverilog": compilation.get("tool_version"),
                "yosys_generic": synthesis.get("tool_version"),
                "yosys_mapped": mapped.get("tool_version"),
            },
            "input_hashes": "See design and technology_mapping sections.",
            "execution_logs": "See individual stage execution records.",
            "physical_ppa": (
                physical_evaluation["reproducibility"] if physical_evaluation is not None else None
            ),
        },
    }


def write_baseline_report(report: dict[str, Any], path: str | Path) -> Path:
    """Write JSON atomically, so a partial run cannot truncate a good report."""
    destination = Path(path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix=".tmp",
            prefix="baseline_",
            dir=destination.parent,
            delete=False,
        ) as handle:
            temp_path = Path(handle.name)
            json.dump(report, handle, indent=2, allow_nan=False)
            handle.write("\n")
        os.replace(temp_path, destination)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    return destination
