"""Fail-closed source freshness TTL evaluation with strict UTC enforcement."""

from __future__ import annotations

from datetime import datetime, timezone

from .models import FreshnessError, FreshnessStatus, FreshnessVerdict, SourceRecord


def parse_utc(ts: datetime | str) -> datetime:
    if isinstance(ts, str):
        raw = ts.strip()
        if not raw:
            raise FreshnessError("Empty timestamp string")
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError as exc:
            raise FreshnessError(f"Invalid ISO-8601 timestamp: {ts!r}") from exc
    elif isinstance(ts, datetime):
        dt = ts
    else:
        raise FreshnessError(f"Unsupported timestamp type: {type(ts).__name__}")

    if dt.tzinfo is None or dt.utcoffset() is None:
        raise FreshnessError(f"Naive timestamp is forbidden (UTC tzinfo required): {ts!r}")
    return dt.astimezone(timezone.utc)


def evaluate_source(
    source_id: str,
    sources: dict[str, SourceRecord],
    now: datetime | str,
) -> FreshnessVerdict:
    now_utc = parse_utc(now)

    if source_id not in sources:
        return FreshnessVerdict(
            source_id=source_id,
            status=FreshnessStatus.MISSING,
            age_days=None,
            ttl_days=None,
            reason=f"Source {source_id!r} is missing from source registry",
        )

    rec = sources[source_id]
    if isinstance(rec.ttl_days, bool) or not isinstance(rec.ttl_days, int) or rec.ttl_days <= 0:
        raise FreshnessError(f"Source {source_id!r} has invalid ttl_days={rec.ttl_days!r} (must be > 0)")

    if not rec.verified or rec.verified_at is None:
        return FreshnessVerdict(
            source_id=source_id,
            status=FreshnessStatus.UNVERIFIED,
            age_days=None,
            ttl_days=rec.ttl_days,
            reason=f"Source {source_id!r} has not been verified",
        )

    verified_utc = parse_utc(rec.verified_at)
    age_days = (now_utc - verified_utc).total_seconds() / 86400.0
    if age_days < 0.0:
        return FreshnessVerdict(
            source_id=source_id,
            status=FreshnessStatus.UNVERIFIED,
            age_days=age_days,
            ttl_days=rec.ttl_days,
            reason=f"Source {source_id!r} verified_at is in the future relative to evaluation clock",
        )

    if age_days > float(rec.ttl_days):
        return FreshnessVerdict(
            source_id=source_id,
            status=FreshnessStatus.STALE,
            age_days=age_days,
            ttl_days=rec.ttl_days,
            reason=f"Source {source_id!r} expired ({age_days:.2f}d > ttl {rec.ttl_days}d)",
        )

    return FreshnessVerdict(
        source_id=source_id,
        status=FreshnessStatus.FRESH,
        age_days=age_days,
        ttl_days=rec.ttl_days,
        reason=f"Source {source_id!r} is fresh ({age_days:.2f}d <= ttl {rec.ttl_days}d)",
    )


def evaluate_sources(
    source_ids: list[str],
    sources: dict[str, SourceRecord],
    now: datetime | str,
) -> tuple[bool, dict[str, FreshnessVerdict]]:
    now_utc = parse_utc(now)
    unique_ids = sorted(set(source_ids))
    if not unique_ids:
        return False, {}
    verdicts = {sid: evaluate_source(sid, sources, now_utc) for sid in unique_ids}
    all_fresh = all(v.status == FreshnessStatus.FRESH for v in verdicts.values())
    return all_fresh, verdicts
