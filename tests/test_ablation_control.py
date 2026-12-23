import copy
import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from agents.ablation_control import (
    ARMS,
    PLAN,
    check_trace,
    digest,
    run_control,
    sampling_seed,
    scheduled_jobs,
    trial_path,
    validate_seed_flags,
)


class FakeCoordinator:
    max_iterations = 3

    def __init__(self, failure_at=None):
        self.events = []
        self.attempts_started = 0
        self.failure_at = failure_at

    async def run_one(self, *, designer, evaluator, learner, feedback, optimization_context):
        self.attempts_started += 1
        i = self.attempts_started
        cid = f"{i:012x}"
        self.events.append(
            {
                "event": "STARTED",
                "iteration": i,
                "attempt_id": cid,
                "feedback_mode": self._research_feedback_mode,
                "learner_feedback_sha256": digest(feedback),
                "optimization_context_sha256": digest(optimization_context),
            }
        )
        if self.failure_at == i:
            self.events.append({"event": "INFERENCE_FAILED", "attempt_id": cid})
            return SimpleNamespace(proposal=None, disposition="INFERENCE_FAILED")
        disposition = "REPEATED" if i == 3 else "EVALUATED"
        self.events.append({"event": "COMPLETED", "candidate_id": cid, "disposition": disposition})
        return SimpleNamespace(
            proposal=SimpleNamespace(candidate_id=cid),
            disposition=disposition,
            learning=SimpleNamespace(feedback_for_designer=f"local-{i}") if i < 3 else None,
            reason=None,
            eligible=i == 2,
        )


async def trace_for(arm, failure_at=None, sampling_mode="seeded"):
    coord = FakeCoordinator(failure_at)
    history = []
    seeds = []
    scored = []
    reflected = []

    async def launch(seed):
        seeds.append(seed)
        return object()

    async def physical(outcome):
        scored.append(outcome.proposal.candidate_id)
        return "routed-feedback"

    async def reflect(outcome, feedback, routed):
        cid = outcome.proposal.candidate_id
        reflected.append(cid)
        history.append(cid + ":strategy")
        output = feedback + "+LLM"
        coord.events.append(
            {"event": "REFLECTED", "candidate_id": cid, "feedback_sha256": digest(output)}
        )
        return output

    def observe(outcome, include_history, *, already_reflected):
        if include_history:
            history.append(outcome.proposal.candidate_id + ":deterministic")
        return {"status": "MEASURED" if outcome.eligible else "NOT_ADMITTED"}

    trace = await run_control(
        arm=arm,
        seed=11,
        sampling_mode=sampling_mode,
        coordinator=coord,
        launch_designer=launch,
        evaluator=object(),
        learner=object(),
        build_context=lambda: json.dumps(history),
        verified=lambda out: out.eligible,
        physical=physical,
        reflect=reflect,
        observe=observe,
        unscored=lambda *args: "duplicate-feedback",
    )
    coord.events.append(
        {
            "event": "DECISION",
            "reason": "INFERENCE_FAILED" if failure_at else "BUDGET_EXHAUSTED",
            "candidates": [],
        }
    )
    return trace, coord.events, seeds, scored, reflected


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads(PLAN.read_text())

    def test_full_population(self):
        jobs = scheduled_jobs(self.plan)
        self.assertEqual(len(jobs), 54)
        self.assertEqual(sum(j["attempt_budget"] for j in jobs), 162)
        self.assertEqual(len({trial_path(Path("output"), j) for j in jobs}), 54)
        for arm in ARMS:
            self.assertEqual(sum(j["arm"] == arm for j in jobs), 18)

    def test_pilot_population(self):
        jobs = scheduled_jobs(self.plan, pilot=True)
        self.assertEqual([j["arm"] for j in jobs], list(ARMS))
        self.assertEqual({j["design_id"] for j in jobs}, {"rtllm_v21_adder_8bit"})
        self.assertEqual({j["seed"] for j in jobs}, {11})

    def test_drift_rejected(self):
        self.plan["jobs"].pop()
        with self.assertRaises(ValueError):
            scheduled_jobs(self.plan)

    def test_seeds_unique(self):
        self.assertEqual(len({sampling_seed(s, i) for s in (11, 23, 37) for i in range(1, 4)}), 9)


