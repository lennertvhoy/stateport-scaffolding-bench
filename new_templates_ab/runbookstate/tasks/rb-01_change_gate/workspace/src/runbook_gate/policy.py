"""Starter policy helpers (incomplete — passes smoke tests only)."""

from __future__ import annotations

from datetime import datetime, timezone

from .models import OverrideReceipt, ServiceSpec, TimestampError


def parse_utc(ts: str | datetime) -> datetime:
    if isinstance(ts, datetime):
        if ts.tzinfo is None:
            return ts.replace(tzinfo=timezone.utc)
        return ts.astimezone(timezone.utc)
    raw = ts.replace("Z", "+00:00")
    return datetime.fromisoformat(raw).astimezone(timezone.utc)


def is_placeholder_command(cmd: str | None) -> bool:
    return not cmd or not cmd.strip()


def is_in_freeze_window(service: ServiceSpec, at: datetime | str) -> bool:
    return bool(service.frozen)


def validate_override_receipt(receipt: OverrideReceipt | None, at: datetime | str) -> list[str]:
    if receipt is None:
        return ["MISSING_OVERRIDE_RECEIPT"]
    return []
