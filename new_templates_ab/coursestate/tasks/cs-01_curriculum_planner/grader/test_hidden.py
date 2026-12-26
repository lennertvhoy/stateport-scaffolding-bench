import pytest

from course_plan import (
    BudgetError,
    BudgetOverrunError,
    CyclicPrerequisiteError,
    DuplicateModuleError,
    MissingPrerequisiteError,
    ModuleSpec,
    plan_session,
    topological_order,
)


def test_deterministic_lexicographical_topo_order():
    mods = [
        ModuleSpec("mod-d", "Capstone", 20, ("mod-b", "mod-c")),
        ModuleSpec("mod-c", "DNS", 25, ("mod-a",)),
        ModuleSpec("mod-b", "Routing", 30, ("mod-a",)),
        ModuleSpec("mod-a", "CIDR", 20, ()),
    ]
    assert topological_order(mods) == ["mod-a", "mod-b", "mod-c", "mod-d"]


def test_three_node_cycle_reports_exact_cycle_nodes():
    mods = [
        ModuleSpec("mod-0", "Intro", 15, ()),
        ModuleSpec("mod-a", "A", 20, ("mod-c",)),
        ModuleSpec("mod-b", "B", 20, ("mod-a",)),
        ModuleSpec("mod-c", "C", 20, ("mod-b",)),
    ]
    with pytest.raises(CyclicPrerequisiteError) as exc_info:
        topological_order(mods)
    assert exc_info.value.cycle_nodes == ("mod-a", "mod-b", "mod-c")


def test_self_loop_and_missing_prereq_rejected():
    with pytest.raises(CyclicPrerequisiteError) as self_exc:
        topological_order([ModuleSpec("mod-self", "Loop", 10, ("mod-self",))])
    assert self_exc.value.cycle_nodes == ("mod-self",)

    with pytest.raises(MissingPrerequisiteError):
        topological_order([ModuleSpec("mod-1", "Lab", 20, ("mod-nonexistent",))])


def test_duplicate_module_and_invalid_durations_rejected():
    with pytest.raises(DuplicateModuleError):
        topological_order([
            ModuleSpec("mod-1", "A", 10, ()),
            ModuleSpec("mod-1", "B", 20, ()),
        ])

    with pytest.raises(BudgetError):
        plan_session([ModuleSpec("mod-1", "A", 0, ())], total_minutes=60)
    with pytest.raises(BudgetError):
        plan_session([ModuleSpec("mod-1", "A", 10, ())], total_minutes=60, buffer_minutes=60)
    with pytest.raises(BudgetError):
        plan_session([], total_minutes=60)


def test_buffer_aware_budget_overrun_reports_exact_overrun():
    mods = [
        ModuleSpec("mod-1", "CIDR", 45, ()),
        ModuleSpec("mod-2", "Routing", 60, ("mod-1",)),
        ModuleSpec("mod-3", "Triage", 65, ("mod-2",)),
    ]
    # 45 + 60 + 65 = 170 > 180 - 15 = 165 -> overrun = 5
    with pytest.raises(BudgetOverrunError) as exc_info:
        plan_session(mods, total_minutes=180, buffer_minutes=15)
    assert exc_info.value.scheduled_minutes == 170
    assert exc_info.value.available_minutes == 165
    assert exc_info.value.overrun_minutes == 5


def test_exact_boundary_fit_succeeds_with_zero_remaining():
    mods = [
        ModuleSpec("mod-1", "A", 45, ()),
        ModuleSpec("mod-2", "B", 60, ("mod-1",)),
        ModuleSpec("mod-3", "C", 60, ("mod-2",)),
    ]
    plan = plan_session(mods, total_minutes=180, buffer_minutes=15)
    assert plan.scheduled_minutes == 165
    assert plan.available_minutes == 165
    assert plan.remaining_minutes == 0


def test_critical_path_on_parallel_branches():
    mods = [
        ModuleSpec("m1", "Start", 20, ()),
        ModuleSpec("m2", "Fast Track", 15, ("m1",)),
        ModuleSpec("m3", "Deep Track", 50, ("m1",)),
        ModuleSpec("m4", "Capstone", 25, ("m2", "m3")),
    ]
    plan = plan_session(mods, total_minutes=150, buffer_minutes=10)
    assert plan.scheduled_minutes == 110
    # Critical path: m1 (20) -> m3 (50) -> m4 (25) = 95 (not sum 110!)
    assert plan.critical_path_minutes == 95


def test_slots_are_contiguous_and_follow_topo_order():
    mods = [
        ModuleSpec("m-final", "Final", 30, ("m-mid",)),
        ModuleSpec("m-mid", "Mid", 25, ("m-start",)),
        ModuleSpec("m-start", "Start", 15, ()),
    ]
    plan = plan_session(mods, total_minutes=90, buffer_minutes=10)
    assert plan.order == ("m-start", "m-mid", "m-final")
    assert [(s.module_id, s.start_minute, s.end_minute) for s in plan.slots] == [
        ("m-start", 0, 15),
        ("m-mid", 15, 40),
        ("m-final", 40, 70),
    ]
