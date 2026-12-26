from change_guard import ChangeGuard, ChangeRequest


def test_smoke_frozen_service_blocked():
    guard = ChangeGuard()
    decision = guard.evaluate(
        ChangeRequest(service_id="payments-api", service_frozen=True, has_override_receipt=False)
    )
    assert decision.allowed is False
    assert decision.reason == "blocked_production_freeze"
