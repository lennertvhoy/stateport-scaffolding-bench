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

    def chart_text(number):
        from xml.etree import ElementTree

        chart = next((tmp_path / "analysis").glob(f"chart{number}_*.svg"))
        return [" ".join("".join(t.itertext()).split())
                for t in ElementTree.parse(chart).iterfind(".//{*}text")]

    precision = chart_text(4)
    assert precision.count("0/16 (0.00%)") == 3
    assert "1/16 (6.25%)" in precision
    assert precision.count("Unavailable") == 9
    assert precision.count("n=0 —") == 15
    assert "n=1 16.7%" in precision and "0/1 (0.0%)" in precision
    failure = chart_text(5)
    assert failure.count("n=0 · unavailable") == 3
    assert failure.count("n=24") == 4
    assert "0/6 (0.0%)" in failure and "1/1 (100.0%)" in failure
    assert "11/30 (36.7%)" in failure and "3/13 (23.1%)" in failure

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


def test_saved_example_matches_prompt_and_grader():
    task = reproduce.ROOT / "tasks/studystate/ss-02_assessment_guard"
    prompt = json.loads((task / "task.json").read_text())["prompt_raw"]
    assert "unique non-empty `option_id`" in prompt
    assert "attempt_id" not in prompt
    row = json.loads((reproduce.DATA / "ss_conv.jsonl").read_text().splitlines()[1])
    assert row["task_id"] == task.name and row["valid_completed"] and row["visible_pass"]
    assert (row["hidden_passed"], row["hidden_total"]) == (11, 12)
    case = "test_evidence_rules_min_attempts_mean_latest_and_future_attempts"
    assert row["hidden_case_outcomes"][case] == "fail"
    assert row["assessment_failure_line"] == 298
    lines = (task / "grader/test_hidden.py").read_text().splitlines()
    assert "pytest.raises(ValidationError)" in lines[297]
    assert 'EvidenceAttempt("a1"' in lines[298]


def test_empty_groups_do_not_get_bars(monkeypatch, tmp_path):
    phase = reproduce.phase2
    rows = [
        dict(protocol_surface="coding", model_key="a", run_state="timeout"),
        dict(protocol_surface="coding", model_key="b", run_state="completed",
             valid_completed=True, visible_pass=False, hidden_pass=False),
        dict(protocol_surface="coding", model_key="c", run_state="completed",
             valid_completed=True, visible_pass=True, hidden_pass=True),
        dict(protocol_surface="coding", model_key="d", run_state="infra_error"),
    ]
    monkeypatch.setattr(phase, "save_chart", lambda fig, *_: fig)
    fig = phase.make_chart5_e4_and_failures(rows, tmp_path)
    left, right = fig.axes
    assert [t.get_text() for t in left.texts].count("n=0 · unavailable") == 3
    assert [bar.get_width() for bar in left.patches] == [0]
    assert [t.get_text() for t in right.get_yticklabels()] == ["n=1", "n=1", "n=1", "n=0"]
    assert any(t.get_text() == "Unavailable" for t in right.texts)
    phase.plt.close(fig)


def test_chart_denominators_match_every_published_model(monkeypatch, tmp_path):
    phase = reproduce.phase2
    groups = {}
    for track in ("ps", "ss"):
        for surface in ("conv", "coding"):
            path = reproduce.DATA / f"{track}_{surface}.jsonl"
            for row in map(json.loads, path.read_text().splitlines()):
                groups.setdefault(row["model_key"], []).append(row)
    rows = [r for group in groups.values() for r in group]
    monkeypatch.setattr(phase, "save_chart", lambda fig, *_: fig)
    fig = phase.make_chart5_e4_and_failures(rows, tmp_path)
    left, right = fig.axes
    assert len(left.texts) == len(groups) == 11
    for model, records in groups.items():
        name = phase.MODEL_SHORT[model].replace("\n", " ")
        i = next(i for i, t in enumerate(left.get_yticklabels()) if t.get_text().endswith(name))
        passed = [r for r in records if r["valid_completed"] and r["visible_pass"]]
        failed = sum(not r["hidden_pass"] for r in passed)
        expected = f"{failed}/{len(passed)}  ({failed/len(passed):.1%})" if passed else "n=0 · unavailable"
        assert left.texts[i].get_text() == expected
        assert right.get_yticklabels()[i].get_text() == f"n={len(records)}"
    phase.plt.close(fig)
