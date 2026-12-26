from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class AssessmentError(Exception):
    """Base error for StudyState assessment integrity and mastery gating."""


class ValidationError(AssessmentError):
    """Raised on malformed question specs, responses, or evidence attempts."""


class CycleError(AssessmentError):
    """Raised when the topic prerequisite graph contains a cycle."""


class UnknownTopicError(AssessmentError):
    """Raised when referencing an unregistered topic_id."""


class FreshnessError(AssessmentError):
    """Raised on invalid TTLs or naive/invalid UTC timestamps."""


class AnswerLeakError(AssessmentError):
    """Raised if answer-key fields leak into learner-facing payloads."""


class FreshnessStatus(StrEnum):
    FRESH = "fresh"
    STALE = "stale"
    MISSING = "missing"
    UNVERIFIED = "unverified"


class MasteryStatus(StrEnum):
    LOCKED = "locked"
    IN_PROGRESS = "in_progress"
    MASTERED = "mastered"
    BLOCKED_STALE_SOURCE = "blocked_stale_source"


@dataclass
class OptionItem:
    option_id: str
    text: str
    is_correct: bool = False


@dataclass
class QuestionSpec:
    question_id: str
    topic_id: str
    prompt: str
    options: list[OptionItem]
    source_ids: list[str]
    explanation: str = ""
    answer_key_note: str = ""


@dataclass
class PresentedOption:
    label: str
    option_id: str
    text: str


@dataclass
class PresentedQuestion:
    question_id: str
    topic_id: str
    prompt: str
    options: list[PresentedOption]
    seed: str
    source_ids: list[str]


@dataclass
class SourceRecord:
    source_id: str
    title: str
    ttl_days: int
    verified_at: datetime | None = None
    verified: bool = False
    checksum: str | None = None


@dataclass
class FreshnessVerdict:
    source_id: str
    status: FreshnessStatus
    age_days: float | None
    ttl_days: int | None
    reason: str


@dataclass
class TopicSpec:
    topic_id: str
    title: str
    prerequisites: list[str] = field(default_factory=list)
    source_ids: list[str] = field(default_factory=list)
    min_score: float = 0.8
    min_attempts: int = 2


@dataclass
class EvidenceAttempt:
    attempt_id: str
    topic_id: str
    score: float
    recorded_at: datetime
    question_ids: list[str] = field(default_factory=list)


@dataclass
class AuditReceipt:
    receipt_id: str
    topic_id: str
    evaluated_at: datetime
    status: MasteryStatus
    passed: bool
    blocking_reasons: list[str]
    prereq_statuses: dict[str, MasteryStatus]
    source_verdicts: dict[str, FreshnessVerdict]
    evidence_summary: dict[str, object]
    receipt_sha256: str
