"""Diagnose three failed runs by failure category instead of by message text.

Run from the repository root after installing the package:

    python examples/failure_category_diagnosis.py

Each scenario fails for a different reason, and the category on the
FailureRecord is what tells an operator where the fix belongs:

* ``planner_error``   -- the plan itself is malformed (here: no final step),
  so no tool ever ran and the planner is the thing to fix.
* ``tool_error``      -- a tool raised (here: division by zero); the plan was
  well formed, the arguments were not survivable.
* ``budget_exceeded`` -- the run was stopped by the cost budget before it
  could finish, which is a limits decision, not a correctness bug.

Branching on the category keeps alerting and retry policy stable when the
human-readable messages change.
"""

from __future__ import annotations

from self_verifying_agent_runtime import (
    AgentRuntime,
    Budget,
    FailureCategory,
    Plan,
    Step,
    Task,
    default_registry,
    default_verifier,
)

TASK = Task(
    id="example-diagnosis",
    kind="arithmetic",
    description="Divide 10 by the divisor in the inputs.",
    inputs={"left": 10, "right": 0},
)

ADVICE = {
    FailureCategory.PLANNER_ERROR: "fix the planner output contract",
    FailureCategory.TOOL_ERROR: "validate arguments before dispatch",
    FailureCategory.BUDGET_EXCEEDED: "raise the budget or shorten the plan",
    FailureCategory.MAX_STEPS: "raise max_steps or shorten the plan",
    FailureCategory.INVALID_TOOL_CALL: "fix the tool name or arguments",
    FailureCategory.VERIFICATION_FAILED: "inspect the verifier details",
    FailureCategory.NO_PROGRESS: "the repair loop is repeating itself",
}


class NoFinalStepPlanner:
    """Returns a well-formed tool call but never marks an answer step."""

    def plan(self, task, feedback):
        return Plan(
            steps=(
                Step(
                    id="divide",
                    tool_name="arithmetic",
                    arguments={"operation": "divide", "left": 10, "right": 2},
                ),
            )
        )


class DivideByZeroPlanner:
    def plan(self, task, feedback):
        return Plan(
            steps=(
                Step(
                    id="divide",
                    tool_name="arithmetic",
                    arguments={
                        "operation": "divide",
                        "left": task.inputs["left"],
                        "right": task.inputs["right"],
                    },
                    output_schema={"value": "number"},
                    is_final=True,
                ),
            )
        )


class TwoStepPlanner:
    """Two paid steps; a one-unit cost budget stops the second."""

    def plan(self, task, feedback):
        return Plan(
            steps=(
                Step(
                    id="first",
                    tool_name="arithmetic",
                    arguments={"operation": "add", "left": 1, "right": 2},
                ),
                Step(
                    id="second",
                    tool_name="arithmetic",
                    arguments={"operation": "add", "left": 3, "right": 4},
                    output_schema={"value": "number"},
                    is_final=True,
                ),
            )
        )


def diagnose(name: str, runtime: AgentRuntime) -> FailureCategory:
    result = runtime.run(TASK)
    assert not result.success, name
    # The first failure is the root cause; later records are the repair loop
    # retrying (and eventually exhausting the step budget) because this
    # planner ignores the feedback it is given.
    failure = result.failures[0]
    print(
        f"{name}: category={failure.category.value} "
        f"steps_executed={result.steps_executed} "
        f"advice={ADVICE[failure.category]!r} detail={failure.message!r}"
    )
    return failure.category


def main() -> None:
    registry = default_registry()
    categories = [
        diagnose(
            "no final step",
            AgentRuntime(
                planner=NoFinalStepPlanner(),
                registry=registry,
                verifier=default_verifier(),
            ),
        ),
        diagnose(
            "division by zero",
            AgentRuntime(
                planner=DivideByZeroPlanner(),
                registry=registry,
                verifier=default_verifier(),
            ),
        ),
        diagnose(
            "cost budget",
            AgentRuntime(
                planner=TwoStepPlanner(),
                registry=registry,
                verifier=default_verifier(),
                budget=Budget(max_steps=10, max_cost_units=1.0),
            ),
        ),
    ]
    assert categories == [
        FailureCategory.PLANNER_ERROR,
        FailureCategory.TOOL_ERROR,
        FailureCategory.BUDGET_EXCEEDED,
    ]


if __name__ == "__main__":
    main()
