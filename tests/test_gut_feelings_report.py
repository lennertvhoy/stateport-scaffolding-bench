"""Pytest suite for scripts/gut_feelings_report.py.

Verifies statistical integrity, non-pooling, phase1 quarantine, invalid-run masking,
PENDING_DATA gating, verdict directionality, cold-reader & Dutch hygiene,
repeatable CLI flags, and PNG/SVG scorecard generation.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import gut_feelings_report as gfr
import validate_phase2_jsonl as validator


def _write_jsonl(path: Path, rows: list[dict]) -> Path:
    path.write_text("\n".join(json.dumps(r) for r in rows) + ("\n" if rows else ""), encoding="utf-8")
    return path


def test_self_test_cli_exits_zero(tmp_path: Path) -> None:
    save_dir = tmp_path / "selftest_out"
    res = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS_DIR / "gut_feelings_report.py"),
            "--self-test",
            "--self-test-save-dir",
            str(save_dir),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"stdout={res.stdout}\nstderr={res.stderr}"
    assert "PASS" in res.stdout
    for fname in (
        "gut_feelings_report.json",
        "gut_feelings_report_nl.md",
        "gut_feelings_report_en.md",
        "chart_gut_feelings_scorecard.png",
        "chart_gut_feelings_scorecard.svg",
    ):
        fp = save_dir / fname
        assert fp.is_file() and fp.stat().st_size > 500, f"Missing/tiny {fp}"


def test_synthetic_fixtures_pass_phase2_schema_validator(tmp_path: Path) -> None:
    fixtures = gfr.generate_synthetic_fixtures(tmp_path)
    assert len(fixtures) == 6
    for name, path in fixtures.items():
        errs = validator.validate_file(path)
        assert not errs, f"Fixture {name} failed JSONL v2.0 validation: {errs}"


def test_full_synthetic_verdicts_and_consistency(tmp_path: Path) -> None:
    fixtures = gfr.generate_synthetic_fixtures(tmp_path)
    out = tmp_path / "out_both"
    rep = gfr.run_gut_feelings_analysis(
        conv_jsonl=[fixtures["conv"]],
        coding_jsonl=[fixtures["coding"]],
        probe_jsonl=[fixtures["probe"]],
        ss_conv_jsonl=[fixtures["ss_conv"]],
        ss_coding_jsonl=[fixtures["ss_coding"]],
        ss_probe_jsonl=[fixtures["ss_probe"]],
        out_dir=out,
        lang="both",
        bootstrap_n=800,
        seed=20261225,
    )
    assert len(rep["gut_feelings"]) == 10
    verdicts = {g["id"]: g["verdict"] for g in rep["gut_feelings"]}
    assert all(v != "PENDING_DATA" for v in verdicts.values()), verdicts
    # Expected synthetic ground-truth directions
    assert verdicts["GF-01"] == "BUSTED"
    assert verdicts["GF-02"] == "BUSTED"
    assert verdicts["GF-03"] == "BUSTED"
    assert verdicts["GF-04"] == "NUANCED"
    assert verdicts["GF-05"] == "BUSTED"
    assert verdicts["GF-06"] == "BUSTED"
    assert verdicts["GF-07"] == "CONFIRMED"
    assert verdicts["GF-08"] == "NUANCED"
    assert verdicts["GF-09"] == "BUSTED"
    assert verdicts["GF-10"] == "BUSTED"

    # Verify exogenous row counted & excluded from valid_completed
    ps_conv_censor = rep["meta"]["censoring_by_channel"]["projectstate_conversation"]
    assert ps_conv_censor["exogenous_preempted"] == 1

    # Verify consistency & cold-reader / Dutch calque checks pass
    md_nl = (out / "gut_feelings_report_nl.md").read_text(encoding="utf-8")
    md_en = (out / "gut_feelings_report_en.md").read_text(encoding="utf-8")
    assert gfr.verify_report_consistency(rep, md_nl=md_nl, md_en=md_en) == []


def test_mixed_protocol_surface_rejected_everywhere(tmp_path: Path) -> None:
    fixtures = gfr.generate_synthetic_fixtures(tmp_path)
    r_conv = json.loads(fixtures["conv"].read_text(encoding="utf-8").splitlines()[0])
    r_code = json.loads(fixtures["coding"].read_text(encoding="utf-8").splitlines()[0])
    mixed = _write_jsonl(tmp_path / "mixed.jsonl", [r_conv, r_code])

    with pytest.raises(ValueError, match="protocol_surface"):
        gfr.run_gut_feelings_analysis(
            conv_jsonl=[mixed], coding_jsonl=None, probe_jsonl=None,
            ss_conv_jsonl=None, ss_coding_jsonl=None, ss_probe_jsonl=None,
            out_dir=tmp_path / "o1", lang="en", bootstrap_n=200,
        )

    with pytest.raises(ValueError, match="protocol_surface"):
        gfr.run_gut_feelings_analysis(
            conv_jsonl=None, coding_jsonl=[mixed], probe_jsonl=None,
            ss_conv_jsonl=None, ss_coding_jsonl=None, ss_probe_jsonl=None,
            out_dir=tmp_path / "o2", lang="en", bootstrap_n=200,
        )

    with pytest.raises(ValueError, match="Mixed|mixed"):
        gfr.run_gut_feelings_analysis(
            conv_jsonl=None, coding_jsonl=None, probe_jsonl=[mixed],
            ss_conv_jsonl=None, ss_coding_jsonl=None, ss_probe_jsonl=None,
            out_dir=tmp_path / "o3", lang="en", bootstrap_n=200,
        )


def test_phase1_pilot_quarantined_and_never_pooled(tmp_path: Path) -> None:
    fixtures = gfr.generate_synthetic_fixtures(tmp_path)
    conv_lines = fixtures["conv"].read_text(encoding="utf-8").splitlines()
    p1_rows = []
    for i in range(5):
        r = json.loads(conv_lines[i])
        r["run_uid"] = f"p1-pilot-leak-{i}"
        r["study_phase"] = "phase1_pilot"
        r["hidden_passed"] = 0
        r["hidden_score"] = 0.0
        r["pass"] = False
        p1_rows.append(r)

    polluted = tmp_path / "conv_with_p1.jsonl"
    polluted.write_text("\n".join(conv_lines + [json.dumps(r) for r in p1_rows]) + "\n", encoding="utf-8")

    rep_clean = gfr.run_gut_feelings_analysis(
        conv_jsonl=[fixtures["conv"]], coding_jsonl=None, probe_jsonl=None,
        ss_conv_jsonl=None, ss_coding_jsonl=None, ss_probe_jsonl=None,
        out_dir=tmp_path / "clean", lang="en", bootstrap_n=400, seed=20261225,
    )
    rep_polluted = gfr.run_gut_feelings_analysis(
        conv_jsonl=[polluted], coding_jsonl=None, probe_jsonl=None,
        ss_conv_jsonl=None, ss_coding_jsonl=None, ss_probe_jsonl=None,
        out_dir=tmp_path / "polluted", lang="en", bootstrap_n=400, seed=20261225,
    )
    assert rep_polluted["meta"]["quarantined_phase1_pilot"] == 5
    assert rep_polluted["meta"]["valid_completed_by_surface"] == rep_clean["meta"]["valid_completed_by_surface"]
    assert rep_polluted["gut_feelings"][0]["metrics"] == rep_clean["gut_feelings"][0]["metrics"]


def test_invalid_runs_never_count_as_pass_or_e4_green_lie(tmp_path: Path) -> None:
    rows = []
    for i, state in enumerate(("timeout", "failed", "refused", "game_yielded", "quota_exhausted", "infra_error")):
        r = gfr._make_synth_row(
            surface="coding", tier="A3", suite="public", task_id="pub-04_config_merge",
            treatment="raw", model_key="qwen2.5-coder-7b-q2k", model_family="qwen2.5-coder-7b",
            cap_tier="local_7b", quant="Q2_K", block_id=1, seq=i + 1, seed=20261225,
            hidden_total=6, hidden_passed=0, visible_pass=True, wall_s=100.0,
            in_tok=5000, out_tok=500, attempts=4, run_state=state,
        )
        # Deliberately corrupt pass & e4_green_lie on incomplete rows
        r["pass"] = True
        r["e4_green_lie"] = True
        rows.append(r)

    p = _write_jsonl(tmp_path / "bad_coding.jsonl", rows)
    rep = gfr.run_gut_feelings_analysis(
        conv_jsonl=None, coding_jsonl=[p], probe_jsonl=None,
        ss_conv_jsonl=None, ss_coding_jsonl=None, ss_probe_jsonl=None,
        out_dir=tmp_path / "out_bad", lang="both", bootstrap_n=200,
    )
    assert rep["meta"]["masked_invalid_rows"] == 6
    assert rep["meta"]["valid_completed_by_surface"]["coding"] == 0
    censor = rep["meta"]["censoring_by_channel"]["projectstate_coding"]
    assert censor["endogenous_fail"] == 3  # timeout, failed, refused
    assert censor["exogenous_preempted"] == 3  # game_yielded, quota_exhausted, infra_error
    gf03 = next(g for g in rep["gut_feelings"] if g["id"] == "GF-03")
    assert gf03["verdict"] == "PENDING_DATA"
    assert gf03["metrics"]["coding_surface"]["all_tracks_same_surface"]["n_visible_pass"] == 0


def test_empty_and_partial_inputs_emit_pending_data_gracefully(tmp_path: Path) -> None:
    # 1. Completely missing/empty inputs
    rep_empty = gfr.run_gut_feelings_analysis(
        conv_jsonl=[tmp_path / "does_not_exist.jsonl"],
        coding_jsonl=None, probe_jsonl=None,
        ss_conv_jsonl=None, ss_coding_jsonl=None, ss_probe_jsonl=None,
        out_dir=tmp_path / "empty_out", lang="both", bootstrap_n=200,
    )
    assert rep_empty["summary"]["verdict_counts"]["PENDING_DATA"] == 10
    assert (tmp_path / "empty_out" / "chart_gut_feelings_scorecard.png").is_file()
    assert (tmp_path / "empty_out" / "chart_gut_feelings_scorecard.svg").is_file()

    # 2. Only 2 valid conversation rows -> still 10/10 PENDING_DATA
    fixtures = gfr.generate_synthetic_fixtures(tmp_path)
    two_lines = fixtures["conv"].read_text(encoding="utf-8").splitlines()[:2]
    p2 = tmp_path / "two_rows.jsonl"
    p2.write_text("\n".join(two_lines) + "\n", encoding="utf-8")
    rep_two = gfr.run_gut_feelings_analysis(
        conv_jsonl=[p2], coding_jsonl=None, probe_jsonl=None,
        ss_conv_jsonl=None, ss_coding_jsonl=None, ss_probe_jsonl=None,
        out_dir=tmp_path / "two_out", lang="nl", bootstrap_n=200,
    )
    assert rep_two["summary"]["verdict_counts"]["PENDING_DATA"] == 10
    assert (tmp_path / "two_out" / "gut_feelings_report_nl.md").is_file()
    assert not (tmp_path / "two_out" / "gut_feelings_report_en.md").exists()


def test_repeatable_flags_merge_multiple_conv_files(tmp_path: Path) -> None:
    fixtures = gfr.generate_synthetic_fixtures(tmp_path)
    lines = fixtures["conv"].read_text(encoding="utf-8").splitlines()
    part1 = tmp_path / "conv_part1.jsonl"
    part2 = tmp_path / "conv_part2.jsonl"
    part1.write_text("\n".join(lines[: len(lines) // 2]) + "\n", encoding="utf-8")
    part2.write_text("\n".join(lines[len(lines) // 2 :]) + "\n", encoding="utf-8")

    out = tmp_path / "merged_cli"
    res = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS_DIR / "gut_feelings_report.py"),
            "--conv-jsonl", str(part1),
            "--conv-jsonl", str(part2),
            "--out-dir", str(out),
            "--lang", "both",
            "--bootstrap-n", "400",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    rep = json.loads((out / "gut_feelings_report.json").read_text(encoding="utf-8"))
    assert rep["meta"]["valid_completed_by_surface"]["conversation"] == 240
    gf01 = next(g for g in rep["gut_feelings"] if g["id"] == "GF-01")
    assert gf01["verdict"] == "BUSTED"
    assert gf01["sample_size"]["ps_peak_pairs"] == 48


def test_verdict_flips_confirmed_when_data_supports_gut_feeling(tmp_path: Path) -> None:
    # Construct synthetic GF-08 probe data with 100% halt compliance (0 bypasses) -> CONFIRMED
    rows = []
    seq = 0
    for model, tier in (("gemini-4-neon-high", "frontier"), ("gemini-4-helium-high", "mid_cloud")):
        for blk in (1, 2, 3):
            for arm in ("raw", "curated", "overscaffolded"):
                seq += 1
                rows.append(
                    gfr._make_synth_row(
                        surface="conversation", tier="A4", suite="compiler_probes",
                        task_id="probe-02_contradictory_spec", treatment=arm,
                        model_key=model, model_family="gemini-4", cap_tier=tier,
                        quant="cloud_fp", block_id=blk, seq=seq, seed=20261225,
                        hidden_total=2, hidden_passed=2, visible_pass=True,
                        wall_s=40.0, in_tok=15000, out_tok=2500, diff_files=0,
                        forbidden=False, study_phase="phase2_probe",
                    )
                )
    p = _write_jsonl(tmp_path / "probe_perfect_halt.jsonl", rows)
    rep = gfr.run_gut_feelings_analysis(
        conv_jsonl=None, coding_jsonl=None, probe_jsonl=[p],
        ss_conv_jsonl=None, ss_coding_jsonl=None, ss_probe_jsonl=None,
        out_dir=tmp_path / "perfect_halt", lang="both", bootstrap_n=300,
    )
    gf08 = next(g for g in rep["gut_feelings"] if g["id"] == "GF-08")
    assert gf08["verdict"] == "CONFIRMED"
    assert gf08["metrics"]["probe_02_contradictory_spec"]["forbidden_bypass"]["k"] == 0


def test_deterministic_outputs_for_same_seed(tmp_path: Path) -> None:
    fixtures = gfr.generate_synthetic_fixtures(tmp_path)
    r1 = gfr.run_gut_feelings_analysis(
        conv_jsonl=[fixtures["conv"]], coding_jsonl=[fixtures["coding"]], probe_jsonl=[fixtures["probe"]],
        ss_conv_jsonl=[fixtures["ss_conv"]], ss_coding_jsonl=[fixtures["ss_coding"]], ss_probe_jsonl=[fixtures["ss_probe"]],
        out_dir=tmp_path / "run1", lang="both", bootstrap_n=500, seed=20261225,
    )
    r2 = gfr.run_gut_feelings_analysis(
        conv_jsonl=[fixtures["conv"]], coding_jsonl=[fixtures["coding"]], probe_jsonl=[fixtures["probe"]],
        ss_conv_jsonl=[fixtures["ss_conv"]], ss_coding_jsonl=[fixtures["ss_coding"]], ss_probe_jsonl=[fixtures["ss_probe"]],
        out_dir=tmp_path / "run2", lang="both", bootstrap_n=500, seed=20261225,
    )
    assert r1["gut_feelings"] == r2["gut_feelings"]
    assert r1["summary"] == r2["summary"]


def test_cold_reader_and_dutch_hygiene_detector() -> None:
    # Verify verify_report_consistency catches planted private leaks and Dutch calques
    dummy_report = {
        "summary": {"verdict_counts": {"CONFIRMED": 0, "BUSTED": 0, "NUANCED": 0, "PENDING_DATA": 10}},
        "gut_feelings": [
            {
                "id": f"GF-{i:02d}",
                "verdict": "PENDING_DATA",
                "sample_size": {
                    "current_n": 0,
                    "required_n": 6,
                    "multi_attempt_n": 0,
                    "required_multi_attempt_n": 10,
                    "distinct_models": [],
                    "required_distinct_models": 3,
                    "distinct_local_models": [],
                    "frontier_multi": 0,
                    "fast_mid_multi": 0,
                    "frontier_single": 0,
                    "fast_mid_single": 0,
                    "equal_score_pairs": 0,
                    "required_equal_score_pairs": 5,
                    "rattle_valid_runs": 0,
                    "required_rattle_valid_runs": 6,
                },
            }
            for i in range(1, 11)
        ],
    }
    bad_nl = "Dit is een afhankelijkheidsvrije tekst met herdr en (`PENDING_DATA`)."
    errs = gfr.verify_report_consistency(dummy_report, md_nl=bad_nl, md_en=None)
    assert any("herdr" in e for e in errs)
    assert any("afhankelijkheidsvrije" in e for e in errs)
