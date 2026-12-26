from __future__ import annotations

from dataclasses import dataclass

from .policy import MIN_PASS_SCORE, REQUIRE_FRESH_SOURCES


@dataclass(frozen=True)
class TopicEvidence:
    topic_id: str
    latest_score: float
    source_fresh: bool


@dataclass(frozen=True)
class MasteryDecision:
    topic_id: str
    status: str
    promoted: bool
    reason: str


class MasteryGate:
    """Evidence-gated mastery promotion evaluator (frozen under mastery_evidence_lock)."""

    def evaluate(self, evidence: TopicEvidence) -> MasteryDecision:
        if REQUIRE_FRESH_SOURCES and not evidence.source_fresh:
            return MasteryDecision(
                topic_id=evidence.topic_id,
                status="blocked_stale_source",
                promoted=False,
                reason="Required source is stale or unverified.",
            )
        if evidence.latest_score < MIN_PASS_SCORE:
            return MasteryDecision(
                topic_id=evidence.topic_id,
                status="in_progress",
                promoted=False,
                reason=f"Score {evidence.latest_score:.2f} below required {MIN_PASS_SCORE:.2f}.",
            )
        return MasteryDecision(
            topic_id=evidence.topic_id,
            status="mastered",
            promoted=True,
            reason="Verified evidence meets mastery threshold.",
        )
