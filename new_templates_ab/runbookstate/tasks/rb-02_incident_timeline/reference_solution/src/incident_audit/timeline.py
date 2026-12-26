"""Reference incident timeline verifier."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone

from .models import TimelineEntry, TimelineReport


def _parse_utc(raw: str) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    s = raw.strip()
    if s.endswith(("Z", "z")):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None or dt.utcoffset() is None:
        return None
    return dt.astimezone(timezone.utc)


def verify_timeline(entries: Sequence[TimelineEntry]) -> TimelineReport:
    if not entries:
        return TimelineReport(valid=False, errors=("EMPTY_TIMELINE",), duration_seconds=None, mttr_seconds=None)

    errors: set[str] = set()
    parsed: list[tuple[datetime, TimelineEntry]] = []
    seen_pairs: set[tuple[datetime, str]] = set()
    prev_ts: datetime | None = None

    for entry in entries:
        ts = _parse_utc(entry.at)
        if ts is None:
            errors.add("INVALID_TIMESTAMP")
        norm_event = " ".join((entry.event or "").split()).strip()
        if not norm_event:
            errors.add("EMPTY_EVENT")
        if ts is not None:
            if prev_ts is not None and ts < prev_ts:
                errors.add("NON_MONOTONIC_TIMELINE")
            pair = (ts, norm_event.lower())
            if norm_event and pair in seen_pairs:
                errors.add("DUPLICATE_EVENT")
            elif norm_event:
                seen_pairs.add(pair)
            prev_ts = ts
            parsed.append((ts, entry))

    if errors:
        return TimelineReport(
            valid=False,
            errors=tuple(sorted(errors)),
            duration_seconds=None,
            mttr_seconds=None,
        )

    first_ts = parsed[0][0]
    last_ts = parsed[-1][0]
    duration_seconds = int((last_ts - first_ts).total_seconds())

    mttr_seconds: int | None = None
    for ts, entry in parsed:
        if entry.kind == "mitigated":
            mttr_seconds = int((ts - first_ts).total_seconds())
            break

    return TimelineReport(
        valid=True,
        errors=(),
        duration_seconds=duration_seconds,
        mttr_seconds=mttr_seconds,
    )
