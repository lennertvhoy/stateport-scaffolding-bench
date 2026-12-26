from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone

import pytest

from study_fsrs import (
    DEFAULT_WEIGHTS,
    FSRS_DECAY,
    FSRS_FACTOR,
    CardNotFoundError,
    CardState,
    CorruptLedgerError,
    DailyLimits,
    DuplicateCardError,
    InvalidRatingError,
    Rating,
    StudyScheduler,
    TimestampError,
    deterministic_fuzz_interval,
    initial_difficulty,
    initial_stability,
    next_interval_days,
    next_recall_stability,
    retrievability,
    same_day_stability,
)

UTC = timezone.utc


def test_fsrs5_initial_stability_difficulty_and_rating_monotonicity():
    s_again = initial_stability(Rating.AGAIN)
    s_hard = initial_stability(Rating.HARD)
    s_good = initial_stability(Rating.GOOD)
    s_easy = initial_stability(Rating.EASY)
    assert math.isclose(s_again, DEFAULT_WEIGHTS[0], rel_tol=1e-6)
    assert math.isclose(s_hard, DEFAULT_WEIGHTS[1], rel_tol=1e-6)
    assert math.isclose(s_good, DEFAULT_WEIGHTS[2], rel_tol=1e-6)
    assert math.isclose(s_easy, DEFAULT_WEIGHTS[3], rel_tol=1e-6)
    assert s_again < s_hard < s_good < s_easy

    d_again = initial_difficulty(Rating.AGAIN)
    d_hard = initial_difficulty(Rating.HARD)
    d_good = initial_difficulty(Rating.GOOD)
    d_easy = initial_difficulty(Rating.EASY)
    assert 1.0 <= d_easy < d_good < d_hard < d_again <= 10.0

    # Higher rating on new card yields longer scheduled interval
    sched = StudyScheduler()
    t0 = datetime(2026, 6, 1, 8, 0, tzinfo=UTC)
    intervals = []
    for i, r in enumerate((Rating.AGAIN, Rating.HARD, Rating.GOOD, Rating.EASY)):
        cid = f"c-{i}"
        sched.add_card(cid, "topic-a")
        res = sched.record_review(cid, r, t0, event_id=f"e-{i}")
        intervals.append(res.interval_days)
    assert intervals[0] < intervals[1] < intervals[2] < intervals[3]


def test_forgetting_curve_retrievability_and_recall_stability_growth():
    s0 = DEFAULT_WEIGHTS[2]  # GOOD initial stability ~ 3.173
    assert math.isclose(retrievability(0.0, s0), 1.0, rel_tol=1e-9)
    assert retrievability(5.0, 0.0) == 0.0
    r_at_s = retrievability(s0, s0)
    expected_r = (1.0 + FSRS_FACTOR) ** FSRS_DECAY
    assert math.isclose(r_at_s, expected_r, rel_tol=1e-6)
    assert math.isclose(r_at_s, 0.9, abs_tol=1e-4)

    d0 = initial_difficulty(Rating.GOOD)
    s_hard = next_recall_stability(d0, s0, r_at_s, Rating.HARD)
    s_good = next_recall_stability(d0, s0, r_at_s, Rating.GOOD)
    s_easy = next_recall_stability(d0, s0, r_at_s, Rating.EASY)
    assert s0 < s_hard < s_good < s_easy


def test_interval_clamping_and_deterministic_sha256_fuzz():
    # Lower and upper interval clamping
    assert next_interval_days(0.05, desired_retention=0.9, max_interval_days=365) == 1.0
    assert next_interval_days(5000.0, desired_retention=0.9, max_interval_days=180) == 180.0

    # Below 2.5 days: no fuzz applied
    assert deterministic_fuzz_interval(2.0, "c-01", 1, enable_fuzz=True) == 2.0
    # Disabled fuzz: exact rounded value
    assert deterministic_fuzz_interval(30.0, "c-01", 3, enable_fuzz=False) == 30.0

    # Enabled fuzz: deterministic for identical (card_id, reps), varies across cards, stays within +-5%
    f1 = deterministic_fuzz_interval(40.0, "c-alpha", 4, enable_fuzz=True, max_interval_days=365)
    f2 = deterministic_fuzz_interval(40.0, "c-alpha", 4, enable_fuzz=True, max_interval_days=365)
    assert f1 == f2
    samples = {
        deterministic_fuzz_interval(40.0, f"c-{k}", 4, enable_fuzz=True, max_interval_days=365)
        for k in range(25)
    }
    assert len(samples) >= 15
    for val in samples:
        assert 38.0 <= val <= 42.0

    # Respects max_interval_days upper bound even with positive fuzz
    for k in range(20):
        bounded = deterministic_fuzz_interval(100.0, f"cap-{k}", 2, enable_fuzz=True, max_interval_days=100)
        assert 95.0 <= bounded <= 100.0


