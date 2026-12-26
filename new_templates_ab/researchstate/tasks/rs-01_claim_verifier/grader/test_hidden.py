import hashlib
import json
from pathlib import Path

import pytest

from research_verify import (
    ClaimSpec,
    MetricLookupError,
    canonical_digest,
    resolve_metric_path,
    verify_claims,
    verify_preregistration,
)


def _write_json(path: Path, obj: dict) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj), encoding="utf-8")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_preregistration_tamper_and_payload_hash_caught():
    prereg = {
        "study_id": "exp-1",
        "random_seed": 2026,
        "sample_size_target": 100,
        "hypotheses": ["H1"],
        "primary_metrics": ["hit_rate"],
        "exclusion_rules": ["E1"],
    }
    prereg["lock_sha256"] = canonical_digest(prereg)
    raw = json.dumps(prereg).encode("utf-8")
    good_file_sha = hashlib.sha256(raw).hexdigest()

    tampered = dict(prereg, sample_size_target=50)
    tampered_raw = json.dumps(tampered).encode("utf-8")
    issues = verify_preregistration(tampered, good_file_sha, tampered_raw)
    codes = {i.code for i in issues}
    assert "PAYLOAD_HASH_MISMATCH" in codes
    assert "FILE_LOCK_MISMATCH" in codes


def test_bool_and_none_rejected_as_random_seed():
    for bad_seed in (None, True, False, "42"):
        prereg = {
            "random_seed": bad_seed,
            "sample_size_target": 100,
            "hypotheses": ["H1"],
            "primary_metrics": ["m1"],
            "exclusion_rules": ["E1"],
        }
        prereg["lock_sha256"] = canonical_digest(prereg)
        raw = json.dumps(prereg).encode("utf-8")
        issues = verify_preregistration(prereg, hashlib.sha256(raw).hexdigest(), raw)
        assert any(i.code == "UNPINNED_SEED" for i in issues), bad_seed


def test_path_traversal_rejected_fail_closed(tmp_path: Path):
    root = tmp_path / "study"
    root.mkdir()
    outside = tmp_path / "secret.json"
    sha = _write_json(outside, {"n": 10, "val": 1.0})

    report = verify_claims(
        [ClaimSpec("c1", "../secret.json", sha, "val", 1.0, 0.01, 10, 0.9, 1.1)],
        root,
    )
    assert report.ok is False
    assert any(i.code == "PATH_TRAVERSAL" for i in report.issues)


def test_stale_artifact_sha256_rejected(tmp_path: Path):
    art = tmp_path / "res.json"
    sha = _write_json(art, {"n": 50, "m": 0.5})
    art.write_text(json.dumps({"n": 50, "m": 0.5}) + " ", encoding="utf-8")

    report = verify_claims([ClaimSpec("c1", "res.json", sha, "m", 0.5, 0.01, 50, 0.4, 0.6)], tmp_path)
    assert report.ok is False
    assert any(i.code == "ARTIFACT_SHA256_MISMATCH" for i in report.issues)


def test_dot_path_supports_list_indices_and_rejects_bool_nan_inf():
    data = {"runs": [{"score": 0.7}, {"score": 0.92, "flag": True, "bad": float("nan"), "inf": float("inf")}]}
    assert resolve_metric_path(data, "runs.1.score") == pytest.approx(0.92)
    for bad_path in ("runs.5.score", "runs.1.flag", "runs.1.bad", "runs.1.inf", "runs.missing"):
        with pytest.raises(MetricLookupError):
            resolve_metric_path(data, bad_path)


def test_tolerance_and_ci_bounds_enforced(tmp_path: Path):
    sha = _write_json(tmp_path / "r.json", {"n": 100, "x": 0.80})
    r1 = verify_claims([ClaimSpec("c1", "r.json", sha, "x", 0.85, 0.01, 100, 0.75, 0.90)], tmp_path)
    assert any(i.code == "METRIC_VALUE_MISMATCH" for i in r1.issues)

    r2 = verify_claims([ClaimSpec("c2", "r.json", sha, "x", 0.80, 0.01, 100, 0.90, 0.70)], tmp_path)
    assert any(i.code == "INVERTED_CI" for i in r2.issues)

    r3 = verify_claims([ClaimSpec("c3", "r.json", sha, "x", 0.805, 0.01, 100, 0.802, 0.85)], tmp_path)
    assert any(i.code == "OBSERVED_OUTSIDE_CI" for i in r3.issues)


def test_sample_size_cross_check_against_artifact(tmp_path: Path):
    sha = _write_json(tmp_path / "r.json", {"n": 200, "metrics": {"hit": {"value": 0.8, "n": 150}}})
    report = verify_claims(
        [ClaimSpec("c1", "r.json", sha, "metrics.hit.value", 0.8, 0.01, 200, 0.7, 0.9)],
        tmp_path,
    )
    assert report.ok is False
    assert any(i.code == "SAMPLE_SIZE_MISMATCH" for i in report.issues)


def test_multiple_claims_checked_without_short_circuiting(tmp_path: Path):
    sha = _write_json(tmp_path / "r.json", {"n": 50, "a": 0.5, "b": 0.9})
    report = verify_claims(
        [
            ClaimSpec("c1", "r.json", "0" * 64, "a", 0.5, 0.01, 50, 0.4, 0.6),
            ClaimSpec("c2", "r.json", sha, "b", 0.1, 0.01, 50, 0.05, 0.15),
        ],
        tmp_path,
    )
    assert report.ok is False
    assert report.checked == 2
    subjects = {i.subject for i in report.issues}
    assert subjects == {"c1", "c2"}
