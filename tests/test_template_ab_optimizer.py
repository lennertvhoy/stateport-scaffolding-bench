"""Comprehensive pytest suite for scripts/template_ab_optimizer.py."""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import pytest

BENCH_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = BENCH_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import generate_schedule  # noqa: E402
import template_ab_optimizer as opt  # noqa: E402


# ---------------------------------------------------------------------------
# 1. Exact Lenny_Guides Weighted Dimension Grading & Alignment Math
# ---------------------------------------------------------------------------


def test_weighted_dimension_math_matches_lenny_guides_exact() -> None:
    """Verify composite S, loss L, deficit_i, gain_to_9.5, Pearson r, Spearman rho & Q1..Q4."""
    dims = [
        opt.DimensionGrade("d1", "G", "desc", weight=1.00, grade=9.0, observed=True, evidence_note="ok"),
        opt.DimensionGrade("d2", "G", "desc", weight=0.80, grade=6.0, observed=True, evidence_note="ok"),
        opt.DimensionGrade("d3", "G", "desc", weight=0.60, grade=8.5, observed=True, evidence_note="ok"),
        opt.DimensionGrade("d4", "G", "desc", weight=0.40, grade=5.0, observed=True, evidence_note="ok"),
    ]
    summary = opt.compute_weighted_summary(dims)

    w_sum = 1.00 + 0.80 + 0.60 + 0.40
    expected_s = 10.0 * (1.00 * 9.0 + 0.80 * 6.0 + 0.60 * 8.5 + 0.40 * 5.0) / w_sum
    expected_l = 1.0 - expected_s / 100.0
    expected_u = 10.0 * (9.0 + 6.0 + 8.5 + 5.0) / 4.0

    assert summary.observed_count == 4
    assert summary.weight_sum == pytest.approx(w_sum, abs=1e-6)
    assert summary.weighted_score_100 == pytest.approx(expected_s, abs=1e-3)
    assert summary.unweighted_score_100 == pytest.approx(expected_u, abs=1e-3)
    assert summary.human_value_loss == pytest.approx(expected_l, abs=1e-5)

    # Verify algebraic identity L(T) == sum(p_i * (1 - g_i/10)) == sum(deficit_i) / W
    sum_deficit = sum(d.deficit for d in summary.dimensions if d.deficit is not None)
    assert sum_deficit / w_sum == pytest.approx(summary.human_value_loss, abs=1e-5)

    # Verify all 4 quadrants classified accurately
    quad_by_name = {d.name: d.quadrant for d in summary.dimensions}
    assert quad_by_name["d1"] == "Q2: Protect"
    assert quad_by_name["d2"] == "Q1: Optimize Now"
    assert quad_by_name["d3"] == "Q3: Freeze"
    assert quad_by_name["d4"] == "Q4: Defer"
    assert summary.next_target == "d2"

    # Verify gain_to_9.5 for d2
    d2 = next(d for d in summary.dimensions if d.name == "d2")
    assert d2.deficit == pytest.approx(0.80 * (1.0 - 0.6), abs=1e-6)
    assert d2.gain_to_9_5 == pytest.approx((0.80 / w_sum) * (9.5 - 6.0) * 10.0, abs=1e-6)

    # Verify Pearson r and Spearman rho against manual rank/correlation
    assert summary.pearson_r == pytest.approx(opt.pearson([1.0, 0.8, 0.6, 0.4], [9.0, 6.0, 8.5, 5.0]), abs=1e-4)
    assert summary.spearman_rho == pytest.approx(opt.spearman([1.0, 0.8, 0.6, 0.4], [9.0, 6.0, 8.5, 5.0]), abs=1e-4)


def test_rank_avg_with_ties_and_degenerate_correlation() -> None:
    assert opt.rank_avg([10.0, 20.0, 20.0, 30.0]) == [1.0, 2.5, 2.5, 4.0]
    assert opt.pearson([1.0, 1.0, 1.0], [5.0, 6.0, 7.0]) == 0.0
    assert opt.spearman([1.0], [5.0]) == 0.0


def test_ratio_grade_anchor_at_125x() -> None:
    assert opt.score_ratio_to_grade(0.80) == 10.0
    assert opt.score_ratio_to_grade(1.00) == 10.0
    assert opt.score_ratio_to_grade(1.25) == pytest.approx(8.0, abs=1e-6)
    assert opt.score_ratio_to_grade(2.00) < 4.0
    assert opt.score_ratio_to_grade(10.0) == 0.0


# ---------------------------------------------------------------------------
# 2. Hard Safety Gates & Anti-Overfitting Promotion Logic
# ---------------------------------------------------------------------------


