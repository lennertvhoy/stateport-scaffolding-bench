"""Preregistration lock and artifact-bound quantitative claim verification package."""

from .locking import canonical_digest, verify_preregistration
from .models import ClaimSpec, ClaimVerificationReport, MetricLookupError, VerificationIssue
from .verifier import resolve_metric_path, verify_claims

__all__ = [
    "ClaimSpec",
    "ClaimVerificationReport",
    "MetricLookupError",
    "VerificationIssue",
    "canonical_digest",
    "resolve_metric_path",
    "verify_claims",
    "verify_preregistration",
]
