"""No LLM or EDA is triggered merely by parsing experimental arm flags."""

import sys

from agents.run_campaign import parse_args


def test_deterministic_default_and_novelty_off(monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_campaign",
            "--manifest",
            "b.toml",
            "--baseline-report",
            "r.json",
            "--testbench-top",
            "tb",
            "--success-marker",
            "PASS",
        ],
    )
    a = parse_args()
    assert a.learner_mode == "deterministic"
    assert not a.reject_cosmetic_duplicates
    assert not a.execute


def test_reflective_separate_model_and_explicit_novelty_flag(monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_campaign",
            "--manifest",
            "b.toml",
            "--baseline-report",
            "r.json",
            "--testbench-top",
            "tb",
            "--success-marker",
            "PASS",
            "--learner-mode",
            "reflective",
            "--learner-model",
            "research/reasoner",
            "--learner-base-url",
            "https://api.example.com/v1",
            "--learner-max-tokens",
            "1024",
            "--reject-cosmetic-duplicates",
        ],
    )
    a = parse_args()
    assert a.learner_mode == "reflective"
    assert a.learner_model == "research/reasoner"
    assert a.learner_max_tokens == 1024
    assert a.reject_cosmetic_duplicates
