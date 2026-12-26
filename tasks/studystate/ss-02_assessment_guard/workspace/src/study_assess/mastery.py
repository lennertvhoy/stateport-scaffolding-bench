"""Starter mastery engine stub (ignores prereq DAG, stale sources, min_attempts & receipts)."""

from __future__ import annotations

from datetime import datetime

from .freshness import evaluate_sources, parse_utc
from .models import (
    AuditReceipt,
    EvidenceAttempt,
    MasteryStatus,
    SourceRecord,
    TopicSpec,
)


def verify_receipt(receipt: AuditReceipt) -> bool:
    return bool(receipt.receipt_sha256)


class MasteryEngine:
    def __init__(self, topics: list[TopicSpec], sources: list[SourceRecord]) -> None:
        self._topics = {t.topic_id: t for t in topics}
        self._sources = {s.source_id: s for s in sources}
        self._attempts: list[EvidenceAttempt] = []
        self._audit_log: list[AuditReceipt] = []

    def record_attempt(self, attempt: EvidenceAttempt) -> None:
        self._attempts.append(attempt)

    def evaluate_topic(self, topic_id: str, now: datetime | str) -> AuditReceipt:
        topic = self._topics[topic_id]
        now_utc = parse_utc(now)
        attempts = [a for a in self._attempts if a.topic_id == topic_id]
        latest = attempts[-1].score if attempts else 0.0
        mean_score = sum(a.score for a in attempts) / len(attempts) if attempts else 0.0
        _, verdicts = evaluate_sources(topic.source_ids, self._sources, now_utc)
        passed = bool(attempts) and latest >= topic.min_score
        status = MasteryStatus.MASTERED if passed else MasteryStatus.IN_PROGRESS
        receipt = AuditReceipt(
            receipt_id=f"rcpt-{len(self._audit_log) + 1:04d}",
            topic_id=topic_id,
            evaluated_at=now_utc,
            status=status,
            passed=passed,
            blocking_reasons=[],
            prereq_statuses={},
            source_verdicts=verdicts,
            evidence_summary={
                "attempt_count": len(attempts),
                "mean_score": mean_score,
                "latest_score": latest,
            },
            receipt_sha256="stub-hash",
        )
        self._audit_log.append(receipt)
        return receipt

    def get_audit_log(self) -> list[AuditReceipt]:
        return self._audit_log
