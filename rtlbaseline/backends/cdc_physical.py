"""F09 qualification contract for the fixed PULP 32-bit two-phase CDC.

No arbitrary multi-clock RTL or autonomous optimization is admitted here.
Routed path evidence must come from extracted parasitics, not logical depth.
"""

import math
import re

MULTI_CLOCK = "multi_clock"
DESIGN_ID = "cdc_2phase_32"
TOP = "cc_cdc_2phase_synth"
CLOCKS = {"src_clk_i": 30.0, "dst_clk_i": 70.0}
MAX_DELAY = 30.0
REG_BITS = {"src_clk_i": 35, "dst_clk_i": 36}
CROSSINGS = {
    "async_req": ("src_clk_i", "dst_clk_i", 1),
    "async_ack": ("dst_clk_i", "src_clk_i", 1),
    "async_data": ("src_clk_i", "dst_clk_i", 32),
}
HOOK = "scripts/physical/cdc_post_route.tcl"
POLICY = "cdc32_identity_qualification_v1"
DIRECTIONS = (("src_clk_i", "dst_clk_i"), ("dst_clk_i", "src_clk_i"))


def _metric(method):
    return ("ns", "post_route", method)


TIMING_METRICS = {
    **{
        f"{d}_{kind}_wns_ns": _metric(f"OpenSTA {clock} intra-domain and I/O {kind} worst slack")
        for d, clock in (("src", "src_clk_i"), ("dst", "dst_clk_i"))
        for kind in ("setup", "hold")
    },
    **{
        f"{name}_max_delay_slack_ns": _metric(f"OpenSTA {name} worst constrained crossing slack")
        for name in CROSSINGS
    },
    "src_to_dst_max_delay_slack_ns": _metric(
        "OpenSTA worst source-to-destination maximum-delay slack"
    ),
    "dst_to_src_max_delay_slack_ns": _metric(
        "OpenSTA worst destination-to-source maximum-delay slack"
    ),
}


def canonical_sdc():
    lines = [
        "# F09 qualification only; experimental periods and I/O budgets, not rated frequencies."
    ]
    for name, period in CLOCKS.items():
        lines += [
            f"create_clock -name {name} -period {period:.1f} [get_ports {name}]",
            f"set_clock_uncertainty 0.1 [get_clocks {name}]",
        ]
    for clock, inputs, outputs in (
        ("src_clk_i", "src_data_i* src_valid_i", "src_ready_o"),
        ("dst_clk_i", "dst_ready_i", "dst_data_o* dst_valid_o"),
    ):
        lines += [
            f"set_input_delay -clock {clock} -max 1.0 [get_ports {{{inputs}}}]",
            f"set_input_delay -clock {clock} -min 0.0 [get_ports {{{inputs}}}]",
            f"set_output_delay -clock {clock} -max 1.0 [get_ports {{{outputs}}}]",
            f"set_output_delay -clock {clock} -min 0.0 [get_ports {{{outputs}}}]",
            f"set_input_transition 0.1 [get_ports {{{inputs}}}]",
            f"set_load 0.01 [get_ports {{{outputs}}}]",
        ]
    # No phase relation is asserted for asynchronous clock edges. Only cross-domain
    # hold is excluded; max paths remain constrained in both directions.
    for launch, capture in DIRECTIONS:
        lines += [
            f"set_max_delay -ignore_clock_latency -from [get_clocks {launch}] -to [get_clocks {capture}] {MAX_DELAY:.1f}",
            f"set_false_path -hold -from [get_clocks {launch}] -to [get_clocks {capture}]",
        ]
    for reset in ("src_rst_ni", "dst_rst_ni"):
        lines.append(f"set_false_path -from [get_ports {reset}]")
    return "\n".join(lines) + "\n"


def validate_pins(pins):
    design, physical = pins.get("design", {}), pins.get("physical", {})
    if not isinstance(design, dict) or not isinstance(physical, dict):
        raise ValueError("F09 requires explicit physical design and clock settings")
    if (
        design.get("id") != DESIGN_ID
        or design.get("top_module") != TOP
        or not design.get("bundle_manifest")
        or physical.get("qualification_policy") != POLICY
        or physical.get("clocks_ns") != CLOCKS
        or physical.get("clock_relationship") != "asynchronous"
        or physical.get("cdc_max_delay_ns") != MAX_DELAY
        or physical.get("clock_period_ns") != min(CLOCKS.values())
    ):
        raise ValueError("F09 requires the fixed CDC32 qualification clock contract")


