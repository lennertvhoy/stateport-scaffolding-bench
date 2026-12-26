"""Deterministic FSRS-5 memory model, interval clamping, and SHA-256 fuzzing."""

from __future__ import annotations

import hashlib
import math
from datetime import datetime, timedelta, timezone

from .models import (
    DEFAULT_WEIGHTS,
    FSRS_DECAY,
    FSRS_FACTOR,
    CardRecord,
    CardState,
    InvalidRatingError,
    Rating,
    TimestampError,
)


def parse_utc(ts: datetime | str) -> datetime:
    if isinstance(ts, str):
        raw = ts.strip()
        if not raw:
            raise TimestampError("Empty timestamp string")
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError as exc:
            raise TimestampError(f"Invalid ISO-8601 timestamp: {ts!r}") from exc
    elif isinstance(ts, datetime):
        dt = ts
    else:
        raise TimestampError(f"Unsupported timestamp type: {type(ts).__name__}")

    if dt.tzinfo is None or dt.utcoffset() is None:
        raise TimestampError(f"Naive timestamp is forbidden (UTC tzinfo required): {ts!r}")
    return dt.astimezone(timezone.utc)


def _validate_rating(rating: Rating | int) -> Rating:
    if isinstance(rating, bool):
        raise InvalidRatingError(f"Invalid rating: {rating!r}")
    if isinstance(rating, Rating):
        return rating
    try:
        return Rating(rating)
    except ValueError as exc:
        raise InvalidRatingError(f"Invalid rating: {rating!r}") from exc


def retrievability(elapsed_days: float, stability: float) -> float:
    if stability <= 0.0:
        return 0.0
    if elapsed_days <= 0.0:
        return 1.0
    return (1.0 + FSRS_FACTOR * (elapsed_days / stability)) ** FSRS_DECAY


def initial_stability(rating: Rating, weights: tuple[float, ...] = DEFAULT_WEIGHTS) -> float:
    r = _validate_rating(rating)
    return max(0.1, float(weights[int(r) - 1]))


def initial_difficulty(rating: Rating, weights: tuple[float, ...] = DEFAULT_WEIGHTS) -> float:
    r = _validate_rating(rating)
    d0 = weights[4] - math.exp(weights[5] * (int(r) - 1)) + 1.0
    return min(10.0, max(1.0, d0))


def next_difficulty(d: float, rating: Rating, weights: tuple[float, ...] = DEFAULT_WEIGHTS) -> float:
    r = _validate_rating(rating)
    delta_d = -weights[6] * (int(r) - 3)
    d_next = d + delta_d * ((10.0 - d) / 9.0)
    d_easy = initial_difficulty(Rating.EASY, weights)
    d_rev = weights[7] * d_easy + (1.0 - weights[7]) * d_next
    return min(10.0, max(1.0, d_rev))


def same_day_stability(s: float, rating: Rating, weights: tuple[float, ...] = DEFAULT_WEIGHTS) -> float:
    r = _validate_rating(rating)
    return max(0.1, s * math.exp(weights[17] * (int(r) - 3 + weights[18])))


def next_recall_stability(
    d: float, s: float, r: float, rating: Rating, weights: tuple[float, ...] = DEFAULT_WEIGHTS
) -> float:
    rat = _validate_rating(rating)
    hard_penalty = weights[15] if rat == Rating.HARD else 1.0
    easy_bonus = weights[16] if rat == Rating.EASY else 1.0
    factor = (
        math.exp(weights[8])
        * (11.0 - d)
        * (s ** (-weights[9]))
        * (math.exp(weights[10] * (1.0 - r)) - 1.0)
        * hard_penalty
        * easy_bonus
    )
    return max(0.1, s * (1.0 + factor))


def next_forget_stability(
    d: float, s: float, r: float, weights: tuple[float, ...] = DEFAULT_WEIGHTS
) -> float:
    s_fail = (
        weights[11]
        * (d ** (-weights[12]))
        * (((s + 1.0) ** weights[13]) - 1.0)
        * math.exp(weights[14] * (1.0 - r))
    )
    return min(max(0.1, s), max(0.1, s_fail))


def next_interval_days(
    stability: float, desired_retention: float = 0.9, max_interval_days: int = 365
) -> float:
    if not (0.0 < desired_retention < 1.0):
        raise ValueError(f"desired_retention must be in (0, 1), got {desired_retention}")
    if max_interval_days < 1:
        raise ValueError(f"max_interval_days must be >= 1, got {max_interval_days}")
    raw = (stability / FSRS_FACTOR) * ((desired_retention ** (1.0 / FSRS_DECAY)) - 1.0)
    return min(float(max_interval_days), max(1.0, raw))


