"""Auditable, no-inference preflight for a private cloud vLLM endpoint.

The OpenAI-compatible /models endpoint establishes reachability and served ID;
it cannot prove the remote Docker image or HF weights. Those are operator pins.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

COMMIT = re.compile(r"^[0-9a-f]{40}$")
IMAGE = re.compile(r"^vllm/vllm-openai@sha256:[0-9a-f]{64}$")


class PreflightError(ValueError):
    """Cloud backend is missing an auditable configuration or model."""


def check_endpoint(
    *,
    base_url: str,
    model: str,
    image: str,
    hf_revision: str,
    key_env: str = "RTLOPT_LLM_API_KEY",
    timeout: float = 20,
) -> dict:
    parsed = urlsplit(base_url)
    if (
        parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or not parsed.hostname
        or parsed.scheme not in {"http", "https"}
        or (parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1"})
        or parsed.path.rstrip("/") != "/v1"
    ):
        raise PreflightError("Use HTTPS /v1 or an SSH-forwarded 127.0.0.1 /v1 endpoint")
    if not model or not IMAGE.fullmatch(image) or not COMMIT.fullmatch(hf_revision):
        raise PreflightError("Exact served model, image digest, and 40-char HF revision required")
    key = os.environ.get(key_env)
    if not key:
        raise PreflightError(f"Missing {key_env}; no key is stored in the report")
    req = Request(
        base_url.rstrip("/") + "/models",
        headers={"Authorization": f"Bearer {key}", "Accept": "application/json"},
        method="GET",
    )
    try:
        with urlopen(req, timeout=timeout) as response:
            obj = json.loads(response.read())
    except (OSError, ValueError) as exc:
        raise PreflightError("Cannot fetch valid model list from private vLLM endpoint") from exc
    ids = [item.get("id") for item in obj.get("data", []) if isinstance(item, dict)]
    if model not in ids:
        raise PreflightError(f"Served model {model!r} not present in /models")
    settings = {
        "backend": "vllm",
        "model_requested": model,
        "endpoint": base_url,
        "operator_pinned_image": image,
        "operator_pinned_huggingface_revision": hf_revision,
    }
    digest = hashlib.sha256(
        json.dumps(settings, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return {
        "schema_version": "1.0",
        "status": "MODEL_ENDPOINT_CONFIRMED",
        "settings": settings,
        "settings_sha256": digest,
        "limits": [
            "The /models endpoint does not attest image digest or HF model weights",
            "Pin and archive actual cloud deployment logs before research comparisons",
            "No Verilog was generated and no physical evaluation was run",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--hf-revision", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        record = check_endpoint(
            base_url=args.base_url,
            model=args.model,
            image=args.image,
            hf_revision=args.hf_revision,
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as f:
            json.dump(record, f, sort_keys=True, indent=2)
            f.write("\n")
    except (PreflightError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps({"status": record["status"], "settings_sha256": record["settings_sha256"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
