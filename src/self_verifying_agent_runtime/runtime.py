"""The runtime loop: plan, execute, verify, repair — within a budget.

One attempt consists of asking the planner for a plan and executing its
steps in order. After each step the verifier runs (when enabled). A
verification failure ends the attempt, is recorded with its category, and
is passed to the planner as feedback for a repaired plan. The loop stops
when a plan completes and verifies, when the planner repeats itself
(no progress), or when any budget limit — steps, cost, or wall time — is
reached. Every transition is appended to a structured trace.
"""

from __future__ import annotations

from typing import Any, Mapping, Optional

from .planner import Planner
from .tools import ToolRegistry
from .types import (
    Budget,
    Clock,
    FailureCategory,
    FailureRecord,
    Feedback,
    RunResult,
    Step,
    Task,
    ToolCall,
    ToolResult,
    TraceEvent,
    VerificationResult,
)
from .verifier import Verifier


class Executor:
    """Executes single steps through the tool registry.

    Argument values of the form ``{"$ref": "step_id.key"}`` are resolved
    from the outputs of earlier steps in the same attempt, which is how
    plans chain tool results without the planner knowing values in advance.
    """

    def __init__(self, registry: ToolRegistry) -> None:
        self._registry = registry

    def execute(
        self, step: Step, outputs: Mapping[str, Mapping[str, Any]]
    ) -> tuple[ToolCall, ToolResult]:
        arguments, error = self._resolve(step.arguments, outputs)
        call = ToolCall(
            step_id=step.id, tool_name=step.tool_name, arguments=arguments
        )
        if error is not None:
            return call, ToolResult(
                step_id=step.id,
                tool_name=step.tool_name,
                success=False,
                error=error,
                cost_units=0.0,
            )
        return call, self._registry.call(call)

    def _resolve(
        self, value: Any, outputs: Mapping[str, Mapping[str, Any]]
    ) -> tuple[Any, Optional[str]]:
        if isinstance(value, Mapping):
            if set(value.keys()) == {"$ref"}:
                ref = str(value["$ref"])
                step_id, _, key = ref.partition(".")
                if step_id not in outputs or key not in outputs[step_id]:
                    return None, f"unresolvable reference: {ref}"
                return outputs[step_id][key], None
            resolved: dict[str, Any] = {}
            for k, v in value.items():
                resolved_value, error = self._resolve(v, outputs)
                if error is not None:
                    return None, error
                resolved[k] = resolved_value
            return resolved, None
        if isinstance(value, (list, tuple)):
            resolved_items = []
            for item in value:
                resolved_item, error = self._resolve(item, outputs)
                if error is not None:
                    return None, error
                resolved_items.append(resolved_item)
            return resolved_items, None
        return value, None