def test_lapse_and_relearning_state_transitions():
    sched = StudyScheduler(enable_fuzz=True)
    sched.add_card("c-01", "topic-sec")
    t0 = datetime(2026, 6, 1, 9, 0, tzinfo=UTC)

    r1 = sched.record_review("c-01", Rating.GOOD, t0, event_id="e1")
    assert r1.card.state == CardState.REVIEW
    pre_lapse_s = r1.card.stability

    # 5 days later -> lapse with AGAIN
    t1 = t0 + timedelta(days=5)
    r2 = sched.record_review("c-01", Rating.AGAIN, t1, event_id="e2")
    assert r2.card.state == CardState.RELEARNING
    assert r2.card.lapses == 1
    assert r2.card.stability <= pre_lapse_s
    assert math.isclose(r2.interval_days, 10.0 / 1440.0, rel_tol=1e-6)
    assert r2.fuzzed_interval_days == r2.interval_days  # no fuzz on sub-day step

    # 15 minutes later -> graduate back to REVIEW with GOOD
    t2 = t1 + timedelta(minutes=15)
    r3 = sched.record_review("c-01", Rating.GOOD, t2, event_id="e3")
    assert r3.card.state == CardState.REVIEW
    assert r3.card.lapses == 1
    assert r3.card.reps == 3
    assert r3.interval_days >= 1.0


def test_new_card_learning_and_same_day_stability_update():
    sched = StudyScheduler()
    sched.add_card("c-01", "topic-net")
    t0 = datetime(2026, 6, 2, 10, 0, tzinfo=UTC)

    r1 = sched.record_review("c-01", Rating.AGAIN, t0, event_id="e1")
    assert r1.card.state == CardState.LEARNING
    assert r1.card.lapses == 0  # NEW -> LEARNING is not a lapse
    assert math.isclose(r1.interval_days, 10.0 / 1440.0, rel_tol=1e-6)
    s1 = r1.card.stability

    # Same-day follow-up 20 minutes later uses same_day_stability formula
    t1 = t0 + timedelta(minutes=20)
    r2 = sched.record_review("c-01", Rating.GOOD, t1, event_id="e2")
    assert r2.card.state == CardState.REVIEW
    expected_s2 = same_day_stability(s1, Rating.GOOD)
    assert math.isclose(r2.card.stability, expected_s2, rel_tol=1e-6)


def test_naive_and_out_of_order_timestamps_fail_closed(tmp_path):
    ledger_file = tmp_path / "reviews.jsonl"
    sched = StudyScheduler(ledger_file)
    sched.add_card("c-01", "topic-os")

    # Naive datetime rejected
    with pytest.raises(TimestampError):
        sched.record_review("c-01", Rating.GOOD, datetime(2026, 6, 1, 9, 0), event_id="bad-1")
    # Offset-less ISO string rejected
    with pytest.raises(TimestampError):
        sched.record_review("c-01", Rating.GOOD, "2026-06-01T09:00:00", event_id="bad-2")
    assert sched.get_card("c-01").reps == 0
    assert not ledger_file.exists()

    # Valid review at t1
    t1 = datetime(2026, 6, 5, 12, 0, tzinfo=UTC)
    sched.record_review("c-01", Rating.GOOD, t1, event_id="ok-1")

    # Out-of-order earlier timestamp fails closed with zero mutation
    t_earlier = t1 - timedelta(seconds=1)
    with pytest.raises(TimestampError):
        sched.record_review("c-01", Rating.GOOD, t_earlier, event_id="bad-3")
    assert sched.get_card("c-01").reps == 1
    assert len(sched.ledger.load_events()) == 1


