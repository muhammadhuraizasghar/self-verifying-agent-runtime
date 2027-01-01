import json
import math

import pytest

from self_verifying_agent_runtime.planner import ReferencePlanner
from self_verifying_agent_runtime.runtime import AgentRuntime
from self_verifying_agent_runtime.tools import default_registry
from self_verifying_agent_runtime.types import Budget, FailureCategory, Plan, Step, Task
from self_verifying_agent_runtime.verifier import default_verifier

INVOICE_TASK = Task(
    id="demo-invoice",
    kind="invoice_total",
    description="Invoice total with a 15% discount and 10% tax.",
    inputs={
        "items": [
            {"price": 120.0, "quantity": 2},
            {"price": 30.0, "quantity": 4},
        ],
        "discount_rate": 0.15,
        "tax_rate": 0.1,
    },
)


def _runtime(verifier=True, budget=None, planner=None):
    return AgentRuntime(
        planner=planner or ReferencePlanner(),
        registry=default_registry(),
        verifier=default_verifier() if verifier else None,
        budget=budget,
    )


def test_repair_path_recovers_from_failed_verification():
    result = _runtime().run(INVOICE_TASK)
    assert result.success
    assert result.output["value"] == 336.6
    assert result.attempts == 2
    assert [f.category for f in result.failures] == [
        FailureCategory.VERIFICATION_FAILED
    ]


def test_without_verifier_wrong_answer_is_accepted():
    result = _runtime(verifier=False).run(INVOICE_TASK)
    assert result.success  # the runtime cannot tell the answer is wrong
    assert result.output["value"] == 396.0  # discount never applied
    assert result.attempts == 1


def test_trace_is_structured_and_json_serializable():
    result = _runtime().run(INVOICE_TASK)
    kinds = [event.kind for event in result.trace]
    assert kinds[0] == "plan_created"
    assert "verification_failed" in kinds
    assert "replan" in kinds
    assert kinds[-1] == "run_finished"
    payload = json.loads(json.dumps(result.to_dict()))
    assert payload["success"] is True
    assert payload["failures"][0]["category"] == "verification_failed"


def test_step_budget_stops_the_loop():
    result = _runtime(budget=Budget(max_steps=2)).run(INVOICE_TASK)
    assert not result.success
    assert result.steps_executed <= 2
    categories = [f.category for f in result.failures]
    assert FailureCategory.MAX_STEPS in categories


def test_cost_budget_stops_the_loop():
    result = _runtime(budget=Budget(max_cost_units=1.0)).run(INVOICE_TASK)
    assert not result.success
    categories = [f.category for f in result.failures]
    assert FailureCategory.BUDGET_EXCEEDED in categories


def test_wall_time_budget_stops_the_loop():
    result = _runtime(budget=Budget(max_wall_time_s=1e-9)).run(INVOICE_TASK)
    assert not result.success
    assert result.steps_executed == 0
    categories = [f.category for f in result.failures]
    assert FailureCategory.BUDGET_EXCEEDED in categories


class _StubbornPlanner:
    """Always returns the same wrong plan, ignoring feedback."""

    def plan(self, task, feedback):
        return Plan(
            steps=(
                Step(
                    id="convert",
                    tool_name="convert_distance",
                    arguments={"value": 42, "factor": 0.62},
                    output_schema={"miles": "number"},
                    is_final=True,
                ),
            ),
            rationale="same plan every time",
        )


def test_no_progress_detection_stops_repeated_plan():
    task = Task(
        id="distance",
        kind="distance_conversion",
        description="Convert 42 kilometres to miles.",
        inputs={"kilometres": 42},
    )
    result = _runtime(planner=_StubbornPlanner()).run(task)
    assert not result.success
    categories = [f.category for f in result.failures]
    assert FailureCategory.NO_PROGRESS in categories
    assert result.attempts == 2


class _BrokenPlanner:
    def plan(self, task, feedback):
        return Plan(
            steps=(
                Step(
                    id="nope",
                    tool_name="does_not_exist",
                    arguments={},
                    is_final=True,
                ),
            )
        )


