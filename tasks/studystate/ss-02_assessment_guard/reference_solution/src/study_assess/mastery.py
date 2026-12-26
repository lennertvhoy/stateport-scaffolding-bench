"""Prerequisite DAG mastery gating, freshness enforcement, and immutable SHA-256 audit receipts."""

from __future__ import annotations

import copy
import hashlib
import json
from datetime import datetime

from .freshness import evaluate_sources, parse_utc
from .models import (
    AuditReceipt,
    CycleError,
    EvidenceAttempt,
    FreshnessVerdict,
    MasteryStatus,
    SourceRecord,
    TopicSpec,
    UnknownTopicError,
    ValidationError,
)


def _canonical_receipt_digest(receipt: AuditReceipt) -> str:
    payload = {
        "blocking_reasons": list(receipt.blocking_reasons),
        "evaluated_at": parse_utc(receipt.evaluated_at).isoformat(),
        "evidence_summary": receipt.evidence_summary,
        "passed": receipt.passed,
        "prereq_statuses": {
            k: str(v.value if isinstance(v, MasteryStatus) else v)
            for k, v in sorted(receipt.prereq_statuses.items())
        },
        "receipt_id": receipt.receipt_id,
        "source_verdicts": {
            k: {
                "age_days": None if v.age_days is None else round(v.age_days, 6),
                "reason": v.reason,
                "source_id": v.source_id,
                "status": str(v.status.value),
                "ttl_days": v.ttl_days,
            }
            for k, v in sorted(receipt.source_verdicts.items())
        },
        "status": str(receipt.status.value if isinstance(receipt.status, MasteryStatus) else receipt.status),
        "topic_id": receipt.topic_id,
    }
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def verify_receipt(receipt: AuditReceipt) -> bool:
    if not receipt.receipt_sha256:
        return False
    try:
        expected = _canonical_receipt_digest(receipt)
    except Exception:
        return False
    return receipt.receipt_sha256 == expected


