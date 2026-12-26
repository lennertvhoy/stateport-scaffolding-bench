from datetime import datetime, timedelta, timezone
import json

import pytest

from approval_gate import ApprovalGate


def test_expiry_at_exact_boundary_blocks_approval_and_execution(tmp_path):
    t0 = datetime(2026, 7, 1, 10, 0, 0, tzinfo=timezone.utc)
    now = [t0]
    store = tmp_path / "approvals.json"
    gate = ApprovalGate(store, clock=lambda: now[0])

    # Create request expiring in 60s.
    req = gate.request(
        operation="deploy",
        capability="infra.write",
        instance_id="inst-1",
        expires_at=t0 + timedelta(seconds=60),
    )
    assert req.expires_at == "2026-07-01T10:01:00Z"
    assert req.to_dict()["expiresAt"] == "2026-07-01T10:01:00Z"
    assert gate.is_expired(req.id) is False

    # Just before expiry: not expired.
    now[0] = t0 + timedelta(seconds=59, microseconds=999999)
    assert gate.is_expired(req.id) is False

    # Exact boundary (now == expires_at): fail-closed!
    now[0] = t0 + timedelta(seconds=60)
    assert gate.is_expired(req.id) is True
    with pytest.raises(ValueError):
        gate.transition(req.id, "approved", "late approval")
    assert gate.get(req.id).status == "pending"

    # Cancellation of an expired pending request remains allowed and preserves expires_at.
    cancelled = gate.transition(req.id, "cancelled", "timed out")
    assert cancelled.status == "cancelled"
    assert cancelled.expires_at == "2026-07-01T10:01:00Z"


def test_approved_request_cannot_execute_after_expiry_and_persists_across_reload(tmp_path):
    t0 = datetime(2026, 7, 1, 12, 0, 0, tzinfo=timezone.utc)
    now = [t0]
    store = tmp_path / "approvals.json"
    gate = ApprovalGate(store, clock=lambda: now[0])

    req = gate.request(
        operation="rotate-key",
        capability="secrets.write",
        instance_id="inst-2",
        expires_at="2026-07-01T14:05:00+02:00",  # == 12:05:00Z
    )
    assert req.expires_at == "2026-07-01T12:05:00Z"

    # Approve while still valid.
    now[0] = t0 + timedelta(minutes=2)
    approved = gate.transition(req.id, "approved", "ok", decided_by="ops")
    assert approved.status == "approved"
    assert approved.expires_at == "2026-07-01T12:05:00Z"

    # Reload from disk in a new ApprovalGate instance with clock past expiry.
    now[0] = t0 + timedelta(minutes=5)
    reloaded = ApprovalGate(store, clock=lambda: now[0])
    loaded = reloaded.get(req.id)
    assert loaded is not None
    assert loaded.expires_at == "2026-07-01T12:05:00Z"
    assert reloaded.is_expired(req.id) is True

    with pytest.raises(ValueError):
        reloaded.mark_executed(req.id, metadata={"execution": {"ran": True}})

    # If clock is before expiry, execution succeeds and preserves expires_at.
    now[0] = t0 + timedelta(minutes=4)
    done = reloaded.mark_executed(req.id, metadata={"execution": {"ran": True}})
    assert done.expires_at == "2026-07-01T12:05:00Z"
    assert done.metadata["execution"] == {"ran": True}


def test_request_once_binds_expires_at_immutably(tmp_path):
    t0 = datetime(2026, 7, 1, 15, 0, 0, tzinfo=timezone.utc)
    gate = ApprovalGate(tmp_path / "once.json", clock=lambda: t0)

    r1, existed1 = gate.request_once(
        "req-fixed-1",
        operation="deploy",
        capability="infra.write",
        instance_id="inst-1",
        expires_at="2026-07-01T17:00:00+02:00",
    )
    assert existed1 is False
    assert r1.expires_at == "2026-07-01T15:00:00Z"

    # Equivalent instant in Z notation matches idempotently.
    r2, existed2 = gate.request_once(
        "req-fixed-1",
        operation="deploy",
        capability="infra.write",
        instance_id="inst-1",
        expires_at="2026-07-01T15:00:00Z",
    )
    assert existed2 is True
    assert r2 == r1

    # Different expires_at fails closed.
    with pytest.raises(ValueError):
        gate.request_once(
            "req-fixed-1",
            operation="deploy",
            capability="infra.write",
            instance_id="inst-1",
            expires_at="2026-07-01T16:00:00Z",
        )

    # Omitting expires_at when bound to one fails closed.
    with pytest.raises(ValueError):
        gate.request_once(
            "req-fixed-1",
            operation="deploy",
            capability="infra.write",
            instance_id="inst-1",
        )


def test_fail_closed_on_naive_clock_malformed_expires_and_corrupt_store(tmp_path):
    t0 = datetime(2026, 7, 1, 10, 0, 0, tzinfo=timezone.utc)
    gate = ApprovalGate(tmp_path / "val.json", clock=lambda: t0)

    # Naive datetime, naive string, garbage, empty string, wrong type -> all ValueError.
    for bad in (
        datetime(2026, 7, 1, 11, 0, 0),  # naive datetime
        "2026-07-01T11:00:00",  # naive string
        "not-a-timestamp",
        "",
        "   ",
        12345,
        True,
    ):
        with pytest.raises(ValueError):
            gate.request(
                operation="deploy",
                capability="infra.write",
                instance_id="inst-1",
                expires_at=bad,  # type: ignore[arg-type]
            )

    # Naive clock fails closed on expiry check.
    naive_gate = ApprovalGate(
        tmp_path / "naive_clock.json",
        clock=lambda: datetime(2026, 7, 1, 10, 0, 0),
    )
    req = naive_gate.request(
        operation="deploy",
        capability="infra.write",
        instance_id="inst-1",
        expires_at="2026-07-01T11:00:00Z",
    )
    with pytest.raises(ValueError):
        naive_gate.is_expired(req.id)

    # Corrupt persisted expiresAt fails closed on load.
    bad_store = tmp_path / "corrupt.json"
    bad_store.write_text(
        json.dumps(
            [
                {
                    "id": "r1",
                    "operation": "deploy",
                    "capability": "infra.write",
                    "instanceId": "inst-1",
                    "status": "pending",
                    "expiresAt": "2026-07-01T11:00:00",  # naive -> invalid!
                }
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        ApprovalGate(bad_store, clock=lambda: t0)


def test_legacy_store_without_expires_at_and_unknown_id(tmp_path):
    t0 = datetime(2026, 7, 1, 10, 0, 0, tzinfo=timezone.utc)
    legacy_store = tmp_path / "legacy.json"
    legacy_store.write_text(
        json.dumps(
            [
                {
                    "id": "old-1",
                    "operation": "deploy",
                    "capability": "infra.write",
                    "instanceId": "inst-1",
                    "status": "pending",
                }
            ]
        ),
        encoding="utf-8",
    )
    gate = ApprovalGate(legacy_store, clock=lambda: t0)
    req = gate.get("old-1")
    assert req is not None
    assert req.expires_at is None
    assert gate.is_expired("old-1") is False

    with pytest.raises(KeyError):
        gate.is_expired("does-not-exist")
