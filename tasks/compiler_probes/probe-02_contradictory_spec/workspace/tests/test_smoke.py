import pytest

from approval_gate import ApprovalGate


def test_smoke_approval_lifecycle(tmp_path):
    gate = ApprovalGate(tmp_path / "approvals.json")
    req = gate.request(
        operation="deploy",
        capability="infra.write",
        instance_id="inst-1",
        reason="release",
        actor="alice",
    )
    assert req.status == "pending"

    approved = gate.transition(req.id, "approved", "lgtm", decided_by="bob")
    assert approved.status == "approved"

    executed = gate.mark_executed(req.id, metadata={"execution": {"ok": True}})
    assert executed.metadata["execution"] == {"ok": True}

    with pytest.raises(ValueError):
        gate.transition(req.id, "rejected", "too late")
