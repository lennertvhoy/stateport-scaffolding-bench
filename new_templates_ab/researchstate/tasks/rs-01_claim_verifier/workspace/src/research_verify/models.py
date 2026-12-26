"""Data models and exceptions for ResearchState claim and lock verification."""

from __future__ import annotations

from dataclasses import dataclass


class MetricLookupError(KeyError):
    """Raised when a metric dot-path cannot resolve to a finite numeric value."""


@dataclass(frozen=True)
class ClaimSpec:
    id: str
    artifact_path: str
    artifact_sha256: str
    metric_path: str
    expected_value: float
    tolerance: float
    n: int | None
    ci_low: float | None
    ci_high: float | None


@dataclass(frozen=True)
class VerificationIssue:
    code: str
    subject: str
    message: str


@dataclass(frozen=True)
class ClaimVerificationReport:
    ok: bool
    checked: int
    issues: tuple[VerificationIssue, ...]
