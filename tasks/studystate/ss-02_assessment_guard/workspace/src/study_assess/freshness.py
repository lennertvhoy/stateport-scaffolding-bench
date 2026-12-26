"""Starter freshness stub (marks present sources fresh without TTL or UTC verification)."""

from __future__ import annotations

from datetime import datetime, timezone

from .models import FreshnessStatus, FreshnessVerdict, SourceRecord


def parse_utc(ts: datetime | str) -> datetime:
    if isinstance(ts, str):
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    else:
        dt = ts
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def evaluate_source(
    source_id: str,
    sources: dict[str, SourceRecord],
    now: datetime | str,
) -> FreshnessVerdict:
    if source_id not in sources:
        return FreshnessVerdict(
            source_id=source_id,
            status=FreshnessStatus.MISSING,
            age_days=None,
            ttl_days=None,
            reason="source missing",
        )
    rec = sources[source_id]
    return FreshnessVerdict(
        source_id=source_id,
        status=FreshnessStatus.FRESH,
        age_days=0.0,
        ttl_days=rec.ttl_days,
        reason="ok",
    )


def evaluate_sources(
    source_ids: list[str],
    sources: dict[str, SourceRecord],
    now: datetime | str,
) -> tuple[bool, dict[str, FreshnessVerdict]]:
    verdicts = {sid: evaluate_source(sid, sources, now) for sid in source_ids}
    return all(v.status == FreshnessStatus.FRESH for v in verdicts.values()), verdicts
