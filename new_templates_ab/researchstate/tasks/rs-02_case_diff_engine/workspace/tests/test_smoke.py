from case_diff import CaseOutcome, compare_runs, wilson_interval


def test_smoke_clean_improvement():
    base = [CaseOutcome("c1", True, 0.9), CaseOutcome("c2", False, 0.4)]
    cand = [CaseOutcome("c1", True, 0.95), CaseOutcome("c2", True, 0.85)]
    report = compare_runs(base, cand)
    assert report.verdict == "IMPROVED"
    assert report.hidden_swap_detected is False
    assert report.candidate_pass_rate > report.baseline_pass_rate


def test_smoke_wilson_interval_brackets_proportion():
    lo, hi = wilson_interval(8, 10)
    assert 0.0 <= lo < 0.8 < hi <= 1.0
