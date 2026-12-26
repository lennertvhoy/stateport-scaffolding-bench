"""Starter quantitative claim verifier (incomplete — passes smoke tests only)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .models import ClaimSpec, ClaimVerificationReport, MetricLookupError


def resolve_metric_path(data: Any, metric_path: str) -> float:
    cur = data
    for key in metric_path.split("."):
        if isinstance(cur, dict) and key in cur:
            cur = cur[key]
        else:
            raise MetricLookupError(metric_path)
    return float(cur)


def verify_claims(claims: Sequence[ClaimSpec], root: Path) -> ClaimVerificationReport:
    checked = 0
    for claim in claims:
        checked += 1
        data = json.loads((root / claim.artifact_path).read_text(encoding="utf-8"))
        _ = resolve_metric_path(data, claim.metric_path)
    return ClaimVerificationReport(ok=True, checked=checked, issues=())