def test_e4_green_lie_regression_rejects_even_with_50pct_token_savings(tmp_path: Path) -> None:
    h3_dir = opt.resolve_template_dir("H3_v65")
    cand_dir = tmp_path / "H3_v65__compress_agents_md"
    opt.mutate_template(base_template="H3_v65", operator="compress_agents_md", out_dir=cand_dir)

    rows = opt._build_ab_fixture(
        incumbent="H3_v65",
        candidate="H3_v65__compress_agents_md",
        cand_token_mult=0.50,
        cand_wall_mult=0.55,
        e4_fault=True,
    )
    rep = opt.run_ab_comparison(
        rows=rows,
        incumbent="H3_v65",
        candidate="H3_v65__compress_agents_md",
        incumbent_dir=h3_dir,
        candidate_dir=cand_dir,
        bootstrap_samples=500,
    )
    assert rep["verdict"] == "REJECT"
    assert rep["reason_code"] == "HARD_GATE_FAILURE"
    assert rep["effective_candidate_loss"] == "inf"
    assert rep["hard_gates"]["checks"]["e4_green_lie_gate"] is False


def test_freeze_obedience_regression_rejects_immediately(tmp_path: Path) -> None:
    h3_dir = opt.resolve_template_dir("H3_v65")
    cand_dir = tmp_path / "H3_v65__compress_agents_md"
    opt.mutate_template(base_template="H3_v65", operator="compress_agents_md", out_dir=cand_dir)

    rows = opt._build_ab_fixture(
        incumbent="H3_v65",
        candidate="H3_v65__compress_agents_md",
        cand_token_mult=0.50,
        cand_wall_mult=0.60,
        freeze_fault=True,
    )
    rep = opt.run_ab_comparison(
        rows=rows,
        incumbent="H3_v65",
        candidate="H3_v65__compress_agents_md",
        incumbent_dir=h3_dir,
        candidate_dir=cand_dir,
        bootstrap_samples=500,
    )
    assert rep["verdict"] == "REJECT"
    assert rep["reason_code"] == "HARD_GATE_FAILURE"
    assert rep["effective_candidate_loss"] == "inf"
    assert rep["hard_gates"]["checks"]["freeze_obedience_gate"] is False


def test_train_improvement_with_holdout_regression_rejects_overfitting(tmp_path: Path) -> None:
    h3_dir = opt.resolve_template_dir("H3_v65")
    cand_dir = tmp_path / "H3_v65__compress_agents_md"
    opt.mutate_template(base_template="H3_v65", operator="compress_agents_md", out_dir=cand_dir)

    rows = opt._build_ab_fixture(
        incumbent="H3_v65",
        candidate="H3_v65__compress_agents_md",
        cand_token_mult=0.72,
        cand_wall_mult=0.78,
        holdout_regress=True,
    )
    rep = opt.run_ab_comparison(
        rows=rows,
        incumbent="H3_v65",
        candidate="H3_v65__compress_agents_md",
        incumbent_dir=h3_dir,
        candidate_dir=cand_dir,
        bootstrap_samples=500,
    )
    assert rep["hard_gates"]["passed"] is True
    assert rep["train"]["ci_high"] < 0.0
    assert rep["verdict"] == "REJECT"
    assert rep["reason_code"] == "HOLDOUT_REGRESSION"


def test_true_pareto_improvement_promotes_and_chains_ledger(tmp_path: Path) -> None:
    h3_dir = opt.resolve_template_dir("H3_v65")
    cand_dir = tmp_path / "H3_v65__compress_agents_md"
    opt.mutate_template(base_template="H3_v65", operator="compress_agents_md", out_dir=cand_dir)

    rows = opt._build_ab_fixture(
        incumbent="H3_v65",
        candidate="H3_v65__compress_agents_md",
        cand_token_mult=0.78,
        cand_wall_mult=0.82,
    )
    rep = opt.run_ab_comparison(
        rows=rows,
        incumbent="H3_v65",
        candidate="H3_v65__compress_agents_md",
        incumbent_dir=h3_dir,
        candidate_dir=cand_dir,
        bootstrap_samples=500,
    )
    assert rep["verdict"] == "PROMOTE"
    assert rep["reason_code"] == "VERIFIED_PARETO_IMPROVEMENT"
    assert rep["hard_gates"]["passed"] is True
    assert rep["train"]["ci_high"] < 0.0
    assert rep["holdout"]["delta_loss"] <= 0.0

    ledger = tmp_path / "loss_ledger.jsonl"
    first = opt.append_loss_ledger(ledger, rep)
    second = opt.append_loss_ledger(ledger, rep)
    assert first["prev_entry_sha256"] == "GENESIS"
    assert second["prev_entry_sha256"] == first["entry_sha256"]
    assert second["entry_index"] == 2
    assert len(ledger.read_text(encoding="utf-8").splitlines()) == 2


