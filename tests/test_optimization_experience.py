"""Deterministic tests for measured decisions and bounded search context."""

import json

import pytest

from agents.optimization_experience import experience_bundle, summarize_measurements

DIRECTIONS = {"power": -1, "area": -1, "speed": 1}


def entry(cid, power=10, area=10, speed=10):
    return {
        "candidate_id": cid,
        "report": {
            "settings_sha256": "fixed",
            "metrics": {
                name: {"baseline": 10, "candidate": value}
                for name, value in (("power", power), ("area", area), ("speed", speed))
            },
        },
    }


def history(cid, verified=True):
    return {
        "candidate_id": cid,
        "rtl": f"module {cid}; endmodule",
        "evaluation_status": "VERIFIED" if verified else "REJECTED",
        "formal_status": "PROVED" if verified else "NOT_RUN",
        "strategy": {"next_transformation": "Preserve behavior"},
    }


def test_outcomes_and_pareto_front():
    assert summarize_measurements([], DIRECTIONS)["verdict"] == "NOT_MEASURED"
    for e, verdict in [
        (entry("same"), "NO_GAIN"),
        (entry("bad", 12), "REGRESSION"),
        (entry("trade", 5, 11), "TRADEOFF"),
        (entry("better", 5), "IMPROVEMENT"),
    ]:
        assert summarize_measurements([e], DIRECTIONS)["verdict"] == verdict
    summary = summarize_measurements(
        [
            entry("trade", 5, 11),
            entry("duplicate", 5, 11),
            entry("better", 5),
            entry("fast", 6, 10, 12),
        ],
        DIRECTIONS,
    )
    assert summary["frontier_ids"] == ["better", "fast"]
    assert summary["improved_ids"] == ["better", "fast"]
    assert summary["equal_metric_vectors"] == [
        {"candidate_id": "duplicate", "same_metrics_as": "trade"}
    ]


def test_use_tradeoff_as_parent_and_failed_rtl_as_debug_context():
    bundle = json.loads(
        experience_bundle(
            [history("trade"), history("bad", False)],
            [entry("trade", 5, 11)],
            DIRECTIONS,
            parent_policy="pareto",
            max_chars=8192,
        )
    )
    assert bundle["selected_parent"]["candidate_id"] == "trade"
    assert bundle["latest_attempt"]["candidate_id"] == "bad"
    assert bundle["latest_attempt"]["rtl"] == "module bad; endmodule"
    assert bundle["measured_summary"]["verdict"] == "TRADEOFF"
    assert (
        json.loads(
            experience_bundle(
                [history("trade")],
                [entry("trade", 5, 11)],
                DIRECTIONS,
                parent_policy="golden",
                max_chars=8192,
            )
        )["selected_parent"]["kind"]
        == "GOLDEN"
    )


def test_no_unverified_parent_or_silent_truncation():
    with pytest.raises(ValueError, match="correctness"):
        experience_bundle(
            [history("bad", False)],
            [entry("bad", 5)],
            DIRECTIONS,
            parent_policy="pareto",
            max_chars=8192,
        )
    huge = {**history("large"), "rtl": "x" * 6000}
    with pytest.raises(ValueError, match="exceeds experience budget"):
        experience_bundle([huge], [], DIRECTIONS, parent_policy="pareto", max_chars=4096)
    mismatch = entry("other")
    mismatch["report"]["settings_sha256"] = "other"
    with pytest.raises(ValueError, match="Incomparable"):
        summarize_measurements([entry("one"), mismatch], DIRECTIONS)


def test_historical_experience_is_advisory_only():
    old = {
        "candidate_id": "old",
        "historical_campaign": "old-trial",
        "strategy": {"lesson": "test"},
    }
    bundle = json.loads(
        experience_bundle(
            [], [], DIRECTIONS, parent_policy="pareto", max_chars=8192, historical_experience=[old]
        )
    )
    assert bundle["selected_parent"]["kind"] == "GOLDEN"
    assert bundle["historical_experience_advisory_only"] == [old]
    assert bundle["measured_summary"]["verdict"] == "NOT_MEASURED"
