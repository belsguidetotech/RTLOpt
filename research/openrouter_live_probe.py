"""One-shot, low-token REAL OpenRouter connectivity check for the pinned roles.

No candidate optimization or PPA is claimed. Never emit API keys or raw model
text. This runner is intended to execute only on an expressly approved GitHub
Actions request and never automatically on unrelated code pushes.
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from agents.inference.client import ChatSettings, InferenceError, OpenAICompatibleChat

REQUESTS = (
    {
        "role": "designer",
        "model": "anthropic/claude-sonnet-4.6",
        "provider": "amazon-bedrock/global",
        "seed": 11,
        "send_seed": False,
        "max_tokens": 256,
        "prompt": "Respond with one short sentence about using equivalence checks to validate RTL changes.",
    },
    {
        "role": "learner",
        "model": "z-ai/glm-5.3",
        "provider": "wafer/us",
        "seed": 11,
        "send_seed": True,
        "max_tokens": 1024,
        "prompt": "Respond with one short sentence about why timing and area can trade off in RTL optimization.",
    },
)


def probe(output: Path) -> dict:
    if not os.getenv("RTLOPT_LLM_API_KEY"):
        result = {
            "kind": "LIVE_API_CONNECTIVITY_NOT_PPA",
            "status": "BLOCKED_MISSING_GITHUB_OPENROUTER_SECRET",
            "model_calls": 0,
            "results": [],
        }
    else:
        results = []
        for req in REQUESTS:
            settings = ChatSettings(
                model=req["model"],
                base_url="https://openrouter.ai/api/v1",
                key_env="RTLOPT_LLM_API_KEY",
                openrouter_provider=req["provider"],
                seed=req["seed"],
                send_seed=req["send_seed"],
                temperature=0.0,
                timeout_seconds=90,
            )
            try:
                raw_text, finish, evidence = OpenAICompatibleChat(settings).generate(
                    system_prompt="Return a brief truthful plain-text answer.",
                    user_prompt=req["prompt"],
                    max_tokens=req["max_tokens"],
                )
                outcome = {
                    "role": req["role"],
                    "model": req["model"],
                    "provider_requested": req["provider"],
                    "model_returned": evidence["model_returned"],
                    "provider_actual": evidence["provider_actual"],
                    "finish_reason": finish,
                    "response_sha256": evidence["response_sha256"],
                    "response_characters": len(raw_text),
                    "seed_sent": evidence["seed_parameter_sent"],
                    "usage": evidence["usage"],
                    "status": "API_RESPONSE_RECEIVED",
                }
            except (InferenceError, ValueError) as exc:
                outcome = {
                    "role": req["role"],
                    "model": req["model"],
                    "provider_requested": req["provider"],
                    "status": "API_CALL_FAILED",
                    "error_type": type(exc).__name__,
                    "error_code": getattr(exc, "code", None),
                    # No untrusted response body or credentials are recorded.
                    "error_message": str(exc)[:200],
                }
            results.append(outcome)
        result = {
            "kind": "LIVE_API_CONNECTIVITY_NOT_PPA",
            "status": "BOTH_MODELS_RESPONDED"
            if all(x["status"] == "API_RESPONSE_RECEIVED" for x in results)
            else "PARTIAL_OR_FAILED",
            "model_calls": len(results),
            "models": [r["model"] for r in REQUESTS],
            "results": results,
        }
    result["created_at_utc"] = datetime.now(timezone.utc).isoformat()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, sort_keys=True, indent=2, allow_nan=False)
        handle.write("\n")
    print(json.dumps({"status": result["status"], "model_calls": result["model_calls"]}))
    return result


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    result = probe(args.output)
    return int(result["status"] != "BOTH_MODELS_RESPONDED")


if __name__ == "__main__":
    raise SystemExit(main())
