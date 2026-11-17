"""Call RTLOpt's existing Reflective Learner directly on a failed MAC attempt.

Usage, from the RTLOpt repository root:
    PYTHONPATH="$PWD" python ~/Downloads/run_mac_reflective_learner.py
    PYTHONPATH="$PWD" python ~/Downloads/run_mac_reflective_learner.py --execute

No RTL generation or EDA occurs. --execute authorizes one paid LLM request.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from uuid import uuid4


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("experiments/research_mac_sonnet_002"))
    p.add_argument("--candidate-id", default="88addd01b339")
    p.add_argument("--evaluation-id", default="88addd01b339-eval")
    p.add_argument("--max-tokens", type=int, default=8192)
    p.add_argument("--execute", action="store_true", help="Authorize one paid Learner inference")
    args = p.parse_args()

    from agents.context import sha256_file
    from agents.reflective_learner import ReflectiveConfig, ReflectiveLearner
    from agents.schemas import EvaluationResult, LearningRecord

    root = args.root.resolve(strict=True)
    candidate_root = root / args.candidate_id
    learning_path = candidate_root / "learning" / args.evaluation_id / "learning.json"
    evaluation_path = candidate_root / "evaluations" / args.evaluation_id / "evaluation.json"
    record = LearningRecord.model_validate_json(learning_path.read_text(encoding="utf-8"))
    evaluation = EvaluationResult.model_validate_json(evaluation_path.read_text(encoding="utf-8"))

    # Ensure this is a matching, immutable correctness-failure record.
    assert record.candidate_id == args.candidate_id
    assert record.evaluation_id == args.evaluation_id
    assert record.campaign_id == evaluation.campaign_id
    assert record.evaluation_status == evaluation.overall_status == "REJECTED"
    assert record.next_action == "FIX_CORRECTNESS"
    assert evaluation.stages["functional_simulation"].status == "FAIL"
    assert Path(record.evaluation.path).resolve(strict=True) == evaluation_path.resolve(strict=True)
    assert record.evaluation.sha256 == sha256_file(evaluation_path)
    assert record.stage_statuses == {key: value.status for key, value in evaluation.stages.items()}
    proposal_path = candidate_root / "proposal.json"
    assert Path(record.proposal.path).resolve(strict=True) == proposal_path.resolve(strict=True)
    assert record.proposal.sha256 == sha256_file(proposal_path)
    assert learning_path.is_file()

    cfg = ReflectiveConfig(
        model=os.environ.get("RTLOPT_LEARNER_MODEL", "z-ai/glm-5.3"),
        base_url=os.environ.get("RTLOPT_LEARNER_BASE_URL", "https://openrouter.ai/api/v1"),
        provider=os.environ.get("RTLOPT_LEARNER_OPENROUTER_PROVIDER", "wafer/us"),
        seed=int(os.environ.get("RTLOPT_LEARNER_SEED", "11")),
        max_tokens=args.max_tokens,
        timeout_seconds=float(os.environ.get("RTLOPT_LEARNER_TIMEOUT", "300")),
        key_env="RTLOPT_LEARNER_API_KEY",
    )
    print("Validated local failure evidence:", evaluation_path)
    print("Status:", evaluation.overall_status)
    print("Simulation:", evaluation.stages["functional_simulation"].status)
    print("Learner model/provider:", cfg.model, cfg.provider)
    if not args.execute:
        print("PREFLIGHT PASS: no LLM request, RTL generation or EDA executed")
        return 0
    if not os.environ.get(cfg.key_env):
        raise SystemExit(f"Missing {cfg.key_env}; set it locally, never share the key")

    campaign_id = "mac-learn-" + uuid4().hex[:10]
    feedback = ReflectiveLearner(cfg).refine(
        evaluation_path=evaluation_path,
        deterministic_feedback=record.feedback_for_designer,
        output_dir=root,
        campaign_id=campaign_id,
        phase="diagnosis",
    )
    receipt_path = candidate_root / "reflections" / f"{campaign_id}-diagnosis.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    print("Reflection receipt:", receipt_path)
    print("Status:", receipt["status"])
    print("Usage:", (receipt.get("inference") or {}).get("usage"))
    if receipt.get("strategy"):
        print("Learner strategy:", json.dumps(receipt["strategy"], indent=2))
        print("Refined feedback for a future Designer attempt:\n", feedback)
        print("No Claude generation or EDA was executed")
        return 0
    print("Fallback reason:", receipt.get("failure_type"))
    print("Deterministic feedback preserved. No Claude generation or EDA was executed")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
