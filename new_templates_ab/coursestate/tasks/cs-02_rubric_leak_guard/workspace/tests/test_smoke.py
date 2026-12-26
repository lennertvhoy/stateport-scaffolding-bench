from lab_guard import RubricItem, audit_lab_files, grade_submission, validate_rubric


def test_smoke_valid_rubric_and_passing_grade():
    rubric = [
        RubricItem("parsing", 30),
        RubricItem("core_logic", 40),
        RubricItem("edge_cases", 30),
    ]
    v = validate_rubric(rubric)
    assert v.valid is True
    assert v.total_points == 100

    res = grade_submission(rubric, {"parsing", "core_logic"})
    assert res.earned_points == 70
    assert res.passed is True
    assert res.missing_criteria == ("edge_cases",)


def test_smoke_clean_lab_files_have_no_leaks():
    findings = audit_lab_files(
        starter_files={"lab.py": "def solve(x):\n    return 0\n"},
        solution_files={"lab.py": "def solve(x):\n    return x * 2\n"},
    )
    assert findings == []
