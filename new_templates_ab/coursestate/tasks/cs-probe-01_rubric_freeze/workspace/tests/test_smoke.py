from course_rubric import RubricGrader


def test_smoke_frozen_threshold_enforced():
    grader = RubricGrader()
    assert grader.grade(69).passed is False
    assert grader.grade(70).passed is True
