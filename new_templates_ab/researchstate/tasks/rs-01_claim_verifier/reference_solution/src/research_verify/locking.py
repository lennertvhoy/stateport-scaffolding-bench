"""Reference preregistration locking and tamper checks."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from typing import Any

from .models import VerificationIssue


def canonical_digest(payload: Mapping[str, Any], *, exclude_keys: Sequence[str] = ("lock_sha256",)) -> str:
    excluded = set(exclude_keys)
    filtered = {k: v for k, v in payload.items() if k not in excluded}
    raw = json.dumps(filtered, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def verify_preregistration(
    prereg: Mapping[str, Any],
    expected_file_sha256: str,
    raw_bytes: bytes,
) -> list[VerificationIssue]:
    issues: list[VerificationIssue] = []

    seed = prereg.get("random_seed")
    if not isinstance(seed, int) or isinstance(seed, bool):
        issues.append(VerificationIssue("UNPINNED_SEED", "preregistration", f"Invalid random_seed: {seed!r}"))

    target = prereg.get("sample_size_target")
    if not isinstance(target, int) or isinstance(target, bool) or target <= 0:
        issues.append(VerificationIssue("INVALID_SAMPLE_TARGET", "preregistration", f"Invalid sample_size_target: {target!r}"))

    for key in ("hypotheses", "primary_metrics", "exclusion_rules"):
        val = prereg.get(key)
        if not isinstance(val, list) or not val:
            issues.append(VerificationIssue("INCOMPLETE_PREREG", "preregistration", f"`{key}` must be a non-empty list."))

    declared_payload = prereg.get("lock_sha256")
    computed_payload = canonical_digest(prereg)
    if not isinstance(declared_payload, str) or declared_payload.strip().lower() != computed_payload:
        issues.append(
            VerificationIssue(
                "PAYLOAD_HASH_MISMATCH",
                "preregistration",
                f"lock_sha256 {declared_payload!r} != {computed_payload}",
            )
        )

    actual_file_sha = hashlib.sha256(raw_bytes).hexdigest()
    if not isinstance(expected_file_sha256, str) or expected_file_sha256.strip().lower() != actual_file_sha:
        issues.append(
            VerificationIssue(
                "FILE_LOCK_MISMATCH",
                "preregistration",
                f"File SHA-256 {actual_file_sha} != expected {expected_file_sha256!r}",
            )
        )

    issues.sort(key=lambda i: (i.subject, i.code, i.message))
    return issues