class AgentRuntime:
    def __init__(
        self,
        planner: Planner,
        registry: ToolRegistry,
        verifier: Optional[Verifier] = None,
        budget: Optional[Budget] = None,
    ) -> None:
        self._planner = planner
        self._executor = Executor(registry)
        self._verifier = verifier
        self._budget = budget or Budget()

    @property
    def verifier_enabled(self) -> bool:
        return self._verifier is not None

    def run(self, task: Task) -> RunResult:
        clock = Clock()
        result = RunResult(task_id=task.id, success=False)
        history: list[tuple[ToolCall, ToolResult]] = []
        feedback: Optional[Feedback] = None
        attempt = 0

        def trace(kind: str, step_id: Optional[str], message: str, **data: Any) -> None:
            result.trace.append(
                TraceEvent(
                    index=len(result.trace),
                    kind=kind,
                    attempt=attempt,
                    step_id=step_id,
                    message=message,
                    data=data,
                )
            )

        while True:
            attempt += 1
            result.attempts = attempt
            try:
                plan = self._planner.plan(task, feedback)
            except Exception as exc:
                result.failures.append(
                    FailureRecord(
                        FailureCategory.PLANNER_ERROR, None, str(exc), attempt
                    )
                )
                trace("planner_error", None, str(exc))
                break
            trace(
                "plan_created",
                None,
                plan.rationale or f"plan with {len(plan.steps)} step(s)",
                steps=[s.id for s in plan.steps],
            )

            plan_error = self._validate_plan(plan)
            if plan_error is not None:
                # An empty plan would otherwise report success with no
                # output, and duplicate step ids make $ref chaining
                # ambiguous because later outputs overwrite earlier ones.
                # Neither can be repaired by executing steps, and no steps
                # run, so the step budget cannot stop a replan loop; the
                # run ends here as a planner error.
                result.failures.append(
                    FailureRecord(
                        FailureCategory.PLANNER_ERROR, None, plan_error, attempt
                    )
                )
                trace("planner_error", None, plan_error)
                break

            outputs: dict[str, Mapping[str, Any]] = {}
            attempt_failed = False
            final_output: Mapping[str, Any] = {}

            for step in plan.steps:
                budget_failure = self._check_budget(result, clock)
                if budget_failure is not None:
                    result.failures.append(
                        FailureRecord(budget_failure[0], step.id, budget_failure[1], attempt)
                    )
                    trace("budget_exceeded", step.id, budget_failure[1])
                    attempt_failed = True
                    feedback = None
                    break

                call, tool_result = self._executor.execute(step, outputs)
                result.steps_executed += 1
                result.cost_units = round(
                    result.cost_units + tool_result.cost_units, 6
                )
                trace(
                    "tool_result",
                    step.id,
                    f"{step.tool_name} -> "
                    + ("ok" if tool_result.success else f"error: {tool_result.error}"),
                    output=dict(tool_result.output),
                    cost_units=tool_result.cost_units,
                )

                if self._verifier is not None:
                    try:
                        outcome = self._verifier.verify(
                            task, step, call, tool_result, history
                        )
                    except Exception as exc:
                        # A verifier that raises (for example a predicate
                        # recomputation over malformed task inputs) must
                        # fail the attempt with a recorded category, like
                        # a planner error, not crash the whole run and
                        # lose the trace accumulated so far.
                        outcome = VerificationResult.fail(
                            FailureCategory.VERIFICATION_FAILED,
                            f"verifier raised {type(exc).__name__}: {exc}",
                            {"tool": step.tool_name},
                        )
                    history.append((call, tool_result))
                    if not outcome.passed:
                        category = outcome.category or FailureCategory.VERIFICATION_FAILED
                        result.failures.append(
                            FailureRecord(category, step.id, outcome.reason, attempt)
                        )
                        trace(
                            "verification_failed",
                            step.id,
                            outcome.reason,
                            category=category.value,
                            details=dict(outcome.details),
                        )
                        feedback = Feedback(
                            attempt=attempt,
                            category=category,
                            step_id=step.id,
                            message=outcome.reason,
                            details=outcome.details,
                        )
                        attempt_failed = True
                        break
                    trace("verification_passed", step.id, outcome.reason)
                else:
                    history.append((call, tool_result))
                    if not tool_result.success:
                        category = (
                            FailureCategory.INVALID_TOOL_CALL
                            if tool_result.cost_units == 0.0
                            else FailureCategory.TOOL_ERROR
                        )
                        result.failures.append(
                            FailureRecord(
                                category,
                                step.id,
                                tool_result.error or "tool call failed",
                                attempt,
                            )
                        )
                        attempt_failed = True
                        feedback = None
                        break

                outputs[step.id] = tool_result.output
                if step.is_final:
                    final_output = tool_result.output

            if not attempt_failed:
                result.success = True
                result.output = dict(final_output)
                trace(
                    "run_finished",
                    None,
                    "plan completed and verified"
                    if self._verifier is not None
                    else "plan completed (verification disabled)",
                )
                break

            # Stop conditions after a failed attempt.
            if feedback is None:
                break  # budget exhausted or unverified tool failure
            if feedback.category is FailureCategory.NO_PROGRESS:
                trace("run_finished", None, "stopped: no progress")
                break
            if result.steps_executed >= self._budget.max_steps:
                result.failures.append(
                    FailureRecord(
                        FailureCategory.MAX_STEPS,
                        None,
                        f"step budget of {self._budget.max_steps} reached",
                        attempt,
                    )
                )
                trace("run_finished", None, "stopped: max steps reached")
                break
            trace(
                "replan",
                feedback.step_id,
                f"repairing after {feedback.category.value}: {feedback.message}",
            )

        result.wall_time_s = clock.elapsed()
        return result

    @staticmethod
    def _validate_plan(plan) -> Optional[str]:
        if not plan.steps:
            return "planner returned an empty plan"
        seen: set[str] = set()
        for step in plan.steps:
            if step.id in seen:
                return f"planner returned duplicate step id: {step.id}"
            seen.add(step.id)
        final_steps = [step for step in plan.steps if step.is_final]
        if not final_steps:
            # Without a final step the run would report success with an
            # empty output: no step's result is the answer, and predicate
            # verification never runs on anything.
            return "planner returned a plan with no final step"
        if len(final_steps) > 1:
            return "planner returned a plan with multiple final steps"
        if not plan.steps[-1].is_final:
            # Steps after the final step would execute after the answer was
            # already verified, so their effects are neither checked nor
            # part of the reported output.
            return "planner returned a plan whose final step is not last"
        return None

    def _check_budget(
        self, result: RunResult, clock: Clock
    ) -> Optional[tuple[FailureCategory, str]]:
        if result.steps_executed >= self._budget.max_steps:
            return (
                FailureCategory.MAX_STEPS,
                f"step budget of {self._budget.max_steps} reached",
            )
        if result.cost_units >= self._budget.max_cost_units:
            return (
                FailureCategory.BUDGET_EXCEEDED,
                f"cost budget of {self._budget.max_cost_units} units reached",
            )
        if clock.elapsed() >= self._budget.max_wall_time_s:
            return (
                FailureCategory.BUDGET_EXCEEDED,
                f"wall-time budget of {self._budget.max_wall_time_s}s reached",
            )
        return None
