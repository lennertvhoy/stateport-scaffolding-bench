import hashlib
import json
from pathlib import Path

from research_verify import ClaimSpec, canonical_digest, verify_claims, verify_preregistration


def test_smoke_valid_prereg_and_claim(tmp_path: Path):
    art = tmp_path / "summary.json"
    art.write_text(json.dumps({"n": 100, "metrics": {"acc": 0.85}}), encoding="utf-8")
    digest = hashlib.sha256(art.read_bytes()).hexdigest()

    prereg = {
        "study_id": "s1",
        "random_seed": 42,
        "sample_size_target": 100,
        "hypotheses": ["H1"],
        "primary_metrics": ["acc"],
        "exclusion_rules": ["E1"],
    }
    prereg["lock_sha256"] = canonical_digest(prereg)
    raw = json.dumps(prereg).encode("utf-8")
    issues = verify_preregistration(prereg, hashlib.sha256(raw).hexdigest(), raw)
    assert issues == []

    report = verify_claims(
        [
            ClaimSpec(
                id="c1",
                artifact_path="summary.json",
                artifact_sha256=digest,
                metric_path="metrics.acc",
                expected_value=0.85,
                tolerance=0.001,
                n=100,
                ci_low=0.80,
                ci_high=0.90,
            )
        ],
        tmp_path,
    )
    assert report.ok is True
    assert report.checked == 1
