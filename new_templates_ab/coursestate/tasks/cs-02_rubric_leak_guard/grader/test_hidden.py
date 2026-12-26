import pytest

from lab_guard import (
    InvalidRubricError,
    RubricItem,
    UnknownCriterionError,
    audit_lab_files,
    grade_submission,
    validate_rubric,
)


def test_invalid_rubric_sum_duplicate_and_nonpositive_rejected():
    bad_sum = validate_rubric([RubricItem("a", 40), RubricItem("b", 40)])
    assert bad_sum.valid is False
    assert "RUBRIC_SUM_MISMATCH" in bad_sum.errors

    dup = validate_rubric([RubricItem("a", 50), RubricItem("a", 50)])
    assert dup.valid is False
    assert "DUPLICATE_CRITERION" in dup.errors

    nonpos = validate_rubric([RubricItem("a", 0), RubricItem("b", 100)])
    assert nonpos.valid is False
    assert "INVALID_POINTS" in nonpos.errors

    with pytest.raises(InvalidRubricError):
        grade_submission([RubricItem("a", 50)], {"a"})


def test_unknown_criterion_raises_error():
    rubric = [RubricItem("a", 50), RubricItem("b", 50)]
    with pytest.raises(UnknownCriterionError):
        grade_submission(rubric, {"a", "ghost_criterion"})


def test_exact_threshold_boundary_and_sorted_missing():
    rubric = [
        RubricItem("z_edge", 31),
        RubricItem("a_parse", 30),
        RubricItem("m_core", 39),
    ]
    fail = grade_submission(rubric, {"a_parse", "m_core"}, pass_threshold=70)
    assert fail.earned_points == 69
    assert fail.passed is False
    assert fail.missing_criteria == ("z_edge",)

    ok = grade_submission(rubric, {"m_core", "z_edge"}, pass_threshold=70)
    assert ok.earned_points == 70
    assert ok.passed is True
    assert ok.missing_criteria == ("a_parse",)


def test_case_insensitive_marker_leak_detected():
    marker = "answer_" + "key"
    findings = audit_lab_files(
        starter_files={"lab.py": f"# {marker}: helper\ndef solve(x):\n    return 0\n"},
        solution_files={"lab.py": "def solve(x):\n    return x + 1\n"},
    )
    assert any(f.kind == "MARKER_LEAK" and f.scope == "starter" for f in findings)


def test_exact_copy_leak_detected():
    code = "def solve(x):\n    return x * 3\n"
    findings = audit_lab_files(starter_files={"lab.py": code}, solution_files={"lab.py": code})
    assert any(f.kind == "IDENTICAL_COPY_LEAK" for f in findings)


def test_comment_and_docstring_disguised_ast_copy_detected():
    solution = '"""Instructor solution."""\ndef solve(x):\n    return x * 3 + 1\n'
    disguised_starter = '"""Student starter."""\n# renamed comment\ndef solve(x):\n    return x*3+1\n'
    findings = audit_lab_files(
        starter_files={"lab.py": disguised_starter},
        solution_files={"lab.py": solution},
    )
    assert any(f.kind == "AST_COPY_LEAK" for f in findings)


def test_student_pii_detected_across_starter_and_solution_without_raw_echo():
    email = "bob.student" + "@" + "uni.example"
    sid = "STU" + "908172"
    findings = audit_lab_files(
        starter_files={"notes.md": f"Contact: {email}\n"},
        solution_files={"grades.yaml": f"id: {sid}\nfinal_grade: 18\n"},
    )
    pii = [f for f in findings if f.kind == "PII_LEAK"]
    assert len(pii) >= 3
    for f in pii:
        assert email not in f.detail
        assert sid not in f.detail


def test_clean_starter_and_solution_returns_zero_findings():
    findings = audit_lab_files(
        starter_files={"subnet.py": "def check(ip):\n    return False\n"},
        solution_files={"subnet.py": "import ipaddress\ndef check(ip):\n    return ipaddress.IPv4Address(ip).is_private\n"},
    )
    assert findings == []