def deterministic_fuzz_interval(
    interval_days: float,
    card_id: str,
    reps: int,
    *,
    enable_fuzz: bool = True,
    max_interval_days: int = 365,
) -> float:
    if not enable_fuzz or interval_days < 2.5:
        return round(interval_days, 4)
    digest = hashlib.sha256(f"{card_id}:{reps}".encode("utf-8")).digest()
    unit = int.from_bytes(digest[:8], "big") / float((1 << 64) - 1)
    u = unit * 2.0 - 1.0  # [-1.0, 1.0]
    delta = 0.05 * interval_days
    fuzzed = interval_days + u * delta
    clamped = min(float(max_interval_days), max(1.0, fuzzed))
    return round(clamped, 4)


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
    rat = _validate_rating(rating)
    ts = parse_utc(reviewed_at)

    if card.last_reviewed_at is not None:
        prev_ts = parse_utc(card.last_reviewed_at)
        if ts < prev_ts:
            raise TimestampError(
                f"Non-monotonic review timestamp for {card.card_id}: {ts.isoformat()} < {prev_ts.isoformat()}"
            )
    else:
        prev_ts = None

    next_reps = card.reps + 1
    lapses = card.lapses
    step_index = 0

    if card.state == CardState.NEW:
        s = initial_stability(rat, weights)
        d = initial_difficulty(rat, weights)
        r = 1.0
        if rat == Rating.AGAIN:
            state = CardState.LEARNING
            step_index = 0
            raw_interval = 10.0 / 1440.0
            fuzzed_interval = raw_interval
        elif rat == Rating.HARD:
            state = CardState.LEARNING
            step_index = 1
            raw_interval = 0.5
            fuzzed_interval = 0.5
        else:
            state = CardState.REVIEW
            raw_interval = next_interval_days(s, desired_retention, max_interval_days)
            fuzzed_interval = deterministic_fuzz_interval(
                raw_interval,
                card.card_id,
                next_reps,
                enable_fuzz=enable_fuzz,
                max_interval_days=max_interval_days,
            )
    elif card.state in (CardState.LEARNING, CardState.RELEARNING):
        assert prev_ts is not None
        elapsed_days = max(0.0, (ts - prev_ts).total_seconds() / 86400.0)
        r = retrievability(elapsed_days, card.stability)
        d = next_difficulty(card.difficulty, rat, weights)
        if elapsed_days < 1.0:
            s = same_day_stability(card.stability, rat, weights)
        elif rat == Rating.AGAIN:
            s = next_forget_stability(card.difficulty, card.stability, r, weights)
        else:
            s = next_recall_stability(card.difficulty, card.stability, r, rat, weights)

        if rat == Rating.AGAIN:
            state = card.state
            step_index = 0
            raw_interval = 10.0 / 1440.0
            fuzzed_interval = raw_interval
        elif rat == Rating.HARD:
            state = card.state
            step_index = card.step_index + 1
            raw_interval = 0.5
            fuzzed_interval = 0.5
        else:
            state = CardState.REVIEW
            step_index = 0
            raw_interval = next_interval_days(s, desired_retention, max_interval_days)
            fuzzed_interval = deterministic_fuzz_interval(
                raw_interval,
                card.card_id,
                next_reps,
                enable_fuzz=enable_fuzz,
                max_interval_days=max_interval_days,
            )
    else:
        # CardState.REVIEW
        assert prev_ts is not None
        elapsed_days = max(0.0, (ts - prev_ts).total_seconds() / 86400.0)
        r = retrievability(elapsed_days, card.stability)
        d = next_difficulty(card.difficulty, rat, weights)
        if rat == Rating.AGAIN:
            state = CardState.RELEARNING
            lapses = card.lapses + 1
            step_index = 0
            if elapsed_days < 1.0:
                s = min(card.stability, same_day_stability(card.stability, rat, weights))
            else:
                s = next_forget_stability(card.difficulty, card.stability, r, weights)
            raw_interval = 10.0 / 1440.0
            fuzzed_interval = raw_interval
        else:
            state = CardState.REVIEW
            step_index = 0
            if elapsed_days < 1.0:
                s = same_day_stability(card.stability, rat, weights)
            else:
                s = next_recall_stability(card.difficulty, card.stability, r, rat, weights)
            raw_interval = next_interval_days(s, desired_retention, max_interval_days)
            fuzzed_interval = deterministic_fuzz_interval(
                raw_interval,
                card.card_id,
                next_reps,
                enable_fuzz=enable_fuzz,
                max_interval_days=max_interval_days,
            )

    next_due = ts + timedelta(days=fuzzed_interval)
    updated = CardRecord(
        card_id=card.card_id,
        topic_id=card.topic_id,
        state=state,
        stability=s,
        difficulty=d,
        due_at=next_due,
        last_reviewed_at=ts,
        reps=next_reps,
        lapses=lapses,
        step_index=step_index,
    )
    return updated, r, raw_interval, fuzzed_interval