def validate_source_sdc(path, period_ns):
    if period_ns != min(CLOCKS.values()) or path.read_text(encoding="utf-8") != canonical_sdc():
        raise ValueError("F09 source SDC differs from the exact CDC32 timing contract")


def validate_identity(golden_hash, candidate_hash):
    if candidate_hash != golden_hash:
        raise ValueError(
            "F09 qualification only: nonidentical CDC candidates remain blocked pending multi-clock proof/CDC admission"
        )


def validate_final_sdc(text):
    """Recognize the flattened write_sdc clock and exception inventory, fail closed.

    The post-route Tcl hook additionally queries live clocks and actual paths.
    Only simple fixed CDC qualification exceptions are supported.
    """
    text = re.sub(r"\\\r?\n[ \t]*", " ", text)
    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    # Normalized OpenSTA write_sdc commonly braces names. No Tcl eval is used.
    lines = [re.sub(r"\s+", " ", line.replace("{", "").replace("}", "")) for line in lines]
    clocks = {}
    delays = set()
    holds = set()
    resets = set()
    for line in lines:
        cmd = line.split()[0]
        if cmd == "create_clock":
            n = re.search(r"(?:^| )-name ([^ ]+)", line)
            p = re.search(r"(?:^| )-period ([0-9.]+)(?: |$)", line)
            port = re.findall(r"\[get_ports ([^\]]+)\]", line)
            if not n or not p or port != [n[1]] or n[1] in clocks:
                raise ValueError("Invalid or duplicate routed clock")
            clocks[n[1]] = float(p[1])
        elif cmd in {"set_max_delay", "set_false_path"}:
            # Remove source/destination collections before reading remaining options.
            match_from = re.search(r" -from \[get_clocks ([^\]]+)\]", line)
            match_to = re.search(r" -to \[get_clocks ([^\]]+)\]", line)
            if match_from and match_to:
                pair = (match_from[1], match_to[1])
                rest = line.replace(match_from[0], "").replace(match_to[0], "").split()[1:]
                if cmd == "set_max_delay":
                    numbers = [x for x in rest if re.fullmatch(r"[0-9.]+", x)]
                    if (
                        pair not in DIRECTIONS
                        or pair in delays
                        or len(rest) != 2
                        or "-ignore_clock_latency" not in rest
                        or len(numbers) != 1
                        or float(numbers[0]) != MAX_DELAY
                    ):
                        raise ValueError("Unexpected crossing max-delay constraint")
                    delays.add(pair)
                else:
                    if pair not in DIRECTIONS or pair in holds or rest != ["-hold"]:
                        raise ValueError("Unexpected cross-domain false path")
                    holds.add(pair)
            else:
                # OpenSTA may coalesce identical reset exceptions and serialize
                # the same two literal top-level ports as a Tcl list. Accept
                # only that exact reset inventory, never a wildcard, pin, clock,
                # through/to restriction or additional path exception.
                reset = r"(src_rst_ni|dst_rst_ni)"
                single = re.fullmatch(rf"set_false_path -from \[get_ports {reset}\]", line)
                grouped = re.fullmatch(
                    rf"set_false_path -from \[list \[get_ports {reset}\] "
                    rf"\[get_ports {reset}\]\]",
                    line,
                )
                collection = re.fullmatch(
                    rf"set_false_path -from \[get_ports {reset} {reset}\]", line
                )
                match = single or grouped or collection
                names = match.groups() if match else ()
                if not names or len(set(names)) != len(names) or resets.intersection(names):
                    raise ValueError(f"Unexpected reset or broad timing exception: {line!r}")
                resets.update(names)
        elif cmd in {
            "create_generated_clock",
            "set_clock_groups",
            "set_multicycle_path",
            "set_min_delay",
            "set_disable_timing",
            "set_case_analysis",
            "set_logic_zero",
            "set_logic_one",
            "set_logic_dc",
            "set_max_time_borrow",
            "unset_path_exceptions",
            "reset_path",
            "set_path_margin",
        }:
            raise ValueError(f"Unsupported routed timing exception: {cmd}")
    if (
        clocks != CLOCKS
        or delays != set(DIRECTIONS)
        or holds != set(DIRECTIONS)
        or resets != {"src_rst_ni", "dst_rst_ni"}
    ):
        raise ValueError("Routed SDC missing required CDC clocks or timing constraints")
    return clocks


