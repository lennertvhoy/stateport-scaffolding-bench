from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import math

import pytest

from quota_engine import (
    QuotaPolicy,
    ReservationConflictError,
    ReservationStateError,
    UsageLedger,
    UsageLedgerError,
)


def test_ttl_parameter_validation(tmp_path):
    for bad in (0, -1, -0.5, True, False, float("nan"), float("inf"), "60"):
        with pytest.raises(UsageLedgerError):
            UsageLedger(tmp_path / "bad.sqlite3", reservation_ttl_seconds=bad)  # type: ignore[arg-type]


def test_none_ttl_never_expires_active_reservations(tmp_path):
    now = [datetime(2026, 6, 1, 0, 0, 0, tzinfo=timezone.utc)]
    ledger = UsageLedger(tmp_path / "no_ttl.sqlite3", clock=lambda: now[0])
    policy = QuotaPolicy(runs_per_day=1, monthly_euro_estimate=5.0)

    assert ledger.reserve("r1", "s1", "run", policy, estimated_cost=5.0).allowed is True
    now[0] += timedelta(hours=12)
    assert ledger.expire_stale() == 0
    assert ledger.get("r1").status == "active"
    assert ledger.reserve("r2", "s1", "run", policy, estimated_cost=1.0).allowed is False


def test_exact_ttl_boundary_and_atomic_reclaim_in_reserve(tmp_path):
    t0 = datetime(2026, 6, 1, 10, 0, 0, tzinfo=timezone.utc)
    now = [t0]
    ledger = UsageLedger(
        tmp_path / "ttl.sqlite3",
        clock=lambda: now[0],
        reservation_ttl_seconds=60.0,
    )
    policy = QuotaPolicy(runs_per_day=1, monthly_euro_estimate=5.0)

    r1 = ledger.reserve("r1", "tenant-1", "run", policy, estimated_cost=5.0)
    assert r1.allowed is True
    assert r1.reservation.status == "active"

    # Just before TTL (59.999s): still active, quota remains blocked.
    now[0] = t0 + timedelta(seconds=59, milliseconds=999)
    denied = ledger.reserve("r-early", "tenant-1", "run", policy, estimated_cost=1.0)
    assert denied.allowed is False
    assert denied.reservation.status == "denied"
    assert ledger.get("r1").status == "active"

    # Exact TTL boundary (60.0s): reserve() atomically expires r1 inside BEGIN IMMEDIATE and admits r2.
    now[0] = t0 + timedelta(seconds=60)
    r2 = ledger.reserve("r2", "tenant-1", "run", policy, estimated_cost=4.0)
    assert r2.allowed is True
    assert r2.reservation.status == "active"
    assert r2.reservation.usage_before.runs_today == 0
    assert r2.reservation.usage_before.monthly_euro_estimate == pytest.approx(0.0)

    r1_after = ledger.get("r1")
    assert r1_after is not None
    assert r1_after.status == "expired"
    assert r1_after.actual_cost is None
    assert r1_after.terminal_at is not None


def test_commit_and_release_fail_closed_after_expiry(tmp_path):
    t0 = datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
    now = [t0]
    ledger = UsageLedger(
        tmp_path / "fail_closed.sqlite3",
        clock=lambda: now[0],
        reservation_ttl_seconds=30.0,
    )
    policy = QuotaPolicy(runs_per_day=5, monthly_euro_estimate=20.0)

    assert ledger.reserve("a", "s1", "run", policy, estimated_cost=2.0).allowed is True
    assert ledger.reserve("b", "s1", "run", policy, estimated_cost=2.0).allowed is True

    now[0] = t0 + timedelta(seconds=31)
    with pytest.raises(ReservationStateError):
        ledger.commit("a", actual_cost=1.5)
    with pytest.raises(ReservationStateError):
        ledger.release("b")

    assert ledger.get("a").status == "expired"
    assert ledger.get("b").status == "expired"
    snap = ledger.snapshot("s1")
    assert snap.runs_today == 0
    assert snap.monthly_euro_estimate == pytest.approx(0.0)