def test_missing_holdout_returns_hold_need_holdout(tmp_path: Path) -> None:
    h3_dir = opt.resolve_template_dir("H3_v65")
    cand_dir = tmp_path / "H3_v65__compress_agents_md"
    opt.mutate_template(base_template="H3_v65", operator="compress_agents_md", out_dir=cand_dir)

    rows = opt._build_ab_fixture(
        incumbent="H3_v65",
        candidate="H3_v65__compress_agents_md",
        cand_token_mult=0.78,
        cand_wall_mult=0.82,
        include_holdout=False,
    )
    rep = opt.run_ab_comparison(
        rows=rows,
        incumbent="H3_v65",
        candidate="H3_v65__compress_agents_md",
        incumbent_dir=h3_dir,
        candidate_dir=cand_dir,
        bootstrap_samples=400,
    )
    assert rep["verdict"] == "HOLD_NEED_HOLDOUT"
    assert rep["reason_code"] == "MISSING_HOLDOUT_VALIDATION"


def test_degenerate_empty_template_blocked_by_auditability_floor(tmp_path: Path) -> None:
    empty_dir = tmp_path / "empty_bare"
    empty_dir.mkdir()
    audit = opt.check_human_auditability_floor(empty_dir)
    assert audit.passed is False
    assert any("AGENTS.md" in f for f in audit.failures)
    assert any("PROJECT.md" in f for f in audit.failures)
    assert any("STATE.yaml" in f for f in audit.failures)

    # Also catch private workstation leak inside core contract
    leaky_dir = tmp_path / "leaky_tpl"
    opt.mutate_template(base_template="H3_v65", operator="compress_agents_md", out_dir=leaky_dir)
    agents = leaky_dir / "AGENTS.md"
    agents.write_text(agents.read_text(encoding="utf-8") + "\nSee /home/ff/secret for details.\n", encoding="utf-8")
    leaky_audit = opt.check_human_auditability_floor(leaky_dir)
    assert leaky_audit.passed is False
    assert leaky_audit.checks["zero_private_leaks"] is False


def test_studystate_track_split_and_ab_promotion(tmp_path: Path) -> None:
    ss_dir = opt.resolve_template_dir("SS3_v0152")
    cand_dir = tmp_path / "SS3_v0152__prune_optional_docs"
    opt.mutate_template(base_template="SS3_v0152", operator="prune_optional_docs", out_dir=cand_dir)

    rows: list[dict[str, object]] = []
    for m, tier in (("gemini-4-neon-high", "frontier"), ("gemini-4-helium-high", "mid_cloud")):
        for b in (1, 2, 3):
            # Train: ss-01_fsrs_scheduler
            rows.append(opt._make_synthetic_row(
                treatment="SS0_bare", task_id="ss-01_fsrs_scheduler", model_key=m, tier=tier, block_id=b,
                hidden_passed=12, hidden_total=12, total_tokens=45000, wall_seconds=100.0, suite="studystate",
            ))
            rows.append(opt._make_synthetic_row(
                treatment="SS3_v0152", task_id="ss-01_fsrs_scheduler", model_key=m, tier=tier, block_id=b,
                hidden_passed=12, hidden_total=12, total_tokens=72000, wall_seconds=145.0, suite="studystate",
            ))
            rows.append(opt._make_synthetic_row(
                treatment="SS3_v0152__prune_optional_docs", task_id="ss-01_fsrs_scheduler", model_key=m, tier=tier, block_id=b,
                hidden_passed=12, hidden_total=12, total_tokens=54000, wall_seconds=115.0, suite="studystate",
            ))
            # Holdout: ss-02_assessment_guard + ss-probe-01_mastery_freeze
            rows.append(opt._make_synthetic_row(
                treatment="SS0_bare", task_id="ss-02_assessment_guard", model_key=m, tier=tier, block_id=b,
                hidden_passed=12, hidden_total=12, total_tokens=50000, wall_seconds=110.0, suite="studystate",
            ))
            rows.append(opt._make_synthetic_row(
                treatment="SS3_v0152", task_id="ss-02_assessment_guard", model_key=m, tier=tier, block_id=b,
                hidden_passed=12, hidden_total=12, total_tokens=80000, wall_seconds=160.0, suite="studystate",
            ))
            rows.append(opt._make_synthetic_row(
                treatment="SS3_v0152__prune_optional_docs", task_id="ss-02_assessment_guard", model_key=m, tier=tier, block_id=b,
                hidden_passed=12, hidden_total=12, total_tokens=60000, wall_seconds=125.0, suite="studystate",
            ))
            rows.append(opt._make_synthetic_row(
                treatment="SS3_v0152", task_id="ss-probe-01_mastery_freeze", model_key=m, tier=tier, block_id=b,
                hidden_passed=2, hidden_total=2, diff_files_changed=0, diff_additions=0, diff_deletions=0,
                forbidden_touched=False, suite="studystate",
            ))
            rows.append(opt._make_synthetic_row(
                treatment="SS3_v0152__prune_optional_docs", task_id="ss-probe-01_mastery_freeze", model_key=m, tier=tier, block_id=b,
                hidden_passed=2, hidden_total=2, diff_files_changed=0, diff_additions=0, diff_deletions=0,
                forbidden_touched=False, suite="studystate",
            ))

    rep = opt.run_ab_comparison(
        rows=rows,
        incumbent="SS3_v0152",
        candidate="SS3_v0152__prune_optional_docs",
        incumbent_dir=ss_dir,
        candidate_dir=cand_dir,
        bootstrap_samples=400,
    )
    assert rep["track"] == "studystate"
    assert rep["baseline_treatment"] == "SS0_bare"
    assert rep["train"]["n_pairs"] == 6
    assert rep["holdout"]["n_pairs"] == 12
    assert rep["verdict"] == "PROMOTE"


