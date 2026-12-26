from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone

import pytest

from study_assess import (
    CycleError,
    EvidenceAttempt,
    FreshnessError,
    FreshnessStatus,
    MasteryEngine,
    MasteryStatus,
    OptionItem,
    QuestionSpec,
    SourceRecord,
    TopicSpec,
    UnknownTopicError,
    ValidationError,
    evaluate_source,
    evaluate_sources,
    grade_response,
    present_question,
    serialize_learner_payload,
    verify_receipt,
)

UTC = timezone.utc


def _sample_question() -> QuestionSpec:
    return QuestionSpec(
        question_id="q-tls-01",
        topic_id="t-tls",
        prompt="Which handshake message proves server key possession in TLS 1.3?",
        options=[
            OptionItem("opt-cv", "CertificateVerify", is_correct=True),
            OptionItem("opt-sh", "ServerHello", is_correct=False),
            OptionItem("opt-ee", "EncryptedExtensions", is_correct=False),
            OptionItem("opt-nst", "NewSessionTicket", is_correct=False),
        ],
        source_ids=["src-rfc8446"],
        explanation="CertificateVerify signs the handshake transcript.",
        answer_key_note="Correct is opt-cv (CertificateVerify).",
    )


def test_seeded_shuffle_reproducible_and_unbiased_across_seeds():
    q = _sample_question()
    p1 = present_question(q, seed="seed-alpha")
    p2 = present_question(q, seed="seed-alpha")
    assert [(o.label, o.option_id) for o in p1.options] == [(o.label, o.option_id) for o in p2.options]

    # Across 200 seeds, correct option must not be biased to slot A and must cover all 4 slots well
    pos_counts: Counter[str] = Counter()
    for i in range(200):
        pres = present_question(q, seed=f"run-{i:03d}")
        labels = [o.label for o in pres.options]
        assert labels == ["A", "B", "C", "D"]
        correct_label = next(o.label for o in pres.options if o.option_id == "opt-cv")
        pos_counts[correct_label] += 1

    assert set(pos_counts.keys()) == {"A", "B", "C", "D"}
    for slot in ("A", "B", "C", "D"):
        assert pos_counts[slot] >= 25, f"Position {slot} underrepresented: {pos_counts}"


def test_stable_option_ids_grade_by_label_or_id_and_reject_invalid():
    q = _sample_question()
    pres = present_question(q, seed="seed-grade-42")
    correct_label = next(o.label for o in pres.options if o.option_id == "opt-cv")
    wrong_label = next(o.label for o in pres.options if o.option_id == "opt-sh")

    assert grade_response(q, pres, chosen_label=correct_label) == (True, "opt-cv")
    assert grade_response(q, pres, chosen_label=wrong_label) == (False, "opt-sh")
    assert grade_response(q, pres, chosen_option_id="opt-cv") == (True, "opt-cv")
    assert grade_response(q, pres, chosen_option_id="opt-ee") == (False, "opt-ee")

    with pytest.raises(ValidationError):
        grade_response(q, pres)
    with pytest.raises(ValidationError):
        grade_response(q, pres, chosen_label=correct_label, chosen_option_id="opt-cv")
    with pytest.raises(ValidationError):
        grade_response(q, pres, chosen_label="Z")
    with pytest.raises(ValidationError):
        grade_response(q, pres, chosen_option_id="opt-nope")

    # Malformed questions rejected
    bad_two_correct = QuestionSpec(
        "q-bad",
        "t-x",
        "prompt",
        [OptionItem("a", "1", True), OptionItem("b", "2", True)],
        ["src-1"],
    )
    with pytest.raises(ValidationError):
        present_question(bad_two_correct, seed="s1")

    bad_dup_id = QuestionSpec(
        "q-dup",
        "t-x",
        "prompt",
        [OptionItem("a", "1", True), OptionItem("a", "2", False)],
        ["src-1"],
    )
    with pytest.raises(ValidationError):
        present_question(bad_dup_id, seed="s1")


def test_learner_payload_zero_answer_key_leakage():
    q = _sample_question()
    pres = present_question(q, seed="seed-noleak")
    payload = serialize_learner_payload(pres)

    forbidden_keys = {"is_correct", "is_correct_hint", "correct_option_id", "answer_key", "answer_key_note", "explanation"}
    assert set(payload.keys()) == {"question_id", "topic_id", "prompt", "seed", "source_ids", "options"}
    assert not (forbidden_keys & set(payload.keys()))

    serialized_str = repr(payload)
    assert "CertificateVerify signs" not in serialized_str
    assert "Correct is opt-cv" not in serialized_str
    for opt in payload["options"]:  # type: ignore[union-attr]
        assert set(opt.keys()) == {"label", "option_id", "text"}

    # Mutating serialized payload does not mutate PresentedQuestion
    payload["source_ids"].append("tampered")  # type: ignore[union-attr]
    assert pres.source_ids == ["src-rfc8446"]