class ControlTests(unittest.IsolatedAsyncioTestCase):
    async def test_unseeded_repetitions_keep_labels_without_seed_requests(self):
        for arm in ARMS:
            trace, events, labels, scored, reflected = await trace_for(
                arm, sampling_mode="unseeded"
            )
            self.assertEqual(labels, [33, 34, 35])
            self.assertEqual(scored, ["000000000002"])
            self.assertEqual(len(reflected), 3 if arm == "C" else 0)
            self.assertEqual([r["designer_seed_label"] for r in trace["rows"]], labels)
            self.assertTrue(all(r["sampling_seed"] is None for r in trace["rows"]))
            self.assertTrue(all(r["seed_parameter_sent"] is False for r in trace["rows"]))
            self.assertTrue(
                check_trace(
                    trace,
                    events,
                    arm=arm,
                    seed=11,
                    initial_context_sha256=digest("[]"),
                    sampling_mode="unseeded",
                )
            )

    async def test_unseeded_receipt_cannot_claim_seeded_results(self):
        trace, events, *_ = await trace_for("A", sampling_mode="unseeded")
        with self.assertRaises(ValueError):
            check_trace(trace, events, arm="A", seed=11, initial_context_sha256=digest("[]"))
        trace["rows"][0]["sampling_seed"] = 33
        with self.assertRaises(ValueError):
            check_trace(
                trace,
                events,
                arm="A",
                seed=11,
                initial_context_sha256=digest("[]"),
                sampling_mode="unseeded",
            )

    def test_seed_flags_must_match_explicit_protocol(self):
        validate_seed_flags("seeded", True, True)
        validate_seed_flags("unseeded", False, False)
        for mode, designer, learner in (
            ("seeded", False, False),
            ("unseeded", True, True),
            ("unseeded", False, True),
            ("invalid", False, False),
        ):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                validate_seed_flags(mode, designer, learner)

    async def test_all_arms_score_same_eligible_attempt(self):
        for arm in ARMS:
            with self.subTest(arm=arm):
                trace, events, seeds, scored, reflected = await trace_for(arm)
                self.assertEqual(seeds, [33, 34, 35])
                self.assertEqual(scored, ["000000000002"])
                self.assertEqual(len(reflected), 3 if arm == "C" else 0)
                self.assertTrue(
                    check_trace(
                        trace, events, arm=arm, seed=11, initial_context_sha256=digest("[]")
                    )
                )

    async def test_blind_arm_cannot_see_feedback_or_history(self):
        trace, _, *_ = await trace_for("A")
        for row in trace["rows"]:
            self.assertIsNone(row["feedback_in_sha256"])
            self.assertIsNone(row["feedback_out"])
            self.assertEqual(row["context_in_sha256"], digest("[]"))

    async def test_deterministic_feedback_not_reflection(self):
        trace, _, *_ = await trace_for("B")
        self.assertEqual(trace["rows"][1]["feedback_in_sha256"], digest("local-1"))
        self.assertEqual(trace["rows"][1]["feedback_out"], "routed-feedback")
        self.assertNotEqual(trace["rows"][1]["context_in_sha256"], digest("[]"))
        self.assertFalse(any(r["llm_reflected"] for r in trace["rows"]))

    async def test_full_reflection_chain(self):
        trace, _, *_ = await trace_for("C")
        self.assertEqual(trace["rows"][1]["feedback_in_sha256"], digest("local-1+LLM"))
        self.assertEqual(trace["rows"][2]["feedback_out"], "duplicate-feedback+LLM")

    async def test_inference_failure_consumes_slot_and_stops(self):
        for arm in ARMS:
            trace, events, seeds, *_ = await trace_for(arm, failure_at=2)
            self.assertEqual(seeds, [33, 34])
            self.assertEqual(len(trace["rows"]), 2)
            self.assertFalse(
                check_trace(trace, events, arm=arm, seed=11, initial_context_sha256=digest("[]"))
            )

    async def test_trace_rejects_leakage(self):
        trace, events, *_ = await trace_for("A")
        for field, value in (
            ("feedback_out", "leak"),
            ("sampling_seed", 999),
            ("context_in_sha256", digest("history")),
            ("llm_reflected", True),
        ):
            broken = copy.deepcopy(trace)
            broken["rows"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                check_trace(broken, events, arm="A", seed=11, initial_context_sha256=digest("[]"))

    async def test_trace_rejects_fabricated_deterministic_feedback(self):
        trace, events, *_ = await trace_for("B")
        trace["rows"][0]["feedback_out"] = "fabricated"
        with self.assertRaises(ValueError):
            check_trace(trace, events, arm="B", seed=11, initial_context_sha256=digest("[]"))

    async def test_trace_rejects_missing_reflection(self):
        trace, events, *_ = await trace_for("C")
        del events[2]
        with self.assertRaises(ValueError):
            check_trace(trace, events, arm="C", seed=11, initial_context_sha256=digest("[]"))

    async def test_trace_rejects_unscheduled_decision_promotion(self):
        trace, events, *_ = await trace_for("A")
        events[-1]["candidates"] = ["000000000002"]
        with self.assertRaises(ValueError):
            check_trace(trace, events, arm="A", seed=11, initial_context_sha256=digest("[]"))


if __name__ == "__main__":
    unittest.main()
