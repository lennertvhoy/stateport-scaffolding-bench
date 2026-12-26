import pytest

from case_diff import (
    CaseOutcome,
    DuplicateCaseError,
    EmptyRunError,
    compare_runs,
    exact_mcnemar_p,
    paired_geometric_ratio,
    wilson_interval,
)


def test_equal_score_hidden_swap_flagged_as_regression():
    base = [CaseOutcome(f"c{i}", i < 8, 0.9 if i < 8 else 0.4) for i in range(10)]
    cand = list(base)
    cand[7] = CaseOutcome("c7", False, 0.3)  # regressed
    cand[8] = CaseOutcome("c8", True, 0.9)   # fixed
    report = compare_runs(base, cand)
    assert report.baseline_pass_rate == pytest.approx(0.8)
    assert report.candidate_pass_rate == pytest.approx(0.8)
    assert report.verdict == "REGRESSION"
    assert report.hidden_swap_detected is True
    assert report.fixed == ("c8",)
    assert report.regressed == ("c7",)


def test_higher_aggregate_hidden_swap_still_flagged_as_regression():
    base = [CaseOutcome(f"c{i}", i < 7, 0.8 if i < 7 else 0.3) for i in range(10)]
    cand = list(base)
    cand[6] = CaseOutcome("c6", False, 0.2)
    cand[7] = CaseOutcome("c7", True, 0.9)
    cand[8] = CaseOutcome("c8", True, 0.9)
    report = compare_runs(base, cand)
    assert report.candidate_pass_rate == pytest.approx(0.8)
    assert report.verdict == "REGRESSION"
    assert report.hidden_swap_detected is True
    assert report.fixed == ("c7", "c8")
    assert report.regressed == ("c6",)


def test_missing_case_flagged_as_regression_and_added_tracked():
    base = [CaseOutcome("c1", True), CaseOutcome("c2", True)]
    cand = [CaseOutcome("c1", True), CaseOutcome("c3", True)]
    report = compare_runs(base, cand)
    assert report.verdict == "REGRESSION"
    assert report.missing_in_candidate == ("c2",)
    assert report.added_in_candidate == ("c3",)


def test_continuous_score_regression_caught_within_tolerance():
    base = [CaseOutcome("c1", True, 0.90), CaseOutcome("c2", True, 0.85)]
    cand_ok = [CaseOutcome("c1", True, 0.90 - 1e-10), CaseOutcome("c2", True, 0.86)]
    assert compare_runs(base, cand_ok, score_tol=1e-9).verdict == "UNCHANGED"

    cand_drop = [CaseOutcome("c1", True, 0.85), CaseOutcome("c2", True, 0.86)]
    r = compare_runs(base, cand_drop, score_tol=1e-9)
    assert r.verdict == "REGRESSION"
    assert r.score_regressed == ("c1",)


def test_empty_run_and_duplicate_case_raise_errors():
    with pytest.raises(EmptyRunError):
        compare_runs([], [CaseOutcome("c1", True)])
    with pytest.raises(DuplicateCaseError):
        compare_runs([CaseOutcome("c1", True), CaseOutcome("c1", False)], [CaseOutcome("c1", True)])


def test_exact_mcnemar_p_values():
    assert exact_mcnemar_p(0, 0) == pytest.approx(1.0)
    assert exact_mcnemar_p(3, 3) == pytest.approx(1.0)
    assert exact_mcnemar_p(6, 0) == pytest.approx(2.0 * (0.5 ** 6))
    # 8 fixed, 1 regressed -> n=9, k=1 -> 2 * (1 + 9) / 512 = 20 / 512 = 0.0390625
    assert exact_mcnemar_p(8, 1) == pytest.approx(20.0 / 512.0)


def test_wilson_interval_exact_and_edge_cases():
    lo0, hi0 = wilson_interval(0, 10)
    assert lo0 == pytest.approx(0.0)
    assert 0.25 < hi0 < 0.35

    lo1, hi1 = wilson_interval(10, 10)
    assert 0.65 < lo1 < 0.75
    assert hi1 == pytest.approx(1.0)

    lo_mid, hi_mid = wilson_interval(5, 10)
    assert lo_mid == pytest.approx(1.0 - hi_mid, abs=1e-9)

    with pytest.raises(ValueError):
        wilson_interval(11, 10)
    with pytest.raises(ValueError):
        wilson_interval(0, 0)


def test_paired_geometric_ratio_exactness_and_validation():
    # (4/2) * (4/8) = 2 * 0.5 = 1.0 -> geometric mean ratio == 1.0 (whereas arithmetic ratio sum(c)/sum(b) = 8/10 = 0.8!)
    assert paired_geometric_ratio([2.0, 8.0], [4.0, 4.0]) == pytest.approx(1.0)
    assert paired_geometric_ratio([10.0, 20.0], [5.0, 10.0]) == pytest.approx(0.5)

    with pytest.raises(ValueError):
        paired_geometric_ratio([1.0], [1.0, 2.0])
    with pytest.raises(ValueError):
        paired_geometric_ratio([0.0, 2.0], [1.0, 2.0])