def test_expired_idempotent_replay_and_conflict(tmp_path):
    t0 = datetime(2026, 6, 1, 14, 0, 0, tzinfo=timezone.utc)
    now = [t0]
    ledger = UsageLedger(
        tmp_path / "idempotent.sqlite3",
        clock=lambda: now[0],
        reservation_ttl_seconds=15.0,
    )
    policy = QuotaPolicy(runs_per_day=2, monthly_euro_estimate=10.0)

    ledger.reserve("r-idem", "s1", "run", policy, estimated_cost=3.0)
    now[0] = t0 + timedelta(seconds=20)

    # Replay same id + matching immutable inputs returns idempotent outcome with expired status.
    replay = ledger.reserve("r-idem", "s1", "run", policy, estimated_cost=3.0)
    assert replay.idempotent is True
    assert replay.reservation.status == "expired"

    # Replay same id + mismatched inputs still fails closed with ReservationConflictError.
    with pytest.raises(ReservationConflictError):
        ledger.reserve("r-idem", "s1", "run", policy, estimated_cost=9.0)


def test_expire_stale_count_and_terminal_statuses_preserved(tmp_path):
    t0 = datetime(2026, 6, 1, 15, 0, 0, tzinfo=timezone.utc)
    now = [t0]
    ledger = UsageLedger(
        tmp_path / "terminals.sqlite3",
        clock=lambda: now[0],
        reservation_ttl_seconds=10.0,
    )
    policy = QuotaPolicy(runs_per_day=3, monthly_euro_estimate=10.0)

    ledger.reserve("committed-1", "s1", "run", policy, estimated_cost=2.0)
    ledger.commit("committed-1", actual_cost=1.5)
    ledger.reserve("released-1", "s1", "run", policy, estimated_cost=2.0)
    ledger.release("released-1")
    ledger.reserve("stale-1", "s1", "run", policy, estimated_cost=2.0)

    now[0] = t0 + timedelta(seconds=6)
    ledger.reserve("fresh-1", "s1", "run", policy, estimated_cost=2.0)

    now[0] = t0 + timedelta(seconds=11)
    assert ledger.expire_stale() == 1
    assert ledger.expire_stale() == 0  # idempotent second call

    assert ledger.get("committed-1").status == "committed"
    assert ledger.get("released-1").status == "released"
    assert ledger.get("stale-1").status == "expired"
    assert ledger.get("fresh-1").status == "active"

    snap = ledger.snapshot("s1")
    assert snap.runs_today == 2  # committed-1 + fresh-1
    assert snap.monthly_euro_estimate == pytest.approx(3.5)  # 1.5 + 2.0


def test_concurrent_reclaim_admits_at_most_limit(tmp_path):
    t0 = datetime(2026, 6, 1, 16, 0, 0, tzinfo=timezone.utc)
    now = [t0]
    db = tmp_path / "concurrent.sqlite3"
    policy = QuotaPolicy(runs_per_day=1, monthly_euro_estimate=10.0)

    seed = UsageLedger(db, clock=lambda: now[0], reservation_ttl_seconds=5.0)
    assert seed.reserve("stale-seed", "s1", "run", policy, estimated_cost=5.0).allowed is True

    now[0] = t0 + timedelta(seconds=6)

    def worker(idx: int) -> bool:
        worker_ledger = UsageLedger(db, clock=lambda: now[0], reservation_ttl_seconds=5.0)
        outcome = worker_ledger.reserve(f"w-{idx}", "s1", "run", policy, estimated_cost=5.0)
        return outcome.allowed

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(worker, range(6)))

    assert results.count(True) == 1
    assert results.count(False) == 5
    assert seed.get("stale-seed").status == "expired"
