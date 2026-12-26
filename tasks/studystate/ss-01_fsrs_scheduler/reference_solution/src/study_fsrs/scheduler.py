"""StudyScheduler: deterministic FSRS-5 scheduling, due-queue ordering, caps & replay."""

from __future__ import annotations

import copy
from datetime import date, datetime
from pathlib import Path

from .fsrs import parse_utc, review_card
from .ledger import ReviewLedger
from .models import (
    CardNotFoundError,
    CardRecord,
    CardState,
    CorruptLedgerError,
    DailyLimits,
    DueQueueEntry,
    DuplicateCardError,
    InvalidRatingError,
    Rating,
    ReviewEvent,
    ScheduleResult,
    TimestampError,
)


class StudyScheduler:
    def __init__(
        self,
        ledger_path: Path | str | None = None,
        *,
        desired_retention: float = 0.9,
        max_interval_days: int = 365,
        enable_fuzz: bool = False,
        daily_limits: DailyLimits | None = None,
    ) -> None:
        self.desired_retention = desired_retention
        self.max_interval_days = max_interval_days
        self.enable_fuzz = enable_fuzz
        self.daily_limits = daily_limits or DailyLimits()
        self.ledger = ReviewLedger(ledger_path)
        self._cards: dict[str, CardRecord] = {}
        self._topic_by_card: dict[str, str] = {}
        self._results_by_event_id: dict[str, ScheduleResult] = {}
        self._daily_new_counts: dict[date, int] = {}
        self._daily_review_counts: dict[date, int] = {}
        self._seq = 0

    def add_card(self, card_id: str, topic_id: str) -> CardRecord:
        if card_id in self._cards:
            raise DuplicateCardError(f"Duplicate card_id: {card_id!r}")
        card = CardRecord(card_id=card_id, topic_id=topic_id)
        self._cards[card_id] = card
        self._topic_by_card[card_id] = topic_id
        return copy.deepcopy(card)

    def get_card(self, card_id: str) -> CardRecord:
        if card_id not in self._cards:
            raise CardNotFoundError(f"Unknown card_id: {card_id!r}")
        return copy.deepcopy(self._cards[card_id])

    def _apply_event_in_memory(self, ev: ReviewEvent) -> ScheduleResult:
        if ev.card_id not in self._cards:
            raise CardNotFoundError(f"Unknown card_id: {ev.card_id!r}")
        card = self._cards[ev.card_id]
        was_new = card.state == CardState.NEW
        updated, r, raw_iv, fuzz_iv = review_card(
            card,
            ev.rating,
            ev.reviewed_at,
            desired_retention=self.desired_retention,
            max_interval_days=self.max_interval_days,
            enable_fuzz=self.enable_fuzz,
        )
        self._cards[ev.card_id] = updated
        day = ev.reviewed_at.date()
        if was_new:
            self._daily_new_counts[day] = self._daily_new_counts.get(day, 0) + 1
        else:
            self._daily_review_counts[day] = self._daily_review_counts.get(day, 0) + 1

        assert updated.due_at is not None
        result = ScheduleResult(
            card=copy.deepcopy(updated),
            event=ev,
            retrievability=r,
            interval_days=raw_iv,
            fuzzed_interval_days=fuzz_iv,
            next_due_at=updated.due_at,
        )
        self._results_by_event_id[ev.event_id] = result
        return result

    def record_review(
        self,
        card_id: str,
        rating: Rating,
        reviewed_at: datetime | str,
        *,
        event_id: str | None = None,
    ) -> ScheduleResult:
        if card_id not in self._cards:
            raise CardNotFoundError(f"Unknown card_id: {card_id!r}")
        if isinstance(rating, bool):
            raise InvalidRatingError(f"Invalid rating: {rating!r}")
        try:
            rat = rating if isinstance(rating, Rating) else Rating(rating)
        except ValueError as exc:
            raise InvalidRatingError(f"Invalid rating: {rating!r}") from exc

        ts = parse_utc(reviewed_at)
        if event_id is None:
            self._seq += 1
            eid = f"evt-{self._seq:06d}"
            while self.ledger.get_event(eid) is not None:
                self._seq += 1
                eid = f"evt-{self._seq:06d}"
        else:
            eid = event_id

        # Check idempotency / conflicting event_id BEFORE applying or mutating card state
        existing = self.ledger.get_event(eid)
        if existing is not None:
            if (
                existing.card_id == card_id
                and existing.rating == rat
                and existing.reviewed_at == ts
            ):
                if eid in self._results_by_event_id:
                    return copy.deepcopy(self._results_by_event_id[eid])
                # Fallback if ledger existed before replay
                card = self._cards[card_id]
                assert card.due_at is not None
                return ScheduleResult(
                    card=copy.deepcopy(card),
                    event=existing,
                    retrievability=1.0,
                    interval_days=0.0,
                    fuzzed_interval_days=0.0,
                    next_due_at=card.due_at,
                )
            raise CorruptLedgerError(f"Conflicting duplicate event_id {eid!r}: payload mismatch")

        # Validate FSRS transition on a copy first so card/ledger remain atomic on failure
        card = self._cards[card_id]
        was_new = card.state == CardState.NEW
        updated, r, raw_iv, fuzz_iv = review_card(
            card,
            rat,
            ts,
            desired_retention=self.desired_retention,
            max_interval_days=self.max_interval_days,
            enable_fuzz=self.enable_fuzz,
        )
        ev = ReviewEvent(event_id=eid, card_id=card_id, rating=rat, reviewed_at=ts)
        self.ledger.append(ev)

        self._cards[card_id] = updated
        day = ts.date()
        if was_new:
            self._daily_new_counts[day] = self._daily_new_counts.get(day, 0) + 1
        else:
            self._daily_review_counts[day] = self._daily_review_counts.get(day, 0) + 1

        assert updated.due_at is not None
        res = ScheduleResult(
            card=copy.deepcopy(updated),
            event=ev,
            retrievability=r,
            interval_days=raw_iv,
            fuzzed_interval_days=fuzz_iv,
            next_due_at=updated.due_at,
        )
        self._results_by_event_id[eid] = res
        return copy.deepcopy(res)

    def replay_from_ledger(self) -> int:
        events = self.ledger.load_events()
        # Validate and replay into temporary clean state first (fail-closed)
        fresh_cards = {
            cid: CardRecord(card_id=cid, topic_id=topic_id)
            for cid, topic_id in self._topic_by_card.items()
        }
        fresh_results: dict[str, ScheduleResult] = {}
        fresh_new_counts: dict[date, int] = {}
        fresh_rev_counts: dict[date, int] = {}

        for ev in events:
            if ev.card_id not in fresh_cards:
                raise CorruptLedgerError(f"Ledger event {ev.event_id!r} references unknown card {ev.card_id!r}")
            card = fresh_cards[ev.card_id]
            was_new = card.state == CardState.NEW
            try:
                updated, r, raw_iv, fuzz_iv = review_card(
                    card,
                    ev.rating,
                    ev.reviewed_at,
                    desired_retention=self.desired_retention,
                    max_interval_days=self.max_interval_days,
                    enable_fuzz=self.enable_fuzz,
                )
            except TimestampError as exc:
                raise CorruptLedgerError(f"Non-monotonic timestamp in ledger for {ev.event_id!r}: {exc}") from exc
            fresh_cards[ev.card_id] = updated
            day = ev.reviewed_at.date()
            if was_new:
                fresh_new_counts[day] = fresh_new_counts.get(day, 0) + 1
            else:
                fresh_rev_counts[day] = fresh_rev_counts.get(day, 0) + 1
            assert updated.due_at is not None
            fresh_results[ev.event_id] = ScheduleResult(
                card=copy.deepcopy(updated),
                event=ev,
                retrievability=r,
                interval_days=raw_iv,
                fuzzed_interval_days=fuzz_iv,
                next_due_at=updated.due_at,
            )

        self._cards = fresh_cards
        self._results_by_event_id = fresh_results
        self._daily_new_counts = fresh_new_counts
        self._daily_review_counts = fresh_rev_counts
        return len(events)

    def due_queue(
        self,
        now: datetime | str,
        *,
        limits: DailyLimits | None = None,
    ) -> list[DueQueueEntry]:
        now_utc = parse_utc(now)
        eff_limits = limits or self.daily_limits
        day = now_utc.date()
        rem_reviews = max(0, eff_limits.max_reviews - self._daily_review_counts.get(day, 0))
        rem_new = max(0, eff_limits.max_new - self._daily_new_counts.get(day, 0))

        due_reviews: list[DueQueueEntry] = []
        new_cards: list[DueQueueEntry] = []

        for card in self._cards.values():
            if card.state == CardState.NEW:
                new_cards.append(
                    DueQueueEntry(
                        card_id=card.card_id,
                        topic_id=card.topic_id,
                        state=card.state,
                        due_at=None,
                        overdue_days=0.0,
                        is_new=True,
                    )
                )
            elif card.due_at is not None and card.due_at <= now_utc:
                overdue = (now_utc - card.due_at).total_seconds() / 86400.0
                due_reviews.append(
                    DueQueueEntry(
                        card_id=card.card_id,
                        topic_id=card.topic_id,
                        state=card.state,
                        due_at=card.due_at,
                        overdue_days=overdue,
                        is_new=False,
                    )
                )

        due_reviews.sort(key=lambda e: (-e.overdue_days, e.due_at, e.card_id))
        new_cards.sort(key=lambda e: e.card_id)

        return due_reviews[:rem_reviews] + new_cards[:rem_new]
