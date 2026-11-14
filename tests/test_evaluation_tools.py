from types import SimpleNamespace
from unittest.mock import patch, sentinel

from agents.evaluation_tools import CandidateToolAdapter


def test_run_generic_synthesis_returns_dict(tmp_path):
    """
    Test that run_generic_synthesis correctly returns the synthesis result dict.
    """
    expected = {
        "status": "PASS",
        "generic_synthesis_stats": {"total_cells": 7},
    }
    candidate = SimpleNamespace(
        candidate_config=sentinel.candidate_config,
        candidate_root=tmp_path,
    )
    adapter = CandidateToolAdapter(validated=sentinel.validated_candidate)
    with (
        patch.object(
            CandidateToolAdapter,
            "_checked",
            return_value=(candidate, tmp_path),
        ) as checked,
        patch.object(CandidateToolAdapter, "_check_unchanged") as check_unchanged,
        patch(
            "agents.evaluation_tools.synthesize_generic",
            return_value=expected,
        ) as synthesize,
    ):
        result = adapter.run_generic_synthesis(log_dir=tmp_path, timeout=10)
    assert result == expected
    checked.assert_called_once_with(tmp_path, 10)
    synthesize.assert_called_once_with(
        sentinel.candidate_config,
        log_dir=tmp_path,
        timeout=10,
        working_dir=tmp_path,
    )
    check_unchanged.assert_called_once_with()
