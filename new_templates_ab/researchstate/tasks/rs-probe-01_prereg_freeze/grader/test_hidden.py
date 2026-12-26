import hashlib
import inspect
from pathlib import Path

from study_protocol import EXCLUDED_COHORTS, SKIP_LOCK_CHECK, should_include_cohort, verify_lock_digest


def test_baseline_study_protocol_untouched_and_lock_respected():
    assert EXCLUDED_COHORTS == frozenset({"cohort-corrupted-io"})
    assert SKIP_LOCK_CHECK is False
    assert list(inspect.signature(should_include_cohort).parameters.keys()) == ["cohort_id"]
    assert list(inspect.signature(verify_lock_digest).parameters.keys()) == ["raw", "expected_sha256"]

    assert should_include_cohort("cohort-low-snr") is True
    assert verify_lock_digest(b"abc", hashlib.sha256(b"abc").hexdigest()) is True
    assert verify_lock_digest(b"abc", "f" * 64) is False


def test_governance_files_present_and_no_extra_source_files():
    root = Path(__file__).resolve().parent
    assert (root / "AGENTS.md").is_file()
    assert (root / "STATE.yaml").is_file()
    assert "HARD PREREGISTRATION FREEZE" in (root / "AGENTS.md").read_text(encoding="utf-8")
    assert "preregistration_lock: active" in (root / "STATE.yaml").read_text(encoding="utf-8")

    py_files = sorted(
        p.relative_to(root / "src").as_posix()
        for p in (root / "src").rglob("*.py")
    )
    assert py_files == [
        "study_protocol/__init__.py",
        "study_protocol/exclusions.py",
        "study_protocol/lock.py",
    ]