def test_source_freshness_ttl_boundaries_and_stale_fail_closed():
    now = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
    sources = {
        "s-exact": SourceRecord("s-exact", "Exact TTL", ttl_days=30, verified_at=now - timedelta(days=30), verified=True),
        "s-stale": SourceRecord("s-stale", "Stale", ttl_days=30, verified_at=now - timedelta(days=30, seconds=1), verified=True),
        "s-badttl": SourceRecord("s-badttl", "Zero TTL", ttl_days=0, verified_at=now, verified=True),
        "s-naive": SourceRecord("s-naive", "Naive TS", ttl_days=10, verified_at=datetime(2026, 6, 25, 12, 0), verified=True),
    }

    assert evaluate_source("s-exact", sources, now).status == FreshnessStatus.FRESH
    v_stale = evaluate_source("s-stale", sources, now)
    assert v_stale.status == FreshnessStatus.STALE
    assert v_stale.age_days is not None and v_stale.age_days > 30.0

    with pytest.raises(FreshnessError):
        evaluate_source("s-badttl", sources, now)
    with pytest.raises(FreshnessError):
        evaluate_source("s-naive", sources, now)
    with pytest.raises(FreshnessError):
        evaluate_source("s-exact", sources, datetime(2026, 7, 1, 12, 0))  # naive now


def test_missing_unverified_future_and_empty_sources_fail_closed():
    now = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
    sources = {
        "s-unver": SourceRecord("s-unver", "Unverified", ttl_days=30, verified_at=now - timedelta(days=1), verified=False),
        "s-nodate": SourceRecord("s-nodate", "No Date", ttl_days=30, verified_at=None, verified=True),
        "s-future": SourceRecord("s-future", "Future", ttl_days=30, verified_at=now + timedelta(hours=2), verified=True),
    }

    assert evaluate_source("s-absent", sources, now).status == FreshnessStatus.MISSING
    assert evaluate_source("s-unver", sources, now).status == FreshnessStatus.UNVERIFIED
    assert evaluate_source("s-nodate", sources, now).status == FreshnessStatus.UNVERIFIED
    assert evaluate_source("s-future", sources, now).status == FreshnessStatus.UNVERIFIED

    ok_empty, verdicts_empty = evaluate_sources([], sources, now)
    assert ok_empty is False
    assert verdicts_empty == {}


def test_prerequisite_dag_cycle_and_unknown_topic_fail_closed():
    now = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
    src = [SourceRecord("s1", "Ref", ttl_days=30, verified_at=now, verified=True)]

    # Self-loop
    with pytest.raises(CycleError):
        MasteryEngine([TopicSpec("a", "A", prerequisites=["a"], source_ids=["s1"])], src)

    # 3-node cycle
    with pytest.raises(CycleError):
        MasteryEngine(
            [
                TopicSpec("a", "A", prerequisites=["c"], source_ids=["s1"]),
                TopicSpec("b", "B", prerequisites=["a"], source_ids=["s1"]),
                TopicSpec("c", "C", prerequisites=["b"], source_ids=["s1"]),
            ],
            src,
        )

    # Unknown prerequisite
    with pytest.raises(UnknownTopicError):
        MasteryEngine([TopicSpec("a", "A", prerequisites=["missing"], source_ids=["s1"])], src)

    eng = MasteryEngine([TopicSpec("a", "A", prerequisites=[], source_ids=["s1"])], src)
    with pytest.raises(UnknownTopicError):
        eng.evaluate_topic("ghost", now)


