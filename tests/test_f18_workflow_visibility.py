"""Offline regression checks for F18 Actions run-visibility recovery."""

import json
import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from agents.physical_automation import (
    GENERIC_WORKFLOW_TITLE,
    PhysicalAutomation,
    PhysicalAutomationError,
)
from scripts.physical.ppa_report import RUN_STATUS_RETRY_DELAYS, read_run_status

RUN = 50922235896
SHA = "a" * 40
REPO = "test/repo"
BRANCH = "physical/test"
URL = f"https://github.com/{REPO}/actions/runs/{RUN}"


def api_error(message):
    return subprocess.CalledProcessError(1, ["gh", "api"], stderr=message)


def cli_response(args, stdout="", stderr="", code=0):
    return subprocess.CompletedProcess(args, code, stdout, stderr)


class TestIdentityRunVisibility(unittest.TestCase):
    def test_404_then_success_reads_exact_same_id(self):
        payload = {"status": "completed", "conclusion": "success"}
        with (
            patch(
                "scripts.physical.ppa_report.subprocess.check_output",
                side_effect=[api_error("gh: Not Found (HTTP 404)"), json.dumps(payload)],
            ) as command,
            patch("scripts.physical.ppa_report.time.sleep") as sleep,
        ):
            self.assertEqual(read_run_status(REPO, RUN), payload)
        self.assertEqual(command.call_count, 2)
        self.assertEqual(command.call_args_list[0], command.call_args_list[1])
        self.assertEqual(
            command.call_args.args[0], ("gh", "api", f"repos/{REPO}/actions/runs/{RUN}")
        )
        self.assertEqual(command.call_args.kwargs["stderr"], subprocess.PIPE)
        sleep.assert_called_once_with(1)

    def test_persistent_404_is_bounded(self):
        with (
            patch(
                "scripts.physical.ppa_report.subprocess.check_output",
                side_effect=api_error("gh: Not Found (HTTP 404)"),
            ) as command,
            patch("scripts.physical.ppa_report.time.sleep") as sleep,
        ):
            with self.assertRaises(subprocess.CalledProcessError):
                read_run_status(REPO, RUN)
        self.assertEqual(command.call_count, 1 + len(RUN_STATUS_RETRY_DELAYS))
        self.assertEqual(
            [call.args[0] for call in sleep.call_args_list], list(RUN_STATUS_RETRY_DELAYS)
        )

    def test_non_404_and_invalid_json_are_not_retried(self):
        for outcome, error in (
            (api_error("gh: Forbidden (HTTP 403)"), subprocess.CalledProcessError),
            (api_error("gh: Internal Server Error (HTTP 500)"), subprocess.CalledProcessError),
            ("not JSON", json.JSONDecodeError),
        ):
            with (
                self.subTest(outcome=outcome),
                patch("scripts.physical.ppa_report.subprocess.check_output") as command,
                patch("scripts.physical.ppa_report.time.sleep") as sleep,
            ):
                if isinstance(outcome, Exception):
                    command.side_effect = outcome
                else:
                    command.return_value = outcome
                with self.assertRaises(error):
                    read_run_status(REPO, RUN)
                command.assert_called_once()
                sleep.assert_not_called()


class TestCandidateRunVisibility(unittest.TestCase):
    def setUp(self):
        # Exercise the actual dispatch, CLI wrapper, status read and provenance checks.
        # No candidate publication or real subprocess is required for this boundary.
        self.job = PhysicalAutomation.__new__(PhysicalAutomation)
        self.job.repo = Path("/test")
        self.job.manifest = self.job.repo / "design.toml"
        self.job.pins = self.job.repo / "pins.toml"
        self.job.published_path = "physical/candidates/test.v"
        self.job.c = SimpleNamespace(
            github_repo=REPO,
            branch=BRANCH,
            testbench_top="tb",
            success_marker="PASS",
        )
        self.job._sleep = Mock()
        self.calls = []
        self.errors = []
        self.payload = {
            "headSha": SHA,
            "headBranch": BRANCH,
            "status": "queued",
            "conclusion": "",
            "workflowName": GENERIC_WORKFLOW_TITLE,
            "url": URL,
        }

        def runner(args, **kwargs):
            self.calls.append(args)
            if args[:3] == ["gh", "workflow", "run"]:
                return cli_response(args, stdout=URL)
            self.assertEqual(args[:4], ["gh", "run", "view", str(RUN)])
            if self.errors:
                message = self.errors.pop(0)
                return cli_response(args, stderr=message, code=1)
            return cli_response(args, stdout=json.dumps(self.payload))

        self.job._runner = runner

    def test_dispatch_once_then_retry_same_run(self):
        self.errors = ["failed to get run: HTTP 404: Not Found"] * 2
        self.assertEqual(self.job._dispatch(SHA), RUN)
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(self.calls[0][:3], ["gh", "workflow", "run"])
        self.assertTrue(all(call == self.calls[1] for call in self.calls[1:]))
        self.assertEqual([call.args[0] for call in self.job._sleep.call_args_list], [1, 2])

    def test_persistent_404_never_redispatches(self):
        self.errors = ["failed to get run: HTTP 404: Not Found"] * 10
        with self.assertRaisesRegex(PhysicalAutomationError, "HTTP 404"):
            self.job._dispatch(SHA)
        self.assertEqual(len(self.calls), 2 + len(RUN_STATUS_RETRY_DELAYS))
        self.assertTrue(all(call == self.calls[1] for call in self.calls[1:]))
        self.assertEqual(self.job._sleep.call_count, len(RUN_STATUS_RETRY_DELAYS))

    def test_identity_mismatch_after_404_is_not_retried(self):
        for key, value, message in (
            ("headSha", "b" * 40, "provenance"),
            ("headBranch", "physical/other", "provenance"),
            ("workflowName", "Other workflow", "different workflow"),
            ("url", "https://github.com/test/other/actions/runs/1", "URL/repository"),
        ):
            with self.subTest(key=key):
                correct = self.payload[key]
                self.payload[key] = value
                self.errors = ["HTTP 404: Not Found"]
                self.calls.clear()
                self.job._sleep.reset_mock()
                with self.assertRaisesRegex(PhysicalAutomationError, message):
                    self.job._dispatch(SHA)
                self.assertEqual(len(self.calls), 3)
                self.job._sleep.assert_called_once_with(1)
                self.payload[key] = correct

    def test_other_cli_failure_does_not_retry(self):
        self.errors = ["failed to get run: HTTP 401: Unauthorized"]
        with self.assertRaisesRegex(PhysicalAutomationError, "HTTP 401"):
            self.job._dispatch(SHA)
        self.assertEqual(len(self.calls), 2)
        self.job._sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()