def test_unknown_tool_is_an_invalid_tool_call():
    result = _runtime(planner=_BrokenPlanner()).run(INVOICE_TASK)
    assert not result.success
    categories = [f.category for f in result.failures]
    assert FailureCategory.INVALID_TOOL_CALL in categories


@pytest.mark.parametrize(
    "kwargs",
    [
        {"max_cost_units": math.nan},
        {"max_cost_units": math.inf},
        {"max_wall_time_s": math.nan},
        {"max_wall_time_s": math.inf},
        {"max_steps": True},
    ],
)
def test_budget_rejects_limits_that_would_never_trip(kwargs):
    with pytest.raises(ValueError):
        Budget(**kwargs)


class _FixedPlanner:
    def __init__(self, plan):
        self._plan = plan

    def plan(self, task, feedback):
        return self._plan


def test_empty_plan_is_a_planner_error_not_a_success():
    result = _runtime(planner=_FixedPlanner(Plan(steps=[]))).run(INVOICE_TASK)
    assert not result.success
    assert result.steps_executed == 0
    assert [f.category for f in result.failures] == [
        FailureCategory.PLANNER_ERROR
    ]


def test_duplicate_step_ids_are_rejected_before_execution():
    plan = Plan(
        steps=[
            Step(
                id="calc",
                tool_name="arithmetic",
                arguments={"operation": "add", "left": 1, "right": 2},
            ),
            Step(
                id="calc",
                tool_name="arithmetic",
                arguments={"operation": "add", "left": 3, "right": 4},
                is_final=True,
            ),
        ]
    )
    result = _runtime(planner=_FixedPlanner(plan)).run(INVOICE_TASK)
    assert not result.success
    assert result.steps_executed == 0
    assert result.failures[0].category is FailureCategory.PLANNER_ERROR
    assert "duplicate step id" in result.failures[0].message


class _StepsPlanner:
    def __init__(self, steps):
        self._steps = steps

    def plan(self, task, feedback):
        return Plan(steps=self._steps)


def _arithmetic_step(step_id, is_final=False):
    return Step(
        id=step_id,
        tool_name="arithmetic",
        arguments={"operation": "add", "left": 1, "right": 2},
        is_final=is_final,
    )


@pytest.mark.parametrize(
    "steps, message",
    [
        ([_arithmetic_step("only")], "no final step"),
        (
            [_arithmetic_step("a", True), _arithmetic_step("b", True)],
            "multiple final steps",
        ),
        (
            [_arithmetic_step("a", True), _arithmetic_step("b")],
            "final step is not last",
        ),
    ],
)
def test_plan_without_single_trailing_final_step_is_a_planner_error(steps, message):
    runtime = AgentRuntime(
        planner=_StepsPlanner(steps),
        registry=default_registry(),
        verifier=default_verifier(),
    )
    result = runtime.run(INVOICE_TASK)
    assert not result.success
    assert result.steps_executed == 0
    assert result.failures[0].category is FailureCategory.PLANNER_ERROR
    assert message in result.failures[0].message


def test_budget_rejects_fractional_steps_and_boolean_limits():
    with pytest.raises(ValueError):
        Budget(max_steps=2.5)
    with pytest.raises(ValueError):
        Budget(max_steps="5")
    with pytest.raises(ValueError):
        Budget(max_cost_units=True)
    with pytest.raises(ValueError):
        Budget(max_wall_time_s=False)


def test_verifier_exception_fails_attempt_instead_of_crashing_run():
    class ExplodingVerifier:
        def verify(self, task, step, call, result, history):
            raise RuntimeError("predicate blew up")

    runtime = AgentRuntime(
        planner=ReferencePlanner(),
        registry=default_registry(),
        verifier=ExplodingVerifier(),
        budget=Budget(max_steps=3),
    )
    task = Task(
        id="arith",
        kind="arithmetic",
        description="Add.",
        inputs={"operation": "add", "left": 1, "right": 2},
    )
    result = runtime.run(task)
    assert not result.success
    assert result.failures
    assert result.failures[0].category is FailureCategory.VERIFICATION_FAILED
    assert "verifier raised RuntimeError" in result.failures[0].message
    assert result.trace  # trace survives for diagnosis
