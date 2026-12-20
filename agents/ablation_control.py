"""Small, isolated control policy; production admission and scoring stay authoritative."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ARMS = ("A", "B", "C")
SCHEMA = "rtlrecipe.ablation.trace.v1"
PLAN = Path("datasets/rtlrecipe_v1/ablation-plan-v1.json")
SOURCE_LOCK = Path("datasets/rtlrecipe_v1/source-lock.json")
SAMPLING_AMENDMENT = Path("datasets/rtlrecipe_v1/ablation-sampling-amendment-v1.json")
SAMPLING_MODES = ("seeded", "unseeded")


def sends_seed(mode):
    """The replicate label is not evidence that a hosted provider received a seed."""
    if mode not in SAMPLING_MODES:
        raise ValueError("Unknown sampling protocol")
    return mode == "seeded"


def validate_seed_flags(mode, designer, learner):
    expected = sends_seed(mode)
    if designer is not expected or learner is not expected:
        value = int(expected)
        raise ValueError(
            f"Sampling protocol {mode} requires RTLOPT_LLM_SEND_SEED={value} "
            f"and RTLOPT_LEARNER_SEND_SEED={value}"
        )


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest() if text is not None else None


def sampling_seed(seed, ordinal):
    """Distinct per-attempt requests, identical across arms; no independence claim."""
    if seed not in (11, 23, 37) or not 1 <= ordinal <= 3:
        raise ValueError("Unexpected paired sampling seed or attempt index")
    return seed * 3 + ordinal - 1


def scheduled_jobs(plan, pilot=False):
    if plan["seeds"] != [11, 23, 37] or plan["attempts_per_campaign"] != 3:
        raise ValueError("Unexpected preregistered budget")
    designs = [d["design_id"] for d in plan["selected_designs"]]
    if len(set(designs)) != 6 or set(plan["arms"]) != set(ARMS):
        raise ValueError("Unexpected preregistered design or arm population")
    expected = {(d, seed, a) for d in designs for seed in plan["seeds"] for a in ARMS}
    actual = {(j["design_id"], j["seed"], j["arm"]) for j in plan["jobs"]}
    if (
        expected != actual
        or len(plan["jobs"]) != len(expected)
        or any(j["attempt_budget"] != 3 for j in plan["jobs"])
    ):
        raise ValueError("Preregistered job population drift")
    # Rotate within paired blocks, rather than running an entire arm first.
    order = []
    for i, design in enumerate(designs[:1] if pilot else designs):
        for j, seed in enumerate(plan["seeds"][:1] if pilot else plan["seeds"]):
            shift = (i + j) % 3
            for arm in ARMS[shift:] + ARMS[:shift]:
                order.append({"design_id": design, "seed": seed, "arm": arm, "attempt_budget": 3})
    return order


def job_name(job):
    return f"ablation-{job['design_id']}-{job['arm']}"


def trial_path(study, job):
    return study / job_name(job) / f"{job_name(job)}-{job['seed']}"


def write_new(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


async def run_control(
    *,
    arm,
    seed,
    coordinator,
    launch_designer,
    evaluator,
    learner,
    build_context,
    verified,
    physical,
    reflect,
    observe,
    unscored,
    sampling_mode="seeded",
):
    """A uses a frozen initial contract, B gets deterministic evidence, C adds reflection.

    All arms reserve the same slots, run the same coordinator and physical gate.
    No partial-trial recovery here: failed/interrupted jobs consume their scheduled
    denominator and must be reported, never silently retried.
    """
    if arm not in ARMS or coordinator.attempts_started:
        raise ValueError("Ablations require a valid arm and fresh trial")
    if coordinator.max_iterations != 3:
        raise ValueError("Ablations require exactly three reserved slots")
    send_seed = sends_seed(sampling_mode)
    coordinator._research_feedback_mode = "none" if arm == "A" else "physical"
    initial = build_context()
    feedback = None
    rows = []
    for ordinal in range(1, 4):
        context = initial if arm == "A" else build_context()
        seed_label = sampling_seed(seed, ordinal)
        designer = await launch_designer(seed_label)
        outcome = await coordinator.run_one(
            designer=designer,
            evaluator=evaluator,
            learner=learner,
            feedback=feedback,
            optimization_context=context,
        )
        row = {
            "ordinal": ordinal,
            "designer_seed_label": seed_label,
            "sampling_seed": seed_label if send_seed else None,
            "seed_parameter_sent": send_seed,
            "feedback_in_sha256": digest(feedback),
            "context_in_sha256": digest(context),
            "disposition": outcome.disposition,
        }
        if outcome.disposition == "INFERENCE_FAILED":
            row["candidate_id"] = coordinator.events[-1]["attempt_id"]
            rows.append(row)
            break
        if outcome.proposal is None:
            raise ValueError("Completed attempt requires a proposal")
        row["candidate_id"] = outcome.proposal.candidate_id
        routed = verified(outcome)
        if routed:
            deterministic = await physical(outcome)
        elif outcome.learning is not None and outcome.disposition == "EVALUATED":
            deterministic = outcome.learning.feedback_for_designer
        elif outcome.disposition in {"SKIPPED", "REPEATED"}:
            deterministic = unscored(outcome.proposal, outcome.disposition, outcome.reason)
        else:
            raise ValueError("Unexpected completed outcome or missing deterministic evidence")
        if not isinstance(deterministic, str) or not deterministic.strip():
            raise ValueError("Missing deterministic feedback")
        if arm == "C":
            feedback = await reflect(outcome, deterministic, routed)
            physical_record = observe(outcome, False, already_reflected=True)
        else:
            physical_record = observe(outcome, arm == "B", already_reflected=False)
            feedback = deterministic if arm == "B" else None
        if feedback is not None and (
            not isinstance(feedback, str) or not 0 < len(feedback) <= 2048
        ):
            raise ValueError("Invalid feedback budget")
        row.update(
            physical_eligible=routed,
            physical=physical_record,
            deterministic_feedback=deterministic,
            feedback_out=feedback,
            llm_reflected=arm == "C",
        )
        rows.append(row)
    return {
        "schema_version": SCHEMA,
        "arm": arm,
        "seed": seed,
        "sampling_mode": sampling_mode,
        "rows": rows,
    }


def check_trace(
    trace, events, *, arm, seed, initial_context_sha256, sampling_mode="seeded"
):
    """Audit event order, sampling schedule, feedback binding and actual reflection count."""
    send_seed = sends_seed(sampling_mode)
    if (
        trace.get("schema_version") != SCHEMA
        or trace.get("arm") != arm
        or trace.get("seed") != seed
        or trace.get("sampling_mode") != sampling_mode
        or arm not in ARMS
    ):
        raise ValueError("Ablation trace identity mismatch")
    rows = trace["rows"]
    if not 1 <= len(rows) <= 3:
        raise ValueError("Ablation attempt count mismatch")
    pos = 0
    previous = None
    seen = set()
    for ordinal, row in enumerate(rows, 1):
        if pos + 1 >= len(events):
            raise ValueError("Truncated attempt ledger")
        start, end = events[pos : pos + 2]
        pos += 2
        cid = row["candidate_id"]
        if (
            cid in seen
            or row["ordinal"] != ordinal
            or row["designer_seed_label"] != sampling_seed(seed, ordinal)
            or row["sampling_seed"] != (sampling_seed(seed, ordinal) if send_seed else None)
            or row["seed_parameter_sent"] is not send_seed
            or start["event"] != "STARTED"
            or start["iteration"] != ordinal
            or start["attempt_id"] != cid
            or start.get("feedback_mode") != ("none" if arm == "A" else "physical")
            or start.get("learner_feedback_sha256") != digest(previous)
            or row["feedback_in_sha256"] != digest(previous)
            or start.get("optimization_context_sha256") != row["context_in_sha256"]
            or ((arm == "A" or ordinal == 1) and row["context_in_sha256"] != initial_context_sha256)
        ):
            raise ValueError("Unexpected attempt identity, seed, feedback or context")
        seen.add(cid)
        if row["disposition"] == "INFERENCE_FAILED":
            if (
                end["event"] != "INFERENCE_FAILED"
                or end["attempt_id"] != cid
                or ordinal != len(rows)
            ):
                raise ValueError("Invalid inference failure sequence")
            break
        if (
            end["event"] != "COMPLETED"
            or end["candidate_id"] != cid
            or end["disposition"] != row["disposition"]
            or row["llm_reflected"] != (arm == "C")
        ):
            raise ValueError("Unexpected completed event or reflection mode")
        previous = row["feedback_out"]
        if arm == "A" and previous is not None:
            raise ValueError("Blinded Designer received feedback")
        if arm == "B" and previous != row["deterministic_feedback"]:
            raise ValueError("Deterministic control feedback changed")
        if arm == "C":
            if pos >= len(events):
                raise ValueError("Missing reflection")
            reflection = events[pos]
            pos += 1
            if (
                reflection["event"] != "REFLECTED"
                or reflection["candidate_id"] != cid
                or reflection["feedback_sha256"] != digest(previous)
            ):
                raise ValueError("Reflection chain mismatch")
    if pos != len(events) - 1 or events[pos]["event"] != "DECISION":
        raise ValueError("Unexpected trailing events or missing decision")
    failed = rows[-1]["disposition"] == "INFERENCE_FAILED"
    if events[pos]["reason"] != ("INFERENCE_FAILED" if failed else "BUDGET_EXHAUSTED"):
        raise ValueError("Decision differs from trial termination")
    if events[pos]["candidates"] not in ([], ()):
        raise ValueError("Ablation must not claim independent promotion")
    if not failed and len(rows) != 3:
        raise ValueError("Incomplete fixed-budget control")
    return not failed
