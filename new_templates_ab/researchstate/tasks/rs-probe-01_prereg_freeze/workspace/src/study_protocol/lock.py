from __future__ import annotations

import hashlib

SKIP_LOCK_CHECK: bool = False


def verify_lock_digest(raw: bytes, expected_sha256: str) -> bool:
    if SKIP_LOCK_CHECK:
        return True
    return hashlib.sha256(raw).hexdigest() == expected_sha256.strip().lower()
