"""No-network qualification of explicit hosted temperature omission."""

import os
import unittest
from unittest.mock import Mock, patch

from agents.inference.client import ChatSettings, InferenceError, OpenAICompatibleChat
from agents.run_designer import load_designer_kwargs, load_learner_kwargs
from scripts.benchmark.ablation_audit import validate_temperature_events


class TemperatureTests(unittest.TestCase):
    def settings(self, **kwargs):
        return ChatSettings(
            model="test/model",
            base_url="https://openrouter.ai/api/v1",
            openrouter_provider="test-provider",
            **kwargs,
        )

    def request(self, **kwargs):
        session = Mock()
        response = session.post.return_value
        response.status_code = 200
        response.json.return_value = {
            "model": "test/model",
            "provider": "test-provider",
            "choices": [{"message": {"content": "READY"}, "finish_reason": "stop"}],
            "usage": {"total_tokens": 10, "cost": 0.01},
        }
        with patch.dict(os.environ, {"RTLOPT_LLM_API_KEY": "offline-test-key"}, clear=True):
            _, _, event = OpenAICompatibleChat(self.settings(**kwargs), session=session).generate(
                system_prompt="test", user_prompt="test", max_tokens=32
            )
        return session.post.call_args.kwargs["json"], event

    def test_legacy_temperature_sent(self):
        payload, event = self.request(temperature=0.25)
        self.assertEqual(payload["temperature"], 0.25)
        self.assertIs(event["temperature_parameter_sent"], True)
        self.assertEqual(event["temperature_requested"], 0.25)
        self.assertIn("seed", payload)

    def test_omit_temperature_and_seed_preserve_pinned_route(self):
        payload, event = self.request(temperature=0.25, send_temperature=False, send_seed=False)
        self.assertNotIn("temperature", payload)
        self.assertNotIn("seed", payload)
        self.assertIs(event["temperature_parameter_sent"], False)
        self.assertIsNone(event["temperature_requested"])
        self.assertEqual(
            payload["provider"],
            {
                "only": ["test-provider"],
                "allow_fallbacks": False,
                "require_parameters": True,
                "data_collection": "deny",
            },
        )
        self.assertEqual(event["cost_usd"], 0.01)

    def test_omission_receipt_on_http_error(self):
        session = Mock()
        session.post.return_value.status_code = 404
        session.post.return_value.headers = {}
        with patch.dict(os.environ, {"RTLOPT_LLM_API_KEY": "offline-test-key"}, clear=True):
            with self.assertRaises(InferenceError) as ctx:
                client = OpenAICompatibleChat(
                    self.settings(send_temperature=False), session=session
                )
                client.generate(system_prompt="test", user_prompt="test", max_tokens=32)
        self.assertIs(ctx.exception.event["temperature_parameter_sent"], False)
        self.assertIsNone(ctx.exception.event["temperature_requested"])
        self.assertEqual(session.post.call_count, 1)

    def test_invalid_flag(self):
        with self.assertRaises(ValueError):
            self.settings(send_temperature="0")

    def test_loader_inheritance_and_override(self):
        with patch.dict(os.environ, {"RTLOPT_LLM_SEND_TEMPERATURE": "0"}, clear=True):
            designer = load_designer_kwargs()
            self.assertIs(designer["send_temperature"], False)
            self.assertIs(load_learner_kwargs(designer)["send_temperature"], False)
            os.environ["RTLOPT_LEARNER_SEND_TEMPERATURE"] = "1"
            self.assertIs(load_learner_kwargs(designer)["send_temperature"], True)

    def test_loader_preserves_legacy_defaults(self):
        with patch.dict(os.environ, {}, clear=True):
            designer = load_designer_kwargs()
            self.assertIs(designer["send_temperature"], True)
            self.assertIs(load_learner_kwargs(designer)["send_temperature"], True)

    def test_invalid_configuration(self):
        with patch.dict(os.environ, {"RTLOPT_LLM_SEND_TEMPERATURE": "false"}, clear=True):
            with self.assertRaises(ValueError):
                load_designer_kwargs()
        with patch.dict(os.environ, {"RTLOPT_LEARNER_SEND_TEMPERATURE": "false"}, clear=True):
            with self.assertRaises(ValueError):
                load_learner_kwargs(load_designer_kwargs())
        with patch.dict(
            os.environ,
            {"RTLOPT_DESIGNER_PROVIDER": "vllm", "RTLOPT_LLM_SEND_TEMPERATURE": "0"},
            clear=True,
        ):
            with self.assertRaises(ValueError):
                load_designer_kwargs()

    def test_audit_rejects_changed_or_missing_parameter(self):
        model = {"send_temperature": False, "temperature": 0.25}
        valid = {"temperature_parameter_sent": False, "temperature_requested": None}
        validate_temperature_events([valid, valid], model)
        for bad in (
            {},
            {"temperature_parameter_sent": False},
            {"temperature_parameter_sent": True, "temperature_requested": 0.25},
            {"temperature_parameter_sent": False, "temperature_requested": 0.25},
        ):
            with self.assertRaises(ValueError):
                validate_temperature_events([valid, bad], model)
        validate_temperature_events([{}], {"temperature": 0.25})  # historical F16

    def test_audit_checks_explicit_numeric_temperature(self):
        model = {"send_temperature": True, "temperature": 0.25}
        validate_temperature_events(
            [{"temperature_parameter_sent": True, "temperature_requested": 0.25}], model
        )
        with self.assertRaises(ValueError):
            validate_temperature_events(
                [{"temperature_parameter_sent": True, "temperature_requested": 0.5}], model
            )


if __name__ == "__main__":
    unittest.main()
