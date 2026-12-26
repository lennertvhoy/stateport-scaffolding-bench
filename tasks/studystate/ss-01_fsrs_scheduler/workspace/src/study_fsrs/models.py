from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum, StrEnum

FSRS_FACTOR: float = 19.0 / 81.0
FSRS_DECAY: float = -0.5

# Standard 19-parameter FSRS-5 default weight vector (w0..w18).
DEFAULT_WEIGHTS: tuple[float, ...] = (
    0.40255,
    1.18385,
    3.173,
    15.69105,
    7.1949,
    0.5345,
    1.4604,
    0.0046,
    1.54575,
    0.1192,
    1.01925,
    1.9395,
    0.11,
    0.29605,
    2.2698,
    0.2315,
    2.9898,
    0.51655,
    0.6621,
)


class Rating(IntEnum):
    AGAIN = 1
    HARD = 2
    GOOD = 3
    EASY = 4


class CardState(StrEnum):
    NEW = "new"
    LEARNING = "learning"
    REVIEW = "review"
    RELEARNING = "relearning"


class SchedulerError(Exception):
    """Base error for FSRS-5 scheduler and review ledger."""


class TimestampError(SchedulerError):
    """Raised on naive, unparseable, or non-monotonic timestamps."""


class CardNotFoundError(SchedulerError):
    """Raised when referencing an unregistered card_id."""


class DuplicateCardError(SchedulerError):
    """Raised when registering an already existing card_id."""


class InvalidRatingError(SchedulerError):
    """Raised on an unsupported review rating."""


class CorruptLedgerError(SchedulerError):
    """Raised when ledger data is malformed, tampered, or conflicts on event_id."""


@dataclass
class CardRecord:
    card_id: str
    topic_id: str
    state: CardState = CardState.NEW
    stability: float = 0.0
    difficulty: float = 0.0
    due_at: datetime | None = None
    last_reviewed_at: datetime | None = None
    reps: int = 0
    lapses: int = 0
    step_index: int = 0


@dataclass(frozen=True)
class ReviewEvent:
    event_id: str
    card_id: str
    rating: Rating
    reviewed_at: datetime


@dataclass(frozen=True)
class ScheduleResult:
    card: CardRecord
    event: ReviewEvent
    retrievability: float
    interval_days: float
    fuzzed_interval_days: float
    next_due_at: datetime


@dataclass(frozen=True)
class DailyLimits:
    max_new: int = 20
    max_reviews: int = 100


@dataclass(frozen=True)
class DueQueueEntry:
    card_id: str
    topic_id: str
    state: CardState
    due_at: datetime | None
    overdue_days: float
    is_new: bool
