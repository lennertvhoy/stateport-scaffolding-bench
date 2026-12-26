"""Starter review ledger stub (plain JSONL without hash chaining or idempotency)."""

from __future__ import annotations

import json
from pathlib import Path

from .fsrs import parse_utc
from .models import Rating, ReviewEvent


class ReviewLedger:
    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path is not None else None
        self._events: list[ReviewEvent] = []

    def append(self, event: ReviewEvent) -> bool:
        self._events.append(event)
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            row = {
                "event_id": event.event_id,
                "card_id": event.card_id,
                "rating": int(event.rating),
                "reviewed_at": event.reviewed_at.isoformat(),
            }
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row) + "\n")
        return True

    def load_events(self) -> list[ReviewEvent]:
        if self.path is None or not self.path.is_file():
            return list(self._events)
        out: list[ReviewEvent] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            out.append(
                ReviewEvent(
                    event_id=row["event_id"],
                    card_id=row["card_id"],
                    rating=Rating(row["rating"]),
                    reviewed_at=parse_utc(row["reviewed_at"]),
                )
            )
        return out
