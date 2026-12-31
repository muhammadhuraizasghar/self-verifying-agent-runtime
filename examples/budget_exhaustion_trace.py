"""Run a plan that exhausts its cost budget and inspect the trace.

Run from the repository root after installing the package:

    python examples/budget_exhaustion_trace.py

The planner proposes three arithmetic steps at one cost unit each, but the
budget allows only two units. The runtime stops before the third step,
records a ``budget_exceeded`` failure, and returns a structured trace that
can be logged or diffed as JSON. Budgets are checked before every step and
accumulate across repair attempts, so a planner cannot spend its way out
of a failure loop.
"""

from __future__ import annotations

import json

from self_verifying_agent_runtime import (
    AgentRuntime,
    Budget,
    Plan,
    Step,
    Task,
    default_registry,
)


class ThreeStepPlanner:
    """Always propose the same three-step plan."""

    def plan(self, task, feedback):
        return Plan(
            steps=[
                Step(
                    id=f"add-{n}",
                    tool_name="arithmetic",
                    arguments={"operation": "add", "left": n, "right": 1},
                    is_final=(n == 3),
                )
                for n in (1, 2, 3)
            ],
            rationale="three additions",
        )


def main() -> None:
    runtime = AgentRuntime(
        planner=ThreeStepPlanner(),
        registry=default_registry(),
        budget=Budget(max_steps=10, max_cost_units=2.0, max_wall_time_s=30.0),
    )
    result = runtime.run(
        Task(id="budget-demo", kind="arithmetic", description="Add three times.")
    )

    print(f"success: {result.success}")
    print(f"steps executed: {result.steps_executed}")
    print(f"cost units spent: {result.cost_units}")
    for failure in result.failures:
        print(f"failure: {failure.category.value} at {failure.step_id}: "
              f"{failure.message}")
    print("\ntrace kinds:", [event.kind for event in result.trace])
    print("\nresult as JSON (trace omitted for brevity):")
    payload = result.to_dict()
    payload.pop("trace")
    print(json.dumps(payload, indent=2))

    assert not result.success
    assert result.steps_executed == 2
    assert result.failures[0].category.value == "budget_exceeded"


if __name__ == "__main__":
    main()
