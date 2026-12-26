from course_plan import ModuleSpec, plan_session


def test_smoke_linear_two_module_schedule():
    mods = [
        ModuleSpec(id="mod-01", title="Intro CIDR", duration_minutes=40, prerequisites=()),
        ModuleSpec(id="mod-02", title="Routing", duration_minutes=50, prerequisites=("mod-01",)),
    ]
    plan = plan_session(mods, total_minutes=120, buffer_minutes=15)
    assert plan.order == ("mod-01", "mod-02")
    assert plan.scheduled_minutes == 90
    assert plan.remaining_minutes == 15
    assert plan.slots[0].start_minute == 0
    assert plan.slots[1].end_minute == 90
