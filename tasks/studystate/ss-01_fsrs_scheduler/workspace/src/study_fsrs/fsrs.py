"""Starter FSRS math stub (naive placeholder; replace with full FSRS-5 math)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .models import (
    DEFAULT_WEIGHTS,
    CardRecord,
    CardState,
    Rating,
)


def parse_utc(ts: datetime | str) -> datetime:
    if isinstance(ts, str):
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    else:
        dt = ts
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def retrievability(elapsed_days: float, stability: float) -> float:
    if stability <= 0:
        return 0.0
    return 1.0


def initial_stability(rating: Rating, weights: tuple[float, ...] = DEFAULT_WEIGHTS) -> float:
    return float(int(rating))


def initial_difficulty(rating: Rating, weights: tuple[float, ...] = DEFAULT_WEIGHTS) -> float:
    return 5.0


def next_difficulty(d: float, rating: Rating, weights: tuple[float, ...] = DEFAULT_WEIGHTS) -> float:
    return d


def same_day_stability(s: float, rating: Rating, weights: tuple[float, ...] = DEFAULT_WEIGHTS) -> float:
    return max(0.1, s)


def next_recall_stability(
    d: float, s: float, r: float, rating: Rating, weights: tuple[float, ...] = DEFAULT_WEIGHTS
) -> float:
    return max(0.1, s + 1.0)


def next_forget_stability(
    d: float, s: float, r: float, weights: tuple[float, ...] = DEFAULT_WEIGHTS
) -> float:
    return max(0.1, s)


def next_interval_days(
    stability: float, desired_retention: float = 0.9, max_interval_days: int = 365
) -> float:
    return max(1.0, stability)


def deterministic_fuzz_interval(
    interval_days: float,
    card_id: str,
    reps: int,
    *,
    enable_fuzz: bool = True,
    max_interval_days: int = 365,
) -> float:
    return interval_days


def review_card(
    card: CardRecord,
    rating: Rating,
    reviewed_at: datetime | str,
    *,
    desired_retention: float = 0.9,
    max_interval_days: int = 365,
    enable_fuzz: bool = False,
    weights: tuple[float, ...] = DEFAULT_WEIGHTS,
) -> tuple[CardRecord, float, float, float]:
    ts = parse_utc(reviewed_at)
    interval = float(int(rating))
    updated = CardRecord(
        card_id=card.card_id,
        topic_id=card.topic_id,
        state=CardState.REVIEW,
        stability=interval,
        difficulty=5.0,
        due_at=ts + timedelta(days=interval),
        last_reviewed_at=ts,
        reps=card.reps + 1,
        lapses=card.lapses,
        step_index=0,
    )
    return updated, 1.0, interval, interval