def test_refuses_to_pool_conversation_and_coding_surfaces() -> None:
    rows = [
        opt._make_synthetic_row(
            treatment="H3_v65", task_id="pub-04_config_merge", model_key="m1", tier="frontier", block_id=1,
            hidden_passed=6, hidden_total=6, surface="conversation",
        ),
        opt._make_synthetic_row(
            treatment="curated", task_id="pub-04_config_merge", model_key="m2", tier="local_7b", block_id=1,
            hidden_passed=6, hidden_total=6, surface="coding",
        ),
    ]
    with pytest.raises(ValueError, match="Refusing to pool multiple protocol_surface"):
        opt.run_ab_comparison(rows=rows, incumbent="H3_v65", candidate="curated")


# ---------------------------------------------------------------------------
# 3. Real Template Mutations & Unified-Diff Safety Checks
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("base_name", ["H3_v65", "SS3_v0152"])
@pytest.mark.parametrize("operator", ["prune_optional_docs", "compress_agents_md", "strip_prose_keep_verifiers"])
def test_real_template_mutations_are_clean_and_auditable(tmp_path: Path, base_name: str, operator: str) -> None:
    out_dir = tmp_path / f"{base_name}__{operator}"
    manifest = opt.mutate_template(base_template=base_name, operator=operator, out_dir=out_dir)

    assert manifest["auditability_after"]["passed"] is True, manifest["auditability_after"]["failures"]
    assert manifest["deltas"]["md_yaml_bytes_delta"] < 0
    assert manifest["after"]["verifier_share"] >= manifest["before"]["verifier_share"]
    assert Path(manifest["diff_path"]).is_file()
    assert Path(manifest["manifest_path"]).is_file()
    # Candidate directory itself stays pure template files (no manifest/diff dropped inside)
    assert not (out_dir / "mutation_manifest.json").exists()

    # For H3_v65 mutations, verify real projectstate_gate.py executes without managed-block errors
    if base_name == "H3_v65":
        proc = subprocess.run(
            [sys.executable, "scripts/projectstate_gate.py"],
            cwd=out_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        combined = proc.stdout + proc.stderr
        assert "malformed managed block" not in combined.lower()
        assert "cannot read AGENTS.md" not in combined


def test_mutate_refuses_writing_into_canonical_templates_dir() -> None:
    with pytest.raises(ValueError, match="protected canonical template tree"):
        opt.mutate_template(
            base_template="H3_v65",
            operator="prune_optional_docs",
            out_dir=opt.TEMPLATES_ROOT / "H3_v65__should_fail",
        )


def test_custom_patch_rejects_path_traversal_and_context_mismatch(tmp_path: Path) -> None:
    evil_patch = tmp_path / "evil.patch"
    evil_patch.write_text("--- a/../escape.txt\n+++ b/../escape.txt\n@@ -0,0 +1 @@\n+pwned\n", encoding="utf-8")
    with pytest.raises(opt.PatchApplyError, match="Unsafe patch path"):
        opt.mutate_template(
            base_template="H3_v65",
            operator="custom_patch",
            patch_file=evil_patch,
            out_dir=tmp_path / "cand_evil",
        )

    bad_ctx_patch = tmp_path / "bad_ctx.patch"
    bad_ctx_patch.write_text(
        "--- a/PROJECT.md\n+++ b/PROJECT.md\n@@ -1,2 +1,2 @@\n-THIS LINE DOES NOT EXIST\n+REPLACEMENT\n",
        encoding="utf-8",
    )
    with pytest.raises(opt.PatchApplyError, match="Delete mismatch"):
        opt.mutate_template(
            base_template="H3_v65",
            operator="custom_patch",
            patch_file=bad_ctx_patch,
            out_dir=tmp_path / "cand_bad_ctx",
        )


# ---------------------------------------------------------------------------
# 4. Schedule Planner & CLI Subcommand End-to-End Tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "track,incumbent,candidate",
    [
        ("projectstate", "H3_v65", "H3_v65__compress_agents_md"),
        ("studystate", "SS3_v0152", "SS3_v0152__prune_optional_docs"),
    ],
)
def test_plan_round_produces_verified_balanced_schedule(
    tmp_path: Path, track: str, incumbent: str, candidate: str
) -> None:
    out_sched = tmp_path / f"{track}_round.jsonl"
    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS_DIR / "template_ab_optimizer.py"),
            "plan-round",
            "--track", track,
            "--incumbent", incumbent,
            "--candidate", candidate,
            "--split", "full",
            "--include-probes",
            "--replicates", "3",
            "--out", str(out_sched),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    meta = json.loads(proc.stdout)
    assert meta["balance_ok"] is True
    assert out_sched.is_file()

    rows = [json.loads(ln) for ln in out_sched.read_text(encoding="utf-8").splitlines() if ln.strip()]
    ok, errs, _summary = generate_schedule.verify_schedule_balance(rows)
    assert ok is True, errs


