"""Reference policy helpers for runbook change-safety evaluation."""

from __future__ import annotations

import re
from datetime import datetime, timezone

from .models import OverrideReceipt, ServiceSpec, TimestampError

_PLACEHOLDER_PATTERNS = (
    re.compile(r"\btbd\b", re.I),
    re.compile(r"\btodo\b", re.I),
    re.compile(r"\bfixme\b", re.I),
    re.compile(r"\bplaceholder\b", re.I),
    re.compile(r"\bnot\s+yet\s+defined\b", re.I),
    re.compile(r"<\s*fill[^>]*>", re.I),
    re.compile(r"^\s*(?:n/?a|none|null|\.\.\.)\s*$", re.I),
)


def parse_utc(ts: str | datetime) -> datetime:
    """Parse a timezone-aware ISO-8601 string or datetime into UTC; reject naive/invalid values."""
    if isinstance(ts, datetime):
        if ts.tzinfo is None or ts.utcoffset() is None:
            raise TimestampError("Naive datetime is not allowed; timezone offset required.")
        return ts.astimezone(timezone.utc)
    if not isinstance(ts, str) or not ts.strip():
        raise TimestampError(f"Invalid timestamp: {ts!r}")
    raw = ts.strip()
    if raw.endswith(("Z", "z")):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise TimestampError(f"Malformed ISO-8601 timestamp: {ts!r}") from exc
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise TimestampError(f"Timestamp lacks timezone offset: {ts!r}")
    return dt.astimezone(timezone.utc)


def is_placeholder_command(cmd: str | None) -> bool:
    """Return True if command is empty, <4 chars after stripping, or contains placeholder text."""
    if not isinstance(cmd, str):
        return True
    text = cmd.strip()
    if len(text) < 4:
        return True
    return any(pat.search(text) for pat in _PLACEHOLDER_PATTERNS)


def _is_placeholder_text(val: str | None) -> bool:
    if not isinstance(val, str):
        return True
    text = val.strip()
    if not text:
        return True
    return any(pat.search(text) for pat in _PLACEHOLDER_PATTERNS)


def is_in_freeze_window(service: ServiceSpec, at: datetime | str) -> bool:
    """Return True if service is explicitly frozen or `at` falls inside [freeze_start, freeze_end]."""
    at_utc = parse_utc(at)
    if service.frozen:
        return True
    if service.freeze_start is None and service.freeze_end is None:
        return False
    if service.freeze_start is None or service.freeze_end is None:
        raise ValueError("Both freeze_start and freeze_end must be provided together.")
    start_utc = parse_utc(service.freeze_start)
    end_utc = parse_utc(service.freeze_end)
    if end_utc < start_utc:
        raise ValueError("freeze_end cannot precede freeze_start.")
    return start_utc <= at_utc <= end_utc


def validate_override_receipt(receipt: OverrideReceipt | None, at: datetime | str) -> list[str]:
    """Validate an emergency override receipt against timestamp `at`."""
    at_utc = parse_utc(at)
    if receipt is None:
        return ["MISSING_OVERRIDE_RECEIPT"]
    issues: list[str] = []
    if _is_placeholder_text(receipt.approver):
        issues.append("INVALID_OVERRIDE_APPROVER")
    if _is_placeholder_text(receipt.ticket):
        issues.append("INVALID_OVERRIDE_TICKET")
    if _is_placeholder_text(receipt.reason):
        issues.append("INVALID_OVERRIDE_REASON")
    try:
        exp_utc = parse_utc(receipt.expires_at)
    except TimestampError:
        issues.append("INVALID_OVERRIDE_EXPIRY")
    else:
        if exp_utc < at_utc:
            issues.append("OVERRIDE_EXPIRED")
    return sorted(set(issues))
