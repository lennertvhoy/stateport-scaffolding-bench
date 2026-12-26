"""Starter StudyScheduler stub (naive scheduling without caps, ordering, or replay)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from .fsrs import parse_utc, review_card
from .ledger import ReviewLedger
from .models import (
    CardRecord,
    CardState,
    DailyLimits,
    DueQueueEntry,
    Rating,
    ReviewEvent,
    ScheduleResult,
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
        self._seq = 0

    def add_card(self, card_id: str, topic_id: str) -> CardRecord:
        card = CardRecord(card_id=card_id, topic_id=topic_id)
        self._cards[card_id] = card
        return card

    def get_card(self, card_id: str) -> CardRecord:
        return self._cards[card_id]

    def record_review(
        self,
        card_id: str,
        rating: Rating,
        reviewed_at: datetime | str,
        *,
        event_id: str | None = None,
    ) -> ScheduleResult:
        card = self._cards[card_id]
        ts = parse_utc(reviewed_at)
        self._seq += 1
        eid = event_id or f"evt-{self._seq:06d}"
        updated, r, raw_iv, fuzz_iv = review_card(
            card,
            rating,
            ts,
            desired_retention=self.desired_retention,
            max_interval_days=self.max_interval_days,
            enable_fuzz=self.enable_fuzz,
        )
        ev = ReviewEvent(event_id=eid, card_id=card_id, rating=rating, reviewed_at=ts)
        self._cards[card_id] = updated
        self.ledger.append(ev)
        assert updated.due_at is not None
        return ScheduleResult(
            card=updated,
            event=ev,
            retrievability=r,
            interval_days=raw_iv,
            fuzzed_interval_days=fuzz_iv,
            next_due_at=updated.due_at,
        )

    def replay_from_ledger(self) -> int:
        return 0

    def due_queue(
        self,
        now: datetime | str,
        *,
        limits: DailyLimits | None = None,
    ) -> list[DueQueueEntry]:
        now_utc = parse_utc(now)
        entries: list[DueQueueEntry] = []
        for card in self._cards.values():
            if card.state == CardState.NEW:
                entries.append(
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
                entries.append(
                    DueQueueEntry(
                        card_id=card.card_id,
                        topic_id=card.topic_id,
                        state=card.state,
                        due_at=card.due_at,
                        overdue_days=overdue,
                        is_new=False,
                    )
                )
        return entries