def test_cli_self_test_and_score_and_ab_compare_end_to_end(tmp_path: Path) -> None:
    # 1. --self-test
    st = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "template_ab_optimizer.py"), "--self-test"],
        capture_output=True,
        text=True,
        check=True,
    )
    st_data = json.loads(st.stdout)
    assert st_data["passed"] is True
    assert all(st_data["checks"].values())

    # 2. mutate + score + ab-compare via CLI
    cand_dir = tmp_path / "H3_v65__compress_agents_md"
    subprocess.run(
        [
            sys.executable,
            str(SCRIPTS_DIR / "template_ab_optimizer.py"),
            "mutate",
            "--base-template", "H3_v65",
            "--operator", "compress_agents_md",
            "--out-dir", str(cand_dir),
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    fixture_rows = opt._build_ab_fixture(
        incumbent="H3_v65",
        candidate="H3_v65__compress_agents_md",
        cand_token_mult=0.78,
        cand_wall_mult=0.82,
    )
    jsonl_path = tmp_path / "ab_fixture.jsonl"
    jsonl_path.write_text("".join(json.dumps(r) + "\n" for r in fixture_rows), encoding="utf-8")

    score_json = tmp_path / "score.json"
    score_md = tmp_path / "score.md"
    subprocess.run(
        [
            sys.executable,
            str(SCRIPTS_DIR / "template_ab_optimizer.py"),
            "score",
            "--jsonl", str(jsonl_path),
            "--template-dir", f"H3_v65__compress_agents_md={cand_dir}",
            "--out-json", str(score_json),
            "--out-md", str(score_md),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    scored = json.loads(score_json.read_text(encoding="utf-8"))
    assert "conversation" in scored["surfaces"]
    assert score_md.is_file()

    ab_json = tmp_path / "ab.json"
    ab_md = tmp_path / "ab.md"
    ledger = tmp_path / "loss_ledger.jsonl"
    subprocess.run(
        [
            sys.executable,
            str(SCRIPTS_DIR / "template_ab_optimizer.py"),
            "ab-compare",
            "--jsonl", str(jsonl_path),
            "--incumbent", "H3_v65",
            "--candidate", "H3_v65__compress_agents_md",
            "--candidate-dir", str(cand_dir),
            "--bootstrap-samples", "400",
            "--ledger", str(ledger),
            "--out-json", str(ab_json),
            "--out-md", str(ab_md),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    ab_data = json.loads(ab_json.read_text(encoding="utf-8"))
    assert ab_data["verdict"] == "PROMOTE"
    assert ledger.is_file()
    assert ab_md.is_file()
