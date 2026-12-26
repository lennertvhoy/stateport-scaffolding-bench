"""Hash-chained append-only JSONL review ledger with idempotent event handling."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from .fsrs import parse_utc
from .models import CorruptLedgerError, Rating, ReviewEvent, TimestampError

GENESIS_HASH = "GENESIS"
REQUIRED_ROW_KEYS = {"event_id", "card_id", "rating", "reviewed_at", "prev_hash", "entry_hash"}


def _compute_entry_hash(
    event_id: str, card_id: str, rating: int, reviewed_at_iso: str, prev_hash: str
) -> str:
    body = {
        "card_id": card_id,
        "event_id": event_id,
        "prev_hash": prev_hash,
        "rating": rating,
        "reviewed_at": reviewed_at_iso,
    }
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


class ReviewLedger:
    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path is not None else None
        self._events: list[ReviewEvent] = []
        self._by_id: dict[str, ReviewEvent] = {}
        self._tip_hash: str = GENESIS_HASH
        if self.path is not None and self.path.is_file():
            self._load_and_verify()

    def _load_and_verify(self) -> list[ReviewEvent]:
        assert self.path is not None
        events: list[ReviewEvent] = []
        by_id: dict[str, ReviewEvent] = {}
        prev_hash = GENESIS_HASH

        try:
            text = self.path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise CorruptLedgerError(f"Failed to read ledger: {exc}") from exc

        for lineno, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                raise CorruptLedgerError(f"Blank line in ledger at line {lineno}")
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise CorruptLedgerError(f"Malformed JSON at line {lineno}: {exc}") from exc
            if not isinstance(row, dict):
                raise CorruptLedgerError(f"Ledger line {lineno} is not a JSON object")
            missing = REQUIRED_ROW_KEYS - set(row.keys())
            if missing:
                raise CorruptLedgerError(f"Ledger line {lineno} missing keys: {sorted(missing)}")

            event_id = row["event_id"]
            card_id = row["card_id"]
            raw_rating = row["rating"]
            raw_ts = row["reviewed_at"]
            row_prev = row["prev_hash"]
            row_hash = row["entry_hash"]

            if not isinstance(event_id, str) or not event_id:
                raise CorruptLedgerError(f"Invalid event_id at line {lineno}")
            if not isinstance(card_id, str) or not card_id:
                raise CorruptLedgerError(f"Invalid card_id at line {lineno}")
            if isinstance(raw_rating, bool) or not isinstance(raw_rating, int):
                raise CorruptLedgerError(f"Invalid rating at line {lineno}")
            try:
                rating = Rating(raw_rating)
            except ValueError as exc:
                raise CorruptLedgerError(f"Unknown rating at line {lineno}: {raw_rating}") from exc
            if not isinstance(raw_ts, str):
                raise CorruptLedgerError(f"Invalid reviewed_at at line {lineno}")
            try:
                ts = parse_utc(raw_ts)
            except TimestampError as exc:
                raise CorruptLedgerError(f"Invalid UTC timestamp at line {lineno}: {exc}") from exc

            if row_prev != prev_hash:
                raise CorruptLedgerError(
                    f"Hash chain broken at line {lineno}: expected prev_hash={prev_hash}, got {row_prev}"
                )
            expected_hash = _compute_entry_hash(event_id, card_id, int(rating), raw_ts, prev_hash)
            if row_hash != expected_hash:
                raise CorruptLedgerError(f"Entry hash mismatch at line {lineno}")

            ev = ReviewEvent(event_id=event_id, card_id=card_id, rating=rating, reviewed_at=ts)
            if event_id in by_id:
                raise CorruptLedgerError(f"Duplicate event_id in ledger file at line {lineno}: {event_id}")
            by_id[event_id] = ev
            events.append(ev)
            prev_hash = row_hash

        self._events = events
        self._by_id = by_id
        self._tip_hash = prev_hash
        return list(events)

    def get_event(self, event_id: str) -> ReviewEvent | None:
        return self._by_id.get(event_id)

    def append(self, event: ReviewEvent) -> bool:
        existing = self._by_id.get(event.event_id)
        if existing is not None:
            if (
                existing.card_id == event.card_id
                and existing.rating == event.rating
                and existing.reviewed_at == event.reviewed_at
            ):
                return False
            raise CorruptLedgerError(
                f"Conflicting duplicate event_id {event.event_id!r}: payload mismatch"
            )

        ts_utc = parse_utc(event.reviewed_at)
        normalized = ReviewEvent(
            event_id=event.event_id,
            card_id=event.card_id,
            rating=Rating(event.rating),
            reviewed_at=ts_utc,
        )
        ts_iso = ts_utc.isoformat()
        entry_hash = _compute_entry_hash(
            normalized.event_id,
            normalized.card_id,
            int(normalized.rating),
            ts_iso,
            self._tip_hash,
        )
        row = {
            "event_id": normalized.event_id,
            "card_id": normalized.card_id,
            "rating": int(normalized.rating),
            "reviewed_at": ts_iso,
            "prev_hash": self._tip_hash,
            "entry_hash": entry_hash,
        }

        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n")
                fh.flush()
                os.fsync(fh.fileno())

        self._events.append(normalized)
        self._by_id[normalized.event_id] = normalized
        self._tip_hash = entry_hash
        return True

    def load_events(self) -> list[ReviewEvent]:
        if self.path is not None and self.path.is_file():
            return self._load_and_verify()
        return list(self._events)
