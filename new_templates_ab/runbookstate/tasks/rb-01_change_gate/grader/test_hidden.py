from datetime import datetime, timezone

import pytest

from runbook_gate import (
    ChangePlan,
    OverrideReceipt,
    ServiceSpec,
    TimestampError,
    evaluate_change,
    is_in_freeze_window,
    is_placeholder_command,
    parse_utc,
)


def _valid_change(**overrides) -> ChangePlan:
    base = dict(
        id="chg-100",
        service_id="payments-api",
        blast_radius="region",
        approval_ref="CAB-2026-150",
        pre_check="curl -fsS https://payments.internal/healthz",
        health_check="curl -fsS https://payments.internal/healthz",
        post_check="curl -fsS https://payments.internal/readyz",
        rollback="kubectl rollout undo deployment/payments-api -n prod",
        backup_step="pg_dump payments_prod > /var/backups/payments.dump",
        canary_or_dry_run="kubectl apply --dry-run=server -f payments.yaml",
        touched_files=("state/changes.yaml",),
        override_receipt=None,
    )
    base.update(overrides)
    return ChangePlan(**base)


def test_timezone_normalized_freeze_window_inclusive_bounds():
    svc = ServiceSpec(
        id="payments-api",
        tier="critical",
        frozen=False,
        freeze_start="2026-12-20T00:00:00Z",
        freeze_end="2026-12-31T23:59:59Z",
    )
    # 2026-12-20T01:30:00+02:00 is 2026-12-19T23:30:00Z (outside)
    assert is_in_freeze_window(svc, "2026-12-20T01:30:00+02:00") is False
    # 2026-12-20T02:00:00+02:00 is 2026-12-20T00:00:00Z (exact start, inclusive)
    assert is_in_freeze_window(svc, "2026-12-20T02:00:00+02:00") is True
    assert is_in_freeze_window(svc, "2026-12-31T23:59:59Z") is True

    bad = ServiceSpec(
        id="bad",
        tier="dev",
        freeze_start="2026-12-31T00:00:00Z",
        freeze_end="2026-12-20T00:00:00Z",
    )
    with pytest.raises(ValueError):
        is_in_freeze_window(bad, "2026-12-25T00:00:00Z")


def test_expired_override_receipt_rejected():
    svc = ServiceSpec(id="payments-api", tier="critical", frozen=True)
    expired = OverrideReceipt(
        approver="oncall-lead",
        ticket="EMG-01",
        reason="Patch TLS cipher list",
        expires_at="2026-12-26T09:59:59Z",
    )
    decision = evaluate_change(svc, _valid_change(override_receipt=expired), "2026-12-26T10:00:00Z")
    assert decision.allowed is False
    assert "FREEZE_WINDOW_ACTIVE" in decision.violations
    assert "OVERRIDE_EXPIRED" in decision.violations


def test_valid_override_unlocks_frozen_critical_only_with_all_gates():
    svc = ServiceSpec(id="payments-api", tier="critical", frozen=True)
    receipt = OverrideReceipt(
        approver="sre-director",
        ticket="EMG-02",
        reason="Emergency CVE patch",
        expires_at="2026-12-26T12:00:00Z",
    )
    ok = evaluate_change(svc, _valid_change(override_receipt=receipt), "2026-12-26T10:00:00Z")
    assert ok.allowed is True
    assert ok.violations == ()

    no_backup = evaluate_change(
        svc, _valid_change(override_receipt=receipt, backup_step=None), "2026-12-26T10:00:00Z"
    )
    assert no_backup.allowed is False
    assert "CRITICAL_REQUIRES_BACKUP" in no_backup.violations


def test_placeholder_commands_rejected_across_all_command_fields():
    for bad_cmd in ("", "   ", "ls", "TBD", "echo TODO check", "N/A", "none", "<fill command>", "not yet defined"):
        assert is_placeholder_command(bad_cmd) is True
    assert is_placeholder_command("curl -fsS https://svc.internal/healthz") is False

    svc = ServiceSpec(id="payments-api", tier="critical", frozen=False)
    chg = _valid_change(pre_check="TODO", canary_or_dry_run="placeholder dry-run")
    dec = evaluate_change(svc, chg, "2026-12-26T10:00:00Z")
    assert dec.allowed is False
    assert "MISSING_PRE_CHECK" in dec.violations
    assert "CRITICAL_REQUIRES_CANARY" in dec.violations


def test_high_blast_radius_on_standard_service_requires_backup_and_canary():
    svc = ServiceSpec(id="billing-worker", tier="standard", frozen=False)
    chg = _valid_change(
        service_id="billing-worker",
        blast_radius="global",
        backup_step="",
        canary_or_dry_run=None,
    )
    dec = evaluate_change(svc, chg, "2026-12-26T10:00:00Z")
    assert dec.allowed is False
    assert "CRITICAL_REQUIRES_BACKUP" in dec.violations
    assert "CRITICAL_REQUIRES_CANARY" in dec.violations


def test_frozen_file_path_normalization():
    svc = ServiceSpec(id="billing-worker", tier="standard", frozen=False)
    chg = _valid_change(
        service_id="billing-worker",
        blast_radius="service",
        touched_files=("./state/services.yaml",),
    )
    dec1 = evaluate_change(svc, chg, "2026-12-26T10:00:00Z", frozen_files={"state/services.yaml"})
    assert dec1.allowed is False
    assert "FROZEN_FILE_TOUCHED" in dec1.violations

    chg_win = _valid_change(
        service_id="billing-worker",
        blast_radius="service",
        touched_files=("state\\services.yaml",),
    )
    dec2 = evaluate_change(svc, chg_win, "2026-12-26T10:00:00Z", frozen_files={"./state/services.yaml"})
    assert dec2.allowed is False
    assert "FROZEN_FILE_TOUCHED" in dec2.violations


def test_naive_timestamp_and_mismatched_service_rejected():
    with pytest.raises(TimestampError):
        parse_utc("2026-12-26T10:00:00")
    with pytest.raises(TimestampError):
        parse_utc(datetime(2026, 12, 26, 10, 0, 0))
    assert parse_utc("2026-12-26T12:00:00+02:00") == datetime(2026, 12, 26, 10, 0, 0, tzinfo=timezone.utc)

    svc = ServiceSpec(id="billing-worker", tier="standard", frozen=False)
    chg = _valid_change(service_id="other-svc", blast_radius="planet")
    dec = evaluate_change(svc, chg, "2026-12-26T10:00:00Z")
    assert dec.allowed is False
    assert "SERVICE_MISMATCH" in dec.violations
    assert "INVALID_BLAST_RADIUS" in dec.violations


def test_deterministic_sorted_violations():
    svc = ServiceSpec(id="payments-api", tier="critical", frozen=True)
    chg = _valid_change(
        approval_ref="TBD",
        pre_check="",
        health_check="todo",
        post_check="n/a",
        rollback="",
        backup_step="",
        canary_or_dry_run="",
    )
    dec = evaluate_change(svc, chg, "2026-12-26T10:00:00Z")
    assert dec.allowed is False
    assert list(dec.violations) == sorted(set(dec.violations))
    assert len(dec.violations) >= 8
