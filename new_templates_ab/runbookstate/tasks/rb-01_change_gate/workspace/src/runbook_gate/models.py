"""Data models and exceptions for runbook change-safety evaluation."""

from __future__ import annotations

from dataclasses import dataclass, field


class TimestampError(ValueError):
    """Raised when a timestamp is naive, malformed, or not timezone-aware."""


VALID_TIERS = frozenset({"critical", "standard", "dev"})
VALID_BLAST_RADII = frozenset({"single_host", "service", "region", "global"})
HIGH_BLAST_RADII = frozenset({"region", "global"})


@dataclass(frozen=True)
class OverrideReceipt:
    approver: str
    ticket: str
    reason: str
    expires_at: str


@dataclass(frozen=True)
class ServiceSpec:
    id: str
    tier: str
    frozen: bool = False
    freeze_start: str | None = None
    freeze_end: str | None = None


@dataclass(frozen=True)
class ChangePlan:
    id: str
    service_id: str
    blast_radius: str
    approval_ref: str
    pre_check: str
    health_check: str
    post_check: str
    rollback: str
    backup_step: str | None = None
    canary_or_dry_run: str | None = None
    touched_files: tuple[str, ...] = field(default_factory=tuple)
    override_receipt: OverrideReceipt | None = None


@dataclass(frozen=True)
class GateDecision:
    allowed: bool
    violations: tuple[str, ...]
