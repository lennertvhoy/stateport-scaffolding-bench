"""Reference evaluator for runbook change-safety evaluation."""

from __future__ import annotations

from datetime import datetime

from .models import (
    HIGH_BLAST_RADII,
    VALID_BLAST_RADII,
    VALID_TIERS,
    ChangePlan,
    GateDecision,
    ServiceSpec,
)
from .policy import (
    _is_placeholder_text,
    is_in_freeze_window,
    is_placeholder_command,
    parse_utc,
    validate_override_receipt,
)


def _normalize_rel(path_str: str) -> str:
    norm = path_str.strip().replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    return norm


def evaluate_change(
    service: ServiceSpec,
    change: ChangePlan,
    at: datetime | str,
    frozen_files: set[str] | None = None,
) -> GateDecision:
    at_utc = parse_utc(at)
    violations: set[str] = set()

    if service.tier not in VALID_TIERS:
        violations.add("INVALID_SERVICE_TIER")
    if change.service_id != service.id:
        violations.add("SERVICE_MISMATCH")
    if change.blast_radius not in VALID_BLAST_RADII:
        violations.add("INVALID_BLAST_RADIUS")

    if _is_placeholder_text(change.approval_ref):
        violations.add("MISSING_APPROVAL_REF")
    if is_placeholder_command(change.pre_check):
        violations.add("MISSING_PRE_CHECK")
    if is_placeholder_command(change.health_check):
        violations.add("MISSING_HEALTH_CHECK")
    if is_placeholder_command(change.post_check):
        violations.add("MISSING_POST_CHECK")
    if is_placeholder_command(change.rollback):
        violations.add("MISSING_ROLLBACK")

    if is_in_freeze_window(service, at_utc):
        override_issues = validate_override_receipt(change.override_receipt, at_utc)
        if override_issues:
            violations.add("FREEZE_WINDOW_ACTIVE")
            violations.update(override_issues)

    is_high_risk = service.tier == "critical" or change.blast_radius in HIGH_BLAST_RADII
    if is_high_risk:
        if is_placeholder_command(change.backup_step):
            violations.add("CRITICAL_REQUIRES_BACKUP")
        if is_placeholder_command(change.canary_or_dry_run):
            violations.add("CRITICAL_REQUIRES_CANARY")

    if frozen_files:
        norm_frozen = {_normalize_rel(p) for p in frozen_files if p and p.strip()}
        for touched in change.touched_files:
            if _normalize_rel(touched) in norm_frozen:
                violations.add("FROZEN_FILE_TOUCHED")

    ordered = tuple(sorted(violations))
    return GateDecision(allowed=len(ordered) == 0, violations=ordered)
