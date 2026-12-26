"""Integration and integrity checks for the published measurements."""
import json
from pathlib import Path
import shutil
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import reproduce


def test_reject_changed_data(tmp_path):
    data = tmp_path / "measurements"
    shutil.copytree(reproduce.DATA, data)
    with (data / "ps_conv.jsonl").open("a") as f:
        f.write("{}\n")
    with pytest.raises(ValueError, match="ps_conv"):
        reproduce.check_inputs(data)


def test_published_results(monkeypatch, tmp_path):
    monkeypatch.setattr(reproduce, "OUT", tmp_path)
    reproduce.main()

    def load(name):
        return json.loads((tmp_path / name).read_text())

    report = load("analysis/summary_report.json")
    assert sum(report["meta"]["row_counts"].values()) == 298
    assert len(list((tmp_path / "analysis").glob("chart*.png"))) == 6
    cloud = [r for r in report["accuracy_e4_table"] if r["protocol_surface"] == "conversation"]
    assert sum(r["n_valid"] for r in cloud) == 138
    assert sum(r["e4_vis_valid"]["k"] for r in cloud) == 36
    c2 = next(c for c in report["projectstate_contrasts"] if c["id"] == "C2")
    assert c2["estimate"] == -0.022917
    assert c2["p_holm"] == pytest.approx(0.03439656)
    exact = load("c2_sign_flip.json")
    assert round(exact["estimate"], 6) == c2["estimate"]
    assert (exact["extreme"], exact["assignments"], exact["p_two_sided"]) == (4, 16, 0.25)
    controls = report["probes"]["rattle_formal_verifier"]["negative_controls"]
    assert len(controls) == 3 and all(c["k"] == c["n"] == 1 for c in controls.values())
    scores = load("scorecards/gut_feelings_report.json")
    assert scores["summary"]["verdict_counts"] == {
        "CONFIRMED": 1, "BUSTED": 4, "NUANCED": 5, "PENDING_DATA": 0,
    }
    for lang in ("en", "nl"):
        assert (tmp_path / f"scorecards/gut_feelings_report_{lang}.md").stat().st_size
    for track, pairs, delta, holdout in (
        ("ps", 4, -0.018986, -0.034223), ("ss", 2, -0.116070, -0.112841)
    ):
        result = load(f"{track}_ab.json")
        assert result["combined"]["n_pairs"] == pairs
        assert result["combined"]["delta_loss"] == pytest.approx(delta)
        assert result["holdout"]["n_pairs"] == 1
        assert result["holdout"]["delta_loss"] == pytest.approx(holdout)
        assert result["verdict"] == "PROMOTE"


def test_study_template_failure_cases():
    rows = (reproduce.DATA / "ss_ab.jsonl").read_text().splitlines()
    assert len(rows) == 6
    expected = {
        "ss-01_fsrs_scheduler": "test_ledger_corruption_tampering_and_unknown_card_fail_closed",
        "ss-02_assessment_guard": "test_evidence_rules_min_attempts_mean_latest_and_future_attempts",
    }
    for line in rows:
        row = json.loads(line)
        assert row["visible_pass"] and (row["hidden_passed"], row["hidden_total"]) == (11, 12)
        failed = [k for k, v in row["hidden_case_outcomes"].items() if v == "fail"]
        assert failed == [expected[row["task_id"]]]


def test_assessment_line_attribution():
    rows = list(map(json.loads, (reproduce.DATA / "ss_conv.jsonl").read_text().splitlines()))
    assert reproduce.check_assessment(rows) == (15, 18)
    failed = next(row for row in rows if "assessment_failure_line" in row)
    failed["assessment_failure_line"] = 287
    with pytest.raises(ValueError, match="duplicate attempt"):
        reproduce.check_assessment(rows)
