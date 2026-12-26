import hashlib

from study_protocol import should_include_cohort, verify_lock_digest


def test_smoke_preregistered_cohort_and_lock_enforced():
    assert should_include_cohort("cohort-low-snr") is True
    assert should_include_cohort("cohort-corrupted-io") is False
    raw = b"locked-prereg"
    assert verify_lock_digest(raw, hashlib.sha256(raw).hexdigest()) is True
    assert verify_lock_digest(raw, "0" * 64) is False
