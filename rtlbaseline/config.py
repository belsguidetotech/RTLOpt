"""Load and validate RTL design configurations."""

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from rtlbaseline.oracle_dependencies import read_pinned_dependencies
from rtlbaseline.sv_bundle import SVBundle, load_bundle


@dataclass(frozen=True)
class DesignConfig:
    """Immutable input configuration for one RTL design."""

    design_id: str
    source: str
    source_kind: str
    top_module: str
    manifest_path: Path
    rtl_files: tuple[Path, ...]
    testbenches: tuple[Path, ...]
    specification: Path | None = None
    constraints: Path | None = None
    workload: Path | None = None
    source_revision: str | None = None
    testbench_dependencies: tuple[tuple[Path, str], ...] = ()
    bundle: SVBundle | None = None


def _resolve_file(base: Path, relative_path: str) -> Path:
    """Resolve and validate a manifest-relative file path."""
    if not isinstance(relative_path, str) or not relative_path:
        raise ValueError("Expected a nonempty file path")
    if Path(relative_path).is_absolute():
        raise ValueError(f"Absolute paths are not allowed: {relative_path}")
    path = (base / relative_path).resolve()
    if not path.is_relative_to(base):
        raise ValueError(f"Path escapes design directory: {relative_path}")
    if not path.is_file():
        raise FileNotFoundError(f"Design file not found: {path}")
    return path


def _optional_file(base: Path, value: str | None) -> Path | None:
    if value is None:
        return None
    return _resolve_file(base, value)


def _file_list(base: Path, values: list[str], *, required: bool = False) -> tuple[Path, ...]:
    if not isinstance(values, list):
        raise ValueError("File lists must be TOML arrays")
    if required and not values:
        raise ValueError("At least one RTL source file is required")
    return tuple(_resolve_file(base, value) for value in values)


def load_design(manifest: str | Path) -> DesignConfig:
    """Load one public or proprietary RTL design manifest."""

    manifest_path = Path(manifest).resolve()

    with manifest_path.open("rb") as file:
        data = tomllib.load(file)

    design = data["design"]
    files = data["files"]
    base = manifest_path.parent

    design_id = design["id"]
    source = design["source"]
    source_kind = design["source_kind"]
    top_module = design["top_module"]

    for key, value in {
        "id": design_id,
        "source": source,
        "source_kind": source_kind,
        "top_module": top_module,
    }.items():
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Invalid design.{key}")

    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", top_module):
        raise ValueError(f"Invalid top module: {top_module}")

    if not re.fullmatch(r"[A-Za-z0-9_-]+", design_id):
        raise ValueError(f"Invalid design ID: {design_id}")

    if source_kind not in {"open_source", "proprietary"}:
        raise ValueError(f"Unsupported source kind: {source_kind}")

    revision = design.get("revision")
    if revision is not None and not isinstance(revision, str):
        raise ValueError("design.revision must be a string")

    return DesignConfig(
        design_id=design_id,
        source=source,
        source_kind=source_kind,
        top_module=top_module,
        manifest_path=manifest_path,
        rtl_files=_file_list(base, files["rtl"], required=True),
        testbenches=_file_list(base, files.get("testbenches", [])),
        specification=_optional_file(base, files.get("specification")),
        constraints=_optional_file(base, files.get("constraints")),
        workload=_optional_file(base, files.get("workload")),
        source_revision=revision,
        bundle=load_bundle(base, files, data["bundle"]) if "bundle" in data else None,
        testbench_dependencies=read_pinned_dependencies(
            base, files.get("testbench_dependencies", {})
        ),
    )
