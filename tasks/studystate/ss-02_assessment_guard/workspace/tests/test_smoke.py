from datetime import datetime, timedelta, timezone

from study_assess import (
    EvidenceAttempt,
    MasteryEngine,
    MasteryStatus,
    OptionItem,
    QuestionSpec,
    SourceRecord,
    TopicSpec,
    grade_response,
    present_question,
)

UTC = timezone.utc


def test_present_and_grade_single_question():
    q = QuestionSpec(
        question_id="q-net-1",
        topic_id="t-subnet",
        prompt="Which prefix length gives 62 usable IPv4 host addresses?",
        options=[
            OptionItem("opt-a", "/26", is_correct=True),
            OptionItem("opt-b", "/27", is_correct=False),
            OptionItem("opt-c", "/28", is_correct=False),
            OptionItem("opt-d", "/25", is_correct=False),
        ],
        source_ids=["src-rfc"],
    )
    presented = present_question(q, seed="session-1")
    assert len(presented.options) == 4
    correct_label = next(o.label for o in presented.options if o.option_id == "opt-a")
    ok, resolved = grade_response(q, presented, chosen_label=correct_label)
    assert ok is True
    assert resolved == "opt-a"


def test_single_topic_mastery_with_fresh_source():
    now = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)
    src = SourceRecord(
        source_id="src-rfc",
        title="IPv4 Subnetting Reference",
        ttl_days=30,
        verified_at=now - timedelta(days=5),
        verified=True,
    )
    topic = TopicSpec(
        topic_id="t-subnet",
        title="IPv4 Subnetting",
        prerequisites=[],
        source_ids=["src-rfc"],
        min_score=0.8,
        min_attempts=2,
    )
    engine = MasteryEngine([topic], [src])
    engine.record_attempt(EvidenceAttempt("att-1", "t-subnet", 0.9, now - timedelta(days=2)))
    engine.record_attempt(EvidenceAttempt("att-2", "t-subnet", 0.95, now - timedelta(days=1)))
    receipt = engine.evaluate_topic("t-subnet", now)
    assert receipt.status == MasteryStatus.MASTERED
    assert receipt.passed is True
