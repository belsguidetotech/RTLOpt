from agents.coordinator import RTLOptCoordinator


class DummyOrchestrator(RTLOptCoordinator):
    def __init__(self):
        super().__init__(None, None, None)


def test_best_candidate_selection():
    """
    Test that Orchestrator._update_best_candidate tracks the candidate
    with the lowest 'area' among VERIFIED candidates.
    """
    orch = DummyOrchestrator()
    assert orch.best_candidate_id is None
    assert orch.best_metrics is None

    orch._update_best_candidate("cand1", {"status": "VERIFIED", "area": 100})
    assert orch.best_candidate_id == "cand1"
    assert orch.best_metrics["area"] == 100

    orch._update_best_candidate("cand2", {"status": "VERIFIED", "area": 150})
    assert orch.best_candidate_id == "cand1"
    assert orch.best_metrics["area"] == 100

    orch._update_best_candidate("cand3", {"status": "VERIFIED", "area": 50})
    assert orch.best_candidate_id == "cand3"
    assert orch.best_metrics["area"] == 50

    orch._update_best_candidate("cand4", {"status": "FAIL", "area": 10})
    assert orch.best_candidate_id == "cand3"
    assert orch.best_metrics["area"] == 50