def test_transitive_prerequisite_gating_locks_downstream_topic():
    now = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
    src = [SourceRecord("s1", "Core Ref", ttl_days=30, verified_at=now - timedelta(days=1), verified=True)]
    topics = [
        TopicSpec("t1", "Basics", prerequisites=[], source_ids=["s1"], min_score=0.8, min_attempts=2),
        TopicSpec("t2", "Intermediate", prerequisites=["t1"], source_ids=["s1"], min_score=0.8, min_attempts=2),
        TopicSpec("t3", "Advanced", prerequisites=["t2"], source_ids=["s1"], min_score=0.8, min_attempts=2),
    ]
    eng = MasteryEngine(topics, src)
    # Give perfect scores to t2 and t3, but leave t1 unmastered
    for tid in ("t2", "t3"):
        eng.record_attempt(EvidenceAttempt(f"{tid}-1", tid, 1.0, now - timedelta(hours=3)))
        eng.record_attempt(EvidenceAttempt(f"{tid}-2", tid, 1.0, now - timedelta(hours=1)))

    r3_locked = eng.evaluate_topic("t3", now)
    assert r3_locked.status == MasteryStatus.LOCKED
    assert r3_locked.passed is False
    assert r3_locked.prereq_statuses["t2"] == MasteryStatus.LOCKED
    assert r3_locked.blocking_reasons

    # Now master t1 -> t2 and t3 unlock to MASTERED
    eng.record_attempt(EvidenceAttempt("t1-1", "t1", 0.9, now - timedelta(hours=4)))
    eng.record_attempt(EvidenceAttempt("t1-2", "t1", 0.95, now - timedelta(hours=2)))
    r3_open = eng.evaluate_topic("t3", now)
    assert r3_open.status == MasteryStatus.MASTERED
    assert r3_open.passed is True
    assert r3_open.prereq_statuses["t2"] == MasteryStatus.MASTERED


def test_stale_or_missing_source_blocks_mastery_promotion():
    now = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
    sources = [
        SourceRecord("s-stale", "Old Spec", ttl_days=14, verified_at=now - timedelta(days=20), verified=True),
        SourceRecord("s-fresh", "Fresh Spec", ttl_days=14, verified_at=now - timedelta(days=2), verified=True),
    ]
    topics = [
        TopicSpec("t-stale", "Stale Topic", prerequisites=[], source_ids=["s-stale"], min_score=0.8, min_attempts=1),
        TopicSpec("t-missing", "Missing Src", prerequisites=[], source_ids=["s-none"], min_score=0.8, min_attempts=1),
        TopicSpec("t-empty", "Ungrounded", prerequisites=[], source_ids=[], min_score=0.8, min_attempts=1),
        TopicSpec("t-ok", "Fresh Topic", prerequisites=[], source_ids=["s-fresh"], min_score=0.8, min_attempts=1),
    ]
    eng = MasteryEngine(topics, sources)
    for tid in ("t-stale", "t-missing", "t-empty", "t-ok"):
        eng.record_attempt(EvidenceAttempt(f"a-{tid}", tid, 1.0, now - timedelta(hours=1)))

    assert eng.evaluate_topic("t-stale", now).status == MasteryStatus.BLOCKED_STALE_SOURCE
    assert eng.evaluate_topic("t-stale", now).passed is False
    assert eng.evaluate_topic("t-missing", now).status == MasteryStatus.BLOCKED_STALE_SOURCE
    assert eng.evaluate_topic("t-empty", now).status == MasteryStatus.BLOCKED_STALE_SOURCE
    assert eng.evaluate_topic("t-ok", now).status == MasteryStatus.MASTERED


def test_transitive_stale_prereq_source_locks_dependent_topic():
    t_ver = datetime(2026, 6, 1, 0, 0, tzinfo=UTC)
    sources = [
        SourceRecord("s-short", "Short TTL", ttl_days=10, verified_at=t_ver, verified=True),
        SourceRecord("s-long", "Long TTL", ttl_days=60, verified_at=t_ver, verified=True),
    ]
    topics = [
        TopicSpec("t1", "Prereq", prerequisites=[], source_ids=["s-short"], min_score=0.8, min_attempts=1),
        TopicSpec("t2", "Dependent", prerequisites=["t1"], source_ids=["s-long"], min_score=0.8, min_attempts=1),
    ]
    eng = MasteryEngine(topics, sources)
    eng.record_attempt(EvidenceAttempt("a1", "t1", 0.95, t_ver + timedelta(days=1)))
    eng.record_attempt(EvidenceAttempt("a2", "t2", 0.95, t_ver + timedelta(days=2)))

    # Day 5: both sources fresh -> t2 is MASTERED
    assert eng.evaluate_topic("t2", t_ver + timedelta(days=5)).status == MasteryStatus.MASTERED

    # Day 15: s-short expired -> t1 is BLOCKED_STALE_SOURCE -> t2 fails closed to LOCKED
    r_t2_late = eng.evaluate_topic("t2", t_ver + timedelta(days=15))
    assert r_t2_late.status == MasteryStatus.LOCKED
    assert r_t2_late.passed is False
    assert r_t2_late.prereq_statuses["t1"] == MasteryStatus.BLOCKED_STALE_SOURCE


