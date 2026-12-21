from self_verifying_agent_runtime.evaluation import benchmark_suite, run_evaluation


def test_benchmark_suite_shape():
    suite = benchmark_suite()
    assert len(suite) == 10
    groups = {bench.group for bench in suite}
    assert groups == {"straightforward", "fault_exercising"}


def test_verifier_improves_task_success():
    off = run_evaluation(verifier_enabled=False)
    on = run_evaluation(verifier_enabled=True)
    assert off.success_rate == 0.5
    assert on.success_rate == 1.0
    # The improvement is not free: repaired tasks take more steps and cost.
    assert on.mean_steps > off.mean_steps
    assert on.mean_cost_units > off.mean_cost_units


def test_straightforward_tasks_pass_either_way():
    for enabled in (False, True):
        report = run_evaluation(verifier_enabled=enabled)
        straightforward = [
            o for o in report.outcomes if o.group == "straightforward"
        ]
        assert all(o.task_success for o in straightforward)
        assert all(o.attempts == 1 for o in straightforward)


def test_evaluation_is_deterministic():
    first = run_evaluation(verifier_enabled=True)
    second = run_evaluation(verifier_enabled=True)
    assert [
        (o.task_id, o.task_success, o.steps, o.cost_units) for o in first.outcomes
    ] == [
        (o.task_id, o.task_success, o.steps, o.cost_units) for o in second.outcomes
    ]
    assert first.failure_category_counts == {"verification_failed": 5}
