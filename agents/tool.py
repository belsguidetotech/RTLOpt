from pathlib import Path
from typing import Protocol

from agents.schemas import VerificationResult


class VerificationBackend(Protocol):
    """Interface for deterministic RTL verification backends."""

    def compile(
        self,
        candidate_path: Path,
    ) -> VerificationResult:
        pass

    def simulate(
        self,
        candidate_path: Path,
    ) -> VerificationResult:
        pass

    def formal_equivalence(
        self,
        reference_path: Path,
        candidate_path: Path,
    ) -> VerificationResult:
        pass