class MasteryEngine:
    def __init__(self, topics: list[TopicSpec], sources: list[SourceRecord]) -> None:
        topic_map: dict[str, TopicSpec] = {}
        for t in topics:
            if t.topic_id in topic_map:
                raise ValidationError(f"Duplicate topic_id: {t.topic_id!r}")
            if not (0.0 <= t.min_score <= 1.0):
                raise ValidationError(f"Invalid min_score for {t.topic_id!r}: {t.min_score}")
            if t.min_attempts < 1:
                raise ValidationError(f"Invalid min_attempts for {t.topic_id!r}: {t.min_attempts}")
            topic_map[t.topic_id] = copy.deepcopy(t)

        # Validate all prerequisites exist
        for t in topic_map.values():
            for pre in t.prerequisites:
                if pre not in topic_map:
                    raise UnknownTopicError(
                        f"Topic {t.topic_id!r} references unknown prerequisite {pre!r}"
                    )

        # Detect cycles in prerequisite DAG via DFS coloring (0=unvisited, 1=visiting, 2=done)
        color: dict[str, int] = {tid: 0 for tid in topic_map}

        def dfs(node: str) -> None:
            color[node] = 1
            for pre in topic_map[node].prerequisites:
                if color[pre] == 1:
                    raise CycleError(f"Cycle detected in prerequisite graph involving {node!r} -> {pre!r}")
                if color[pre] == 0:
                    dfs(pre)
            color[node] = 2

        for tid in sorted(topic_map):
            if color[tid] == 0:
                dfs(tid)

        source_map: dict[str, SourceRecord] = {}
        for s in sources:
            if s.source_id in source_map:
                raise ValidationError(f"Duplicate source_id: {s.source_id!r}")
            source_map[s.source_id] = copy.deepcopy(s)

        self._topics = topic_map
        self._sources = source_map
        self._attempts: list[EvidenceAttempt] = []
        self._attempt_ids: set[str] = set()
        self._audit_log: list[AuditReceipt] = []

    def record_attempt(self, attempt: EvidenceAttempt) -> None:
        if attempt.topic_id not in self._topics:
            raise UnknownTopicError(f"Unknown topic_id: {attempt.topic_id!r}")
        if not attempt.attempt_id or attempt.attempt_id in self._attempt_ids:
            raise ValidationError(f"Invalid or duplicate attempt_id: {attempt.attempt_id!r}")
        if isinstance(attempt.score, bool) or not (0.0 <= float(attempt.score) <= 1.0):
            raise ValidationError(f"Score must be in [0.0, 1.0], got {attempt.score!r}")
        ts_utc = parse_utc(attempt.recorded_at)
        stored = copy.deepcopy(attempt)
        stored.recorded_at = ts_utc
        self._attempts.append(stored)
        self._attempt_ids.add(stored.attempt_id)

    def _evaluate_status_internal(
        self,
        topic_id: str,
        now_utc: datetime,
        memo: dict[str, tuple[MasteryStatus, list[str], dict[str, MasteryStatus], dict[str, FreshnessVerdict], dict[str, object]]],
    ) -> tuple[MasteryStatus, list[str], dict[str, MasteryStatus], dict[str, FreshnessVerdict], dict[str, object]]:
        if topic_id in memo:
            return memo[topic_id]

        topic = self._topics[topic_id]
        prereq_statuses: dict[str, MasteryStatus] = {}
        blocking_reasons: list[str] = []

        for pre in sorted(topic.prerequisites):
            pre_status, _, _, _, _ = self._evaluate_status_internal(pre, now_utc, memo)
            prereq_statuses[pre] = pre_status
            if pre_status != MasteryStatus.MASTERED:
                blocking_reasons.append(f"prerequisite {pre!r} is {pre_status.value}")

        all_fresh, source_verdicts = evaluate_sources(topic.source_ids, self._sources, now_utc)
        if not topic.source_ids:
            blocking_reasons.append(f"topic {topic_id!r} has zero linked sources")
        else:
            for sid, verdict in sorted(source_verdicts.items()):
                if verdict.status.value != "fresh":
                    blocking_reasons.append(f"source {sid!r} is {verdict.status.value}")

        eligible_attempts = sorted(
            (a for a in self._attempts if a.topic_id == topic_id and a.recorded_at <= now_utc),
            key=lambda a: (a.recorded_at, a.attempt_id),
        )
        attempt_count = len(eligible_attempts)
        mean_score = (
            round(sum(a.score for a in eligible_attempts) / attempt_count, 6)
            if attempt_count > 0
            else 0.0
        )
        latest_score = round(eligible_attempts[-1].score, 6) if attempt_count > 0 else 0.0
        passing_attempts = sum(1 for a in eligible_attempts if a.score >= topic.min_score)

        evidence_summary: dict[str, object] = {
            "attempt_count": attempt_count,
            "min_attempts": topic.min_attempts,
            "min_score": topic.min_score,
            "mean_score": mean_score,
            "latest_score": latest_score,
            "passing_attempts": passing_attempts,
        }

        evidence_ok = (
            attempt_count >= topic.min_attempts
            and mean_score >= topic.min_score
            and latest_score >= topic.min_score
        )
        if not evidence_ok:
            if attempt_count < topic.min_attempts:
                blocking_reasons.append(
                    f"insufficient attempts ({attempt_count} < {topic.min_attempts})"
                )
            if attempt_count > 0 and mean_score < topic.min_score:
                blocking_reasons.append(
                    f"mean_score {mean_score:.4f} < min_score {topic.min_score:.4f}"
                )
            if attempt_count > 0 and latest_score < topic.min_score:
                blocking_reasons.append(
                    f"latest_score {latest_score:.4f} < min_score {topic.min_score:.4f}"
                )

        if any(st != MasteryStatus.MASTERED for st in prereq_statuses.values()):
            status = MasteryStatus.LOCKED
        elif not all_fresh:
            status = MasteryStatus.BLOCKED_STALE_SOURCE
        elif evidence_ok:
            status = MasteryStatus.MASTERED
            blocking_reasons = []
        else:
            status = MasteryStatus.IN_PROGRESS

        result = (status, blocking_reasons, prereq_statuses, source_verdicts, evidence_summary)
        memo[topic_id] = result
        return result

    def evaluate_topic(self, topic_id: str, now: datetime | str) -> AuditReceipt:
        if topic_id not in self._topics:
            raise UnknownTopicError(f"Unknown topic_id: {topic_id!r}")
        now_utc = parse_utc(now)
        memo: dict[
            str,
            tuple[MasteryStatus, list[str], dict[str, MasteryStatus], dict[str, FreshnessVerdict], dict[str, object]],
        ] = {}
        status, blocking_reasons, prereq_statuses, source_verdicts, evidence_summary = (
            self._evaluate_status_internal(topic_id, now_utc, memo)
        )

        receipt = AuditReceipt(
            receipt_id=f"rcpt-{len(self._audit_log) + 1:04d}",
            topic_id=topic_id,
            evaluated_at=now_utc,
            status=status,
            passed=(status == MasteryStatus.MASTERED),
            blocking_reasons=list(blocking_reasons),
            prereq_statuses=dict(prereq_statuses),
            source_verdicts=copy.deepcopy(source_verdicts),
            evidence_summary=copy.deepcopy(evidence_summary),
            receipt_sha256="",
        )
        receipt.receipt_sha256 = _canonical_receipt_digest(receipt)
        self._audit_log.append(copy.deepcopy(receipt))
        return copy.deepcopy(receipt)

    def get_audit_log(self) -> list[AuditReceipt]:
        return copy.deepcopy(self._audit_log)