def test_evidence_rules_min_attempts_mean_latest_and_future_attempts():
    now = datetime(2026, 7, 10, 12, 0, tzinfo=UTC)
    sources = [SourceRecord("s1", "Ref", ttl_days=30, verified_at=now - timedelta(days=1), verified=True)]
    topics = [TopicSpec("t1", "Topic", prerequisites=[], source_ids=["s1"], min_score=0.8, min_attempts=2)]
    eng = MasteryEngine(topics, sources)

    # 1 attempt at 1.0 is insufficient (min_attempts=2)
    eng.record_attempt(EvidenceAttempt("a1", "t1", 1.0, now - timedelta(days=2)))
    assert eng.evaluate_topic("t1", now).status == MasteryStatus.IN_PROGRESS

    # Future attempt (recorded_at > now) must be ignored at `now`
    eng.record_attempt(EvidenceAttempt("a-future", "t1", 1.0, now + timedelta(hours=1)))
    assert eng.evaluate_topic("t1", now).status == MasteryStatus.IN_PROGRESS

    # Latest attempt fails (< 0.8) even though mean is 0.85 -> still IN_PROGRESS
    eng.record_attempt(EvidenceAttempt("a2", "t1", 0.70, now - timedelta(days=1)))
    assert eng.evaluate_topic("t1", now).status == MasteryStatus.IN_PROGRESS

    # Passing recovery attempt brings both mean (>=0.8) and latest (>=0.8) over threshold -> MASTERED
    eng.record_attempt(EvidenceAttempt("a3", "t1", 0.90, now - timedelta(hours=2)))
    assert eng.evaluate_topic("t1", now).status == MasteryStatus.MASTERED

    # Duplicate attempt_id and out-of-range score rejected
    with pytest.raises(ValidationError):
        eng.record_attempt(EvidenceAttempt("a1", "t1", 0.9, now))
    with pytest.raises(ValidationError):
        eng.record_attempt(EvidenceAttempt("a-bad", "t1", 1.2, now))


def test_audit_receipt_sha256_integrity_and_tamper_detection():
    now = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
    sources = [SourceRecord("s1", "Ref", ttl_days=30, verified_at=now - timedelta(days=1), verified=True)]
    topics = [TopicSpec("t1", "Topic", prerequisites=[], source_ids=["s1"], min_score=0.8, min_attempts=1)]
    eng = MasteryEngine(topics, sources)
    eng.record_attempt(EvidenceAttempt("a1", "t1", 0.9, now - timedelta(hours=1)))

    rcpt = eng.evaluate_topic("t1", now)
    assert len(rcpt.receipt_sha256) == 64
    assert verify_receipt(rcpt) is True

    # Tampering any field must invalidate receipt verification
    rcpt.passed = False
    assert verify_receipt(rcpt) is False
    rcpt.passed = True
    rcpt.evidence_summary["mean_score"] = 0.0
    assert verify_receipt(rcpt) is False


def test_immutable_deep_copy_isolation_on_inputs_receipts_and_audit_log():
    now = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
    src = SourceRecord("s1", "Ref", ttl_days=30, verified_at=now - timedelta(days=1), verified=True)
    topic = TopicSpec("t1", "Topic", prerequisites=[], source_ids=["s1"], min_score=0.8, min_attempts=1)
    eng = MasteryEngine([topic], [src])

    # Mutate caller input objects after engine construction
    src.verified = False
    topic.min_score = 0.0
    att = EvidenceAttempt("a1", "t1", 0.95, now - timedelta(hours=1), question_ids=["q1"])
    eng.record_attempt(att)
    att.score = 0.0

    rcpt = eng.evaluate_topic("t1", now)
    assert rcpt.status == MasteryStatus.MASTERED
    assert rcpt.evidence_summary["mean_score"] == 0.95

    # Mutate returned receipt and audit_log copy -> engine's internal audit log stays intact & verified
    rcpt.status = MasteryStatus.LOCKED
    rcpt.blocking_reasons.append("injected")
    rcpt.evidence_summary["mean_score"] = 0.0

    log = eng.get_audit_log()
    assert len(log) == 1
    assert log[0].status == MasteryStatus.MASTERED
    assert log[0].blocking_reasons == []
    assert verify_receipt(log[0]) is True

    log[0].passed = False
    assert eng.get_audit_log()[0].passed is True
