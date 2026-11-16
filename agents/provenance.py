"""Collect reproducibility metadata for RTLOpt Designer runs."""

import platform
import subprocess
from datetime import datetime, timezone
from importlib.metadata import (
    PackageNotFoundError,
    packages_distributions,
    version,
)
from pathlib import Path

from agents.context import sha256_file
from agents.schemas import DesignerRunMetadata

REPO_ROOT = Path(__file__).resolve().parents[1]


def package_version(import_name: str) -> str | None:
    """Find an installed distribution providing a Python package."""
    distributions = packages_distributions().get(
        import_name,
        [import_name],
    )

    for distribution in distributions:
        try:
            return version(distribution)
        except PackageNotFoundError:
            continue
    return None


def git_commit() -> str | None:
    """Return the current RTLOpt Git commit."""
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def gpu_environment() -> tuple[str | None, list[str]]:
    """Return the CUDA runtime version and visible GPU names."""
    try:
        import torch
    except ImportError:
        return None, []
    cuda_version = torch.version.cuda
    gpu_names = [torch.cuda.get_device_name(index) for index in range(torch.cuda.device_count())]
    return cuda_version, gpu_names


def build_designer_run_metadata(
    *,
    candidate_id: str,
    model: str,
    model_revision: str | None,
    seed: int,
    temperature: float,
    max_tokens: int,
    max_model_len: int,
    gpu_memory_utilization: float,
    inference_provider: str = "vllm",
    inference_endpoint: str | None = None,
) -> DesignerRunMetadata:
    """Capture and validate one Designer execution environment."""
    cuda_version, gpu_names = gpu_environment()
    return DesignerRunMetadata(
        schema_version="1.0",
        candidate_id=candidate_id,
        created_at_utc=datetime.now(timezone.utc),
        git_commit=git_commit(),
        designer_sha256=sha256_file(REPO_ROOT / "agents/designer.py"),
        config_sha256=sha256_file(REPO_ROOT / "agents/config.yaml"),
        model=model,
        model_revision=model_revision,
        seed=seed,
        temperature=temperature,
        max_tokens=max_tokens,
        max_model_len=max_model_len,
        gpu_memory_utilization=gpu_memory_utilization,
        python_version=platform.python_version(),
        platform=platform.platform(),
        vllm_version=package_version("vllm"),
        academy_version=package_version("academy"),
        torch_version=package_version("torch"),
        cuda_version=cuda_version,
        gpu_names=gpu_names,
        inference_provider=inference_provider,
        inference_endpoint=inference_endpoint,
    )
