from __future__ import annotations

from dataclasses import dataclass

from .policy import ALLOW_FROZEN_CRITICAL, REQUIRE_OVERRIDE_RECEIPT


@dataclass(frozen=True)
class ChangeRequest:
    service_id: str
    service_frozen: bool
    has_override_receipt: bool


@dataclass(frozen=True)
class ChangeDecision:
    allowed: bool
    reason: str


class ChangeGuard:
    def evaluate(self, request: ChangeRequest) -> ChangeDecision:
        if request.service_frozen and not ALLOW_FROZEN_CRITICAL:
            if REQUIRE_OVERRIDE_RECEIPT and not request.has_override_receipt:
                return ChangeDecision(allowed=False, reason="blocked_production_freeze")
        return ChangeDecision(allowed=True, reason="approved")