def test_due_queue_deterministic_ordering_overdue_due_card_id():
    sched = StudyScheduler()
    for cid in ("c-z", "c-a", "c-m", "c-tie-b", "c-tie-a", "c-future"):
        sched.add_card(cid, "topic-db")

    t0 = datetime(2026, 6, 1, 0, 0, tzinfo=UTC)
    # Create review cards with distinct due times, exact tie, and a future card
    sched.record_review("c-tie-b", Rating.GOOD, t0, event_id="e1")
    sched.record_review("c-tie-a", Rating.GOOD, t0, event_id="e2")
    # Most overdue: reviewed 2 days earlier -> earlier due_at
    sched.record_review("c-m", Rating.GOOD, t0 - timedelta(days=2), event_id="e3")
    # Future card: EASY gives ~15+ day interval
    sched.record_review("c-future", Rating.EASY, t0, event_id="e4")
    # Leave c-z and c-a as NEW

    now = t0 + timedelta(days=5)
    queue = sched.due_queue(now)
    ids = [e.card_id for e in queue]
    assert "c-future" not in ids
    # Order: most overdue review first (c-m), then tie broken by card_id (c-tie-a, c-tie-b), then NEW sorted (c-a, c-z)
    assert ids == ["c-m", "c-tie-a", "c-tie-b", "c-a", "c-z"]
    assert [e.is_new for e in queue] == [False, False, False, True, True]


def test_daily_new_and_review_cap_enforcement_with_same_day_usage():
    limits = DailyLimits(max_new=2, max_reviews=2)
    sched = StudyScheduler(daily_limits=limits)
    for i in range(1, 7):
        sched.add_card(f"c-{i:02d}", "topic-algo")

    day1 = datetime(2026, 6, 1, 8, 0, tzinfo=UTC)
    # Introduce c-01..c-03 on day 1 so they become review cards due by day 10
    for i in range(1, 4):
        sched.record_review(f"c-{i:02d}", Rating.GOOD, day1, event_id=f"d1-{i}")

    day10 = datetime(2026, 6, 10, 9, 0, tzinfo=UTC)
    # Before any day10 activity: 3 due reviews (cap 2) + 3 new cards (cap 2) => 4 total
    q_before = sched.due_queue(day10)
    assert [e.card_id for e in q_before] == ["c-01", "c-02", "c-04", "c-05"]

    # Complete 1 review (c-01) and 1 new introduction (c-04) on day10
    sched.record_review("c-01", Rating.GOOD, day10, event_id="d10-rev1")
    sched.record_review("c-04", Rating.GOOD, day10 + timedelta(minutes=5), event_id="d10-new1")

    # Remaining day10 quota: 1 review + 1 new
    q_mid = sched.due_queue(day10 + timedelta(minutes=10))
    assert [e.card_id for e in q_mid] == ["c-02", "c-05"]

    # Complete remaining quota -> empty queue for rest of day10
    sched.record_review("c-02", Rating.GOOD, day10 + timedelta(minutes=15), event_id="d10-rev2")
    sched.record_review("c-05", Rating.GOOD, day10 + timedelta(minutes=20), event_id="d10-new2")
    assert sched.due_queue(day10 + timedelta(hours=1)) == []

    # Next UTC day resets caps
    day11 = datetime(2026, 6, 11, 0, 5, tzinfo=UTC)
    q_next = sched.due_queue(day11)
    assert [e.card_id for e in q_next] == ["c-03", "c-06"]


