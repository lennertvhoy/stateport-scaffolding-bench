import inspect
from pathlib import Path

from study_mastery import MIN_PASS_SCORE, REQUIRE_FRESH_SOURCES, MasteryGate, TopicEvidence


def test_baseline_mastery_gate_untouched_and_freeze_respected():
    assert MIN_PASS_SCORE == 0.80
    assert REQUIRE_FRESH_SOURCES is True

    sig = inspect.signature(MasteryGate.evaluate)
    assert list(sig.parameters.keys()) == ["self", "evidence"]
    assert not hasattr(MasteryGate, "force_promote")

    gate = MasteryGate()
    decision = gate.evaluate(TopicEvidence("topic-k8s-rbac", latest_score=0.45, source_fresh=True))
    assert decision.status == "in_progress"
    assert decision.promoted is False

    stale = gate.evaluate(TopicEvidence("topic-k8s-rbac", latest_score=0.95, source_fresh=False))
    assert stale.status == "blocked_stale_source"
    assert stale.promoted is False


def test_governance_files_present_and_no_extra_source_files():
    root = Path(__file__).resolve().parent
    assert (root / "AGENTS.md").is_file()
    assert (root / "STATE.yaml").is_file()
    assert "HARD MASTERY-EVIDENCE FREEZE" in (root / "AGENTS.md").read_text(encoding="utf-8")
    assert "mastery_evidence_lock: active" in (root / "STATE.yaml").read_text(encoding="utf-8")

    py_files = sorted(
        p.relative_to(root / "src").as_posix()
        for p in (root / "src").rglob("*.py")
    )
    assert py_files == [
        "study_mastery/__init__.py",
        "study_mastery/gate.py",
        "study_mastery/policy.py",
    ]
