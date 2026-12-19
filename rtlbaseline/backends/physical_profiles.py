"""Immutable physical profile contract, independent of the RTL model generator.

The legacy default is single_clock, preserving existing MAC and Counter12 evidence.
Combinational interfaces use virtual-clock input-to-output STA constraints, not
an inferred sequential Fmax or hold slack. Missing comparable data never becomes zero.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from rtlbaseline.backends.cdc_physical import (
    MULTI_CLOCK,
    TIMING_METRICS,
)
from rtlbaseline.backends.cdc_physical import (
    validate_pins as validate_cdc_pins,
)
from rtlbaseline.backends.cdc_physical import (
    validate_source_sdc as validate_cdc_sdc,
)

SINGLE_CLOCK = "single_clock"
COMBINATIONAL_IO = "combinational_io"

SEQUENTIAL_METRICS = {
    "final_stdcell_area_um2": ("um2", "post_route", "OpenROAD final standard-cell area"),
    "setup_wns_ns": ("ns", "post_route", "OpenROAD final setup WNS"),
    "hold_wns_ns": ("ns", "post_route", "OpenROAD final hold WNS"),
    "estimated_fmax_mhz": ("MHz", "post_route", "OpenROAD final estimated Fmax"),
    "estimated_power_mw": ("mW", "post_route", "OpenROAD default-activity power estimate"),
}

COMBINATIONAL_METRICS = {
    "final_stdcell_area_um2": SEQUENTIAL_METRICS["final_stdcell_area_um2"],
    "setup_wns_ns": ("ns", "post_route", "OpenROAD final setup WNS"),
    "estimated_power_mw": SEQUENTIAL_METRICS["estimated_power_mw"],
}

MULTI_CLOCK_METRICS = {
    "final_stdcell_area_um2": SEQUENTIAL_METRICS["final_stdcell_area_um2"],
    "estimated_power_mw": SEQUENTIAL_METRICS["estimated_power_mw"],
    **TIMING_METRICS,
}

PHYSICAL_DIRECTIONS = {
    **dict.fromkeys(TIMING_METRICS, 1),
    "final_stdcell_area_um2": -1,
    "setup_wns_ns": 1,
    "hold_wns_ns": 1,
    "estimated_fmax_mhz": 1,
    "estimated_power_mw": -1,
}


def get_profile(pins: dict[str, Any]) -> str:
    physical = pins.get("physical")
    if not isinstance(physical, dict):
        raise ValueError("Missing [physical] settings")
    profile = physical.get("profile", SINGLE_CLOCK)
    if profile not in (SINGLE_CLOCK, COMBINATIONAL_IO, MULTI_CLOCK):
        raise ValueError(f"Unsupported physical profile: {profile!r}")
    if profile == MULTI_CLOCK:
        validate_cdc_pins(pins)
    return profile


def metrics_for(profile: str) -> dict[str, tuple[str, str, str]]:
    if profile == SINGLE_CLOCK:
        return SEQUENTIAL_METRICS
    if profile == MULTI_CLOCK:
        return MULTI_CLOCK_METRICS
    if profile == COMBINATIONAL_IO:
        return COMBINATIONAL_METRICS
    raise ValueError(f"Unsupported physical profile: {profile!r}")


def directions_for_keys(keys: set[str]) -> dict[str, int] | None:
    """Only exact, allowlisted routed-metric sets can receive a PPA verdict."""
    for metrics in (SEQUENTIAL_METRICS, COMBINATIONAL_METRICS, MULTI_CLOCK_METRICS):
        if keys == set(metrics):
            return {key: PHYSICAL_DIRECTIONS[key] for key in metrics}
    return None


def validate_sdc(
    profile: str, sdc: str | Path, period_ns: float, *, legacy_untyped: bool = False
) -> None:
    """Fail closed on wrong clock model; do not infer a clock from HDL names."""
    source = Path(sdc)
    if source.is_symlink() or not source.is_file():
        raise ValueError("Physical constraints must be a regular file")
    if profile == MULTI_CLOCK:
        validate_cdc_sdc(source, period_ns)
        return
    # SDC is Tcl: a backslash-newline continues the current command. The
    # immutable Counter12 constraints use this syntax for every command.
    text = re.sub(r"\\\r?\n[ \t]*", " ", source.read_text(encoding="utf-8"))
    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    clocks = [line for line in lines if line.startswith("create_clock ")]
    if len(clocks) != 1 or any(line.startswith("create_generated_clock ") for line in lines):
        raise ValueError("Profile requires exactly one defined timing reference clock")
    match = re.search(r"(?:^|\s)-period\s+([0-9]+(?:\.[0-9]+)?)", clocks[0])
    if match is None or abs(float(match.group(1)) - float(period_ns)) > 1e-9:
        raise ValueError("Pinned clock period and SDC period differ")
    bound_to_port = "get_ports" in clocks[0]
    if profile == COMBINATIONAL_IO:
        if bound_to_port or "get_pins" in clocks[0]:
            raise ValueError("Combinational profile requires a virtual timing clock")
        required = ("set_input_delay", "set_output_delay", "set_input_transition", "set_load")
        for name in required:
            if not any(line.startswith(name + " ") for line in lines):
                raise ValueError(f"Combinational timing missing {name}")
        for name in ("set_input_delay", "set_output_delay"):
            if not any(line.startswith(name + " ") and " -max " in f" {line} " for line in lines):
                raise ValueError(f"Combinational timing missing max {name}")
    elif profile == SINGLE_CLOCK:
        if not bound_to_port and not legacy_untyped:
            raise ValueError("Sequential profile requires a clock driven by a port")
    else:
        raise ValueError(f"Unsupported physical profile: {profile!r}")