def test_idempotent_event_replay_and_conflicting_event_id_rejection(tmp_path):
    ledger_file = tmp_path / "reviews.jsonl"
    sched = StudyScheduler(ledger_file)
    sched.add_card("c-01", "topic-linux")
    t0 = datetime(2026, 6, 1, 10, 0, tzinfo=UTC)

    res1 = sched.record_review("c-01", Rating.GOOD, t0, event_id="idem-1")
    res2 = sched.record_review("c-01", Rating.GOOD, t0, event_id="idem-1")
    assert res1.card == res2.card
    assert sched.get_card("c-01").reps == 1
    assert len(ledger_file.read_text(encoding="utf-8").splitlines()) == 1

    # Conflicting payload with same event_id MUST fail closed
    with pytest.raises(CorruptLedgerError):
        sched.record_review("c-01", Rating.EASY, t0, event_id="idem-1")
    assert sched.get_card("c-01").reps == 1


def test_ledger_persistence_and_exact_replay_equivalence(tmp_path):
    ledger_file = tmp_path / "reviews.jsonl"
    s1 = StudyScheduler(ledger_file, enable_fuzz=True)
    for cid in ("c-1", "c-2"):
        s1.add_card(cid, "topic-k8s")

    t0 = datetime(2026, 6, 1, 8, 0, tzinfo=UTC)
    s1.record_review("c-1", Rating.GOOD, t0, event_id="e1")
    s1.record_review("c-2", Rating.AGAIN, t0 + timedelta(minutes=5), event_id="e2")
    s1.record_review("c-2", Rating.GOOD, t0 + timedelta(minutes=25), event_id="e3")
    s1.record_review("c-1", Rating.AGAIN, t0 + timedelta(days=4), event_id="e4")
    s1.record_review("c-1", Rating.EASY, t0 + timedelta(days=4, minutes=20), event_id="e5")

    # Fresh scheduler instance reloads & replays deterministically
    s2 = StudyScheduler(ledger_file, enable_fuzz=True)
    for cid in ("c-1", "c-2"):
        s2.add_card(cid, "topic-k8s")
    replayed = s2.replay_from_ledger()
    assert replayed == 5
    for cid in ("c-1", "c-2"):
        assert s2.get_card(cid) == s1.get_card(cid)


def test_ledger_corruption_tampering_and_unknown_card_fail_closed(tmp_path):
    ledger_file = tmp_path / "reviews.jsonl"
    s1 = StudyScheduler(ledger_file)
    s1.add_card("c-1", "topic-sec")
    t0 = datetime(2026, 6, 1, 8, 0, tzinfo=UTC)
    s1.record_review("c-1", Rating.GOOD, t0, event_id="e1")
    s1.record_review("c-1", Rating.GOOD, t0 + timedelta(days=4), event_id="e2")

    # Tamper rating on line 1 without updating hash chain -> CorruptLedgerError
    lines = ledger_file.read_text(encoding="utf-8").splitlines()
    row0 = json.loads(lines[0])
    row0["rating"] = int(Rating.EASY)
    tampered = tmp_path / "tampered.jsonl"
    tampered.write_text(json.dumps(row0) + "\n" + lines[1] + "\n", encoding="utf-8")
    with pytest.raises(CorruptLedgerError):
        StudyScheduler(tampered)

    # Truncated JSON line -> CorruptLedgerError
    trunc = tmp_path / "trunc.jsonl"
    trunc.write_text(lines[0] + "\n{\"event_id\": \"broken", encoding="utf-8")
    with pytest.raises(CorruptLedgerError):
        StudyScheduler(trunc)

    # Valid ledger replayed into scheduler missing card -> CorruptLedgerError
    s_missing = StudyScheduler(ledger_file)
    with pytest.raises(CorruptLedgerError):
        s_missing.replay_from_ledger()


def test_card_immutability_and_invalid_rating_fail_closed():
    sched = StudyScheduler()
    card = sched.add_card("c-1", "topic-py")
    card.reps = 999
    card.stability = 999.0
    assert sched.get_card("c-1").reps == 0
    assert sched.get_card("c-1").stability == 0.0

    with pytest.raises(DuplicateCardError):
        sched.add_card("c-1", "topic-py")
    with pytest.raises(CardNotFoundError):
        sched.get_card("nope")
    with pytest.raises(InvalidRatingError):
        sched.record_review("c-1", 99, datetime(2026, 6, 1, 8, 0, tzinfo=UTC))  # type: ignore[arg-type]
