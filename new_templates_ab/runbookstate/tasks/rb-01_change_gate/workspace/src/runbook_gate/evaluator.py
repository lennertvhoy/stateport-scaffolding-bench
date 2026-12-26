"""Starter change evaluator (incomplete — passes smoke tests only)."""

from __future__ import annotations

from datetime import datetime

from .models import ChangePlan, GateDecision, ServiceSpec
from .policy import is_in_freeze_window, is_placeholder_command, validate_override_receipt


def evaluate_change(
    service: ServiceSpec,
    change: ChangePlan,
    at: datetime | str,
    frozen_files: set[str] | None = None,
) -> GateDecision:
    violations: list[str] = []
    if is_placeholder_command(change.rollback):
        violations.append("MISSING_ROLLBACK")
    if is_placeholder_command(change.health_check):
        violations.append("MISSING_HEALTH_CHECK")
    if is_in_freeze_window(service, at):
        violations.extend(validate_override_receipt(change.override_receipt, at))
    return GateDecision(allowed=not violations, violations=tuple(sorted(set(violations))))
