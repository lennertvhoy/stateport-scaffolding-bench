from datetime import datetime, timezone

import pytest

from quota_engine import (
    QuotaPolicy,
    ReservationConflictError,
    ReservationStateError,
    UsageLedger,
)


def test_smoke_reserve_commit_and_release(tmp_path):
    now = [datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc)]
    ledger = UsageLedger(tmp_path / "quota.sqlite3", clock=lambda: now[0])
    policy = QuotaPolicy(runs_per_day=2, monthly_euro_estimate=10.0)

    r1 = ledger.reserve("res-1", "subj-a", "run", policy, estimated_cost=4.0)
    assert r1.allowed is True
    assert r1.idempotent is False
    assert r1.reservation.status == "active"

    # Idempotent replay with identical binding succeeds.
    r1_dup = ledger.reserve("res-1", "subj-a", "run", policy, estimated_cost=4.0)
    assert r1_dup.idempotent is True

    # Conflicting binding fails closed.
    with pytest.raises(ReservationConflictError):
        ledger.reserve("res-1", "subj-a", "run", policy, estimated_cost=5.0)

    # Commit replaces estimate with actual cost.
    c1 = ledger.commit("res-1", actual_cost=2.5)
    assert c1.reservation.status == "committed"
    assert ledger.snapshot("subj-a").monthly_euro_estimate == pytest.approx(2.5)

    # Reserve and release frees quota.
    r2 = ledger.reserve("res-2", "subj-a", "run", policy, estimated_cost=3.0)
    assert r2.allowed is True
    rel = ledger.release("res-2")
    assert rel.reservation.status == "released"
    assert ledger.snapshot("subj-a").runs_today == 1

    with pytest.raises(ReservationStateError):
        ledger.commit("res-2", actual_cost=1.0)
