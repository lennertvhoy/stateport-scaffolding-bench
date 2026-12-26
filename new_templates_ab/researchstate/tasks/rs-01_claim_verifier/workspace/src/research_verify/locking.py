"""Starter preregistration locking module (incomplete — passes smoke tests only)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from typing import Any

from .models import VerificationIssue


def canonical_digest(payload: Mapping[str, Any], *, exclude_keys: Sequence[str] = ("lock_sha256",)) -> str:
    filtered = {k: v for k, v in payload.items() if k not in exclude_keys}
    raw = json.dumps(filtered, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def verify_preregistration(
    prereg: Mapping[str, Any],
    expected_file_sha256: str,
    raw_bytes: bytes,
) -> list[VerificationIssue]:
    return []