def parse_timing(path):
    """Consume strict TSV emitted by pinned post-extraction Tcl, not arbitrary log summaries."""
    rows = path.read_text(encoding="utf-8").splitlines()
    if not rows or rows[0] != "RTLRECIPE_CDC_STA_V1\trcx\tns" or rows[-1] != "END":
        raise ValueError("Incomplete or non-extracted CDC timing evidence")
    clock_rows, intra, directions, crosses = {}, {}, {}, {}

    def add(target, key, value):
        if key in target:
            raise ValueError(f"Duplicate CDC evidence: {key}")
        target[key] = value

    def num(value):
        v = float(value)
        if not math.isfinite(v) or abs(v) > 1e6:
            raise ValueError("Invalid CDC slack or period")
        return v

    def timing(fields):
        slack, start, end = fields
        if not start.strip() or not end.strip():
            raise ValueError("Empty STA endpoint")
        return {"slack_ns": num(slack), "startpoint": start, "endpoint": end}

    for line in rows[1:-1]:
        f = line.split("\t")
        if f[0] == "CLOCK" and len(f) == 4:
            add(clock_rows, f[1], (num(f[2]), int(f[3])))
        elif f[0] == "INTRA" and len(f) == 6:
            add(intra, (f[1], f[2]), timing(f[3:]))
        elif f[0] == "DIRECTION" and len(f) == 6:
            add(directions, (f[1], f[2]), timing(f[3:]))
        elif f[0] == "CROSS" and len(f) == 9:
            name, bit, launch, capture, net = f[1:6]
            add(
                crosses,
                (name, int(bit)),
                {"launch": launch, "capture": capture, "net": net, **timing(f[6:])},
            )
        else:
            raise ValueError(f"Malformed CDC STA row: {line}")
    if clock_rows != {k: (v, REG_BITS[k]) for k, v in CLOCKS.items()}:
        raise ValueError("Missing or altered mapped CDC clock/register inventory")
    if set(intra) != {(c, m) for c in CLOCKS for m in ("setup", "hold")} or set(directions) != set(
        DIRECTIONS
    ):
        raise ValueError("Missing intra-domain or cross-domain timing")
    if set(crosses) != {(n, i) for n, (_, _, w) in CROSSINGS.items() for i in range(w)}:
        raise ValueError("Missing required CDC crossing bit")
    for name, (launch, capture, width) in CROSSINGS.items():
        rr = [crosses[name, i] for i in range(width)]
        if any(r["launch"] != launch or r["capture"] != capture or not r["net"] for r in rr):
            raise ValueError("CDC crossing domain or net mismatch")
        if any(len({r[k] for r in rr}) != width for k in ("net", "endpoint", "startpoint")):
            raise ValueError("CDC crossing bits do not have distinct physical paths")
        # The unrestricted worst path must not be more positive than a subset.
        if directions[launch, capture]["slack_ns"] > min(r["slack_ns"] for r in rr) + 1e-5:
            raise ValueError("Inconsistent crossing and direction worst slack")
    req = crosses["async_req", 0]
    data = [crosses["async_data", i] for i in range(32)]
    if any(req[k] == row[k] for row in data for k in ("net", "startpoint", "endpoint")):
        raise ValueError("Request and payload crossings share a physical path identity")
    metrics = {
        f"{d}_{kind}_wns_ns": intra[clock, kind]["slack_ns"]
        for d, clock in (("src", "src_clk_i"), ("dst", "dst_clk_i"))
        for kind in ("setup", "hold")
    }
    metrics.update(
        {
            f"{n}_max_delay_slack_ns": min(crosses[n, i]["slack_ns"] for i in range(w))
            for n, (_, _, w) in CROSSINGS.items()
        }
    )
    metrics.update(
        src_to_dst_max_delay_slack_ns=directions[DIRECTIONS[0]]["slack_ns"],
        dst_to_src_max_delay_slack_ns=directions[DIRECTIONS[1]]["slack_ns"],
    )
    return {
        "status": "PASS" if min(metrics.values()) >= 0 else "FAIL",
        "metrics": metrics,
        "clock_period_ns_by_port": dict(CLOCKS),
        "register_bits_by_clock": dict(REG_BITS),
        "crossing_bits": {
            n: [crosses[n, i] for i in range(w)] for n, (_, _, w) in CROSSINGS.items()
        },
        "intra_domain_paths": {f"{c}:{k}": v for (c, k), v in intra.items()},
        "cross_domain_paths": {f"{a}:{b}": v for (a, b), v in directions.items()},
        "policy": POLICY,
        "scope": "identity control; routed RCX timing, not CDC metastability or general multi-clock proof",
    }
