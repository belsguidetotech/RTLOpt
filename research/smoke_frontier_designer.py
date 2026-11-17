"""One inexpensive, explicit opt-in OpenRouter Designer connectivity smoke test.

This does not send RTL, execute any EDA, change a campaign, or dispatch GitHub.
It is not a benchmark correctness test.
"""

from __future__ import annotations

import argparse
import json
import os


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--max-tokens", type=int, default=64)
    args = parser.parse_args()
    model = os.environ.get("RTLOPT_LLM_MODEL", "")
    provider = os.environ.get("RTLOPT_OPENROUTER_PROVIDER", "")
    endpoint = os.environ.get("RTLOPT_LLM_BASE_URL", "")
    if not model or not provider or not endpoint:
        parser.error("Set RTLOPT_LLM_MODEL, RTLOPT_OPENROUTER_PROVIDER, RTLOPT_LLM_BASE_URL")
    if args.max_tokens < 16 or args.max_tokens > 512:
        parser.error("Smoke test max tokens must be 16..512")
    print(f"Model: {model}, provider tag: {provider}")
    if not args.execute:
        print("CONFIG_ONLY: no model inference, RTL generation or EDA")
        return
    from agents.inference.client import ChatSettings, OpenAICompatibleChat

    settings = ChatSettings(
        model=model,
        base_url=endpoint,
        openrouter_provider=provider,
        key_env="RTLOPT_LLM_API_KEY",
        temperature=0.0,
        seed=11,
        send_seed=False,
        timeout_seconds=180,
    )
    output, finish, receipt = OpenAICompatibleChat(settings).generate(
        system_prompt="You are testing an API connection. Answer in a single short word.",
        user_prompt="Reply with the word READY.",
        max_tokens=args.max_tokens,
    )
    print(
        json.dumps(
            {
                "model_returned": receipt["model_returned"],
                "provider_actual": receipt.get("provider_actual"),
                "finish_reason": finish,
                "usage": receipt.get("usage"),
                "seed_parameter_sent": receipt["seed_parameter_sent"],
                "output_nonempty": bool(output),
            },
            indent=2,
        )
    )
    print("SMOKE_PASS: model returned nonempty text; no RTL or EDA attempted")


if __name__ == "__main__":
    main()
