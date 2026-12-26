from datetime import datetime, timedelta, timezone

from study_fsrs import CardState, Rating, StudyScheduler


def test_add_and_review_single_card_good():
    sched = StudyScheduler()
    card = sched.add_card("c-01", "topic-networks")
    assert card.state == CardState.NEW

    t0 = datetime(2026, 5, 1, 9, 0, tzinfo=timezone.utc)
    res = sched.record_review("c-01", Rating.GOOD, t0, event_id="ev-1")
    assert res.card.state == CardState.REVIEW
    assert res.card.reps == 1
    assert res.next_due_at > t0


def test_due_queue_returns_due_card():
    sched = StudyScheduler()
    sched.add_card("c-01", "topic-networks")
    t0 = datetime(2026, 5, 1, 9, 0, tzinfo=timezone.utc)
    res = sched.record_review("c-01", Rating.GOOD, t0, event_id="ev-1")

    later = res.next_due_at + timedelta(hours=1)
    queue = sched.due_queue(later)
    assert len(queue) == 1
    assert queue[0].card_id == "c-01"
    assert queue[0].overdue_days > 0
