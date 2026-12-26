"""Starter incident timeline verifier (incomplete — passes smoke tests only)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from .models import TimelineEntry, TimelineReport


def verify_timeline(entries: Sequence[TimelineEntry]) -> TimelineReport:
    if not entries:
        return TimelineReport(valid=False, errors=("EMPTY_TIMELINE",), duration_seconds=None, mttr_seconds=None)
    times = [datetime.fromisoformat(e.at.replace("Z", "+00:00")) for e in entries]
    duration = int((times[-1] - times[0]).total_seconds())
    return TimelineReport(valid=True, errors=(), duration_seconds=duration, mttr_seconds=duration)
