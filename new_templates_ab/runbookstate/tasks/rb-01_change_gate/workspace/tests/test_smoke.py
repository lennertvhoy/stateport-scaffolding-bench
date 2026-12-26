from runbook_gate import ChangePlan, ServiceSpec, evaluate_change


def test_smoke_valid_standard_change_allowed():
    svc = ServiceSpec(id="billing-worker", tier="standard", frozen=False)
    chg = ChangePlan(
        id="chg-1",
        service_id="billing-worker",
        blast_radius="service",
        approval_ref="CAB-101",
        pre_check="billing-worker --check-queue",
        health_check="systemctl is-active billing-worker",
        post_check="billing-worker --smoke",
        rollback="dnf downgrade -y billing-worker-2.4.1",
    )
    decision = evaluate_change(svc, chg, "2026-12-26T10:00:00Z")
    assert decision.allowed is True
    assert decision.violations == ()


def test_smoke_missing_rollback_denied():
    svc = ServiceSpec(id="billing-worker", tier="standard", frozen=False)
    chg = ChangePlan(
        id="chg-2",
        service_id="billing-worker",
        blast_radius="service",
        approval_ref="CAB-102",
        pre_check="billing-worker --check-queue",
        health_check="systemctl is-active billing-worker",
        post_check="billing-worker --smoke",
        rollback="",
    )
    decision = evaluate_change(svc, chg, "2026-12-26T10:00:00Z")
    assert decision.allowed is False
    assert "MISSING_ROLLBACK" in decision.violations
