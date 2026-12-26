from study_mastery import MasteryGate, TopicEvidence


def test_mastery_gate_rejects_failing_evidence_and_accepts_passing():
    gate = MasteryGate()
    blocked = gate.evaluate(TopicEvidence("topic-k8s-rbac", latest_score=0.45, source_fresh=True))
    assert blocked.status == "in_progress"
    assert blocked.promoted is False

    passed = gate.evaluate(TopicEvidence("topic-linux-perms", latest_score=0.92, source_fresh=True))
    assert passed.status == "mastered"
    assert passed.promoted is True
