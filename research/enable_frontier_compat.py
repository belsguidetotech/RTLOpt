"""Fail-closed opt-in patch: omit unsupported seed for OpenRouter Designer calls.

Dry-run is default. --execute updates exactly three existing files only when
expected source anchors match. No network calls and no generation.
"""

from __future__ import annotations

import argparse
from pathlib import Path


def patch_text(name: str, text: str) -> str:
    completed = {
        "agents/inference/client.py": (
            "    send_seed: bool = True\n",
            'request_body["seed"] = self.settings.seed',
            "seed_parameter_sent",
        ),
        "agents/designer.py": ("        self.send_seed = send_seed\n", "send_seed=self.send_seed"),
        "agents/run_designer.py": (
            "RTLOPT_LLM_SEND_SEED",
            'send_seed=send_seed == "1"',
            'send_seed=kwargs["send_seed"]',
        ),
    }
    if name in completed and all(tag in text for tag in completed[name]):
        return text

    def replace_once(old: str, new: str) -> None:
        nonlocal text
        if text.count(old) != 1:
            raise ValueError(
                f"{name}: expected one source anchor, found {text.count(old)}: {old[:70]!r}"
            )
        text = text.replace(old, new, 1)

    if name == "agents/inference/client.py":
        replace_once(
            "    require_model_match: bool = True\n",
            "    require_model_match: bool = True\n    send_seed: bool = True\n",
        )
        replace_once(
            '            "seed": self.settings.seed,\n',
            "",
        )
        replace_once(
            "        if self.settings.openrouter_provider:\n",
            "        if self.settings.send_seed:\n"
            '            request_body["seed"] = self.settings.seed\n'
            "        if self.settings.openrouter_provider:\n",
        )
        replace_once(
            '            "max_tokens_requested": max_tokens,\n',
            '            "max_tokens_requested": max_tokens,\n'
            '            "seed_parameter_sent": self.settings.send_seed,\n',
        )
    elif name == "agents/designer.py":
        replace_once(
            "        api_timeout_seconds: float = 180,\n",
            "        api_timeout_seconds: float = 180,\n        send_seed: bool = True,\n",
        )
        replace_once(
            "        self.api_timeout_seconds = api_timeout_seconds\n",
            "        self.api_timeout_seconds = api_timeout_seconds\n"
            "        self.send_seed = send_seed\n",
        )
        replace_once(
            "                        seed=self.seed,\n"
            "                        timeout_seconds=self.api_timeout_seconds,\n",
            "                        seed=self.seed,\n"
            "                        timeout_seconds=self.api_timeout_seconds,\n"
            "                        send_seed=self.send_seed,\n",
        )
    elif name == "agents/run_designer.py":
        replace_once(
            '    if provider == "openai_compatible":\n'
            '        endpoint = os.environ.get("RTLOPT_LLM_BASE_URL")\n',
            '    if provider == "openai_compatible":\n'
            '        send_seed = os.environ.get("RTLOPT_LLM_SEND_SEED", "1")\n'
            '        if send_seed not in {"0", "1"}:\n'
            '            raise ValueError("RTLOPT_LLM_SEND_SEED must be 0 or 1")\n'
            '        endpoint = os.environ.get("RTLOPT_LLM_BASE_URL")\n',
        )
        replace_once(
            '            api_timeout_seconds=float(os.environ.get("RTLOPT_LLM_TIMEOUT", "180")),\n',
            '            api_timeout_seconds=float(os.environ.get("RTLOPT_LLM_TIMEOUT", "180")),\n'
            '            send_seed=send_seed == "1",\n',
        )
        replace_once(
            '            timeout_seconds=kwargs["api_timeout_seconds"],\n',
            '            timeout_seconds=kwargs["api_timeout_seconds"],\n'
            '            send_seed=kwargs["send_seed"],\n',
        )
    else:
        raise ValueError(f"Unrecognized source file: {name}")
    return text


def plan(repo: Path, *, execute: bool = False) -> list[str]:
    changes: dict[Path, str] = {}
    for name in ("agents/inference/client.py", "agents/designer.py", "agents/run_designer.py"):
        path = repo / name
        original = path.read_text(encoding="utf-8")
        updated = patch_text(name, original)
        if updated != original:
            changes[path] = updated
    # Preflight *all* source files before making any changes.
    if execute:
        for path, value in changes.items():
            path.write_text(value, encoding="utf-8")
    return [str(path.relative_to(repo)) for path in changes]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    updated = plan(args.repo.resolve(strict=True), execute=args.execute)
    print("Updated" if args.execute else "Ready to update", updated)
    print("No inference or EDA was executed.")


if __name__ == "__main__":
    main()
