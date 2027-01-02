"""Verifiers: the checks that run between execution and acceptance.

A verifier sees the task, the step, the tool call that was made, its
result, and the history of earlier calls in the run. It either passes the
step or fails it with a category and a reason that is fed back to the
planner. Verifiers are composited: schema checks first, then no-progress
detection, then task-level predicate checks on the final step.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any, Mapping, Optional, Protocol, Sequence, runtime_checkable

from .types import FailureCategory, Step, Task, ToolCall, ToolResult, VerificationResult

History = Sequence[tuple[ToolCall, ToolResult]]


@runtime_checkable
class Verifier(Protocol):
    def verify(
        self,
        task: Task,
        step: Step,
        call: ToolCall,
        result: ToolResult,
        history: History,
    ) -> VerificationResult:
        ...


_TYPE_CHECKS = {
    # NaN and infinity are floats, but neither is a usable number: a
    # NaN final answer satisfies no predicate and poisons every later
    # comparison, so the schema check must reject non-finite values
    # instead of verifying them as numbers.
    "number": lambda v: (
        isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    ),
    "string": lambda v: isinstance(v, str),
    "boolean": lambda v: isinstance(v, bool),
    "object": lambda v: isinstance(v, Mapping),
    "array": lambda v: isinstance(v, (list, tuple)),
}


class SchemaVerifier:
    """Check that a successful result has the declared output shape."""

    def verify(self, task, step, call, result, history) -> VerificationResult:
        if not result.success:
            category = (
                FailureCategory.INVALID_TOOL_CALL
                if result.cost_units == 0.0
                else FailureCategory.TOOL_ERROR
            )
            return VerificationResult.fail(
                category,
                result.error or "tool call failed",
                {"tool": result.tool_name},
            )
        for key, type_name in step.output_schema.items():
            if key not in result.output:
                return VerificationResult.fail(
                    FailureCategory.VERIFICATION_FAILED,
                    f"output is missing required key '{key}'",
                    {"key": key},
                )
            check = _TYPE_CHECKS.get(type_name)
            if check is None:
                # A misspelled type name must not silently disable the
                # check: the step declared a contract the verifier cannot
                # evaluate, so the output is not verified.
                return VerificationResult.fail(
                    FailureCategory.VERIFICATION_FAILED,
                    f"output key '{key}' declares unknown schema type "
                    f"'{type_name}'",
                    {"key": key, "declared_type": type_name},
                )
            if not check(result.output[key]):
                return VerificationResult.fail(
                    FailureCategory.VERIFICATION_FAILED,
                    f"output key '{key}' is not of type {type_name}",
                    {"key": key, "actual": repr(result.output[key])},
                )
        return VerificationResult.ok("output shape matches the declared schema")


class NoProgressVerifier:
    """Fail a final step that repeats an identical call and result.

    This is the loop guard: if a repaired plan produces exactly the same
    final answer as an earlier attempt, further attempts will not change
    the outcome. Non-final setup steps are exempt — a repaired plan
    legitimately re-runs them (for example, recomputing a subtotal before
    applying a discount that the first plan skipped).
    """

    def verify(self, task, step, call, result, history) -> VerificationResult:
        if not step.is_final:
            return VerificationResult.ok("not a final step")
        signature = self._signature(call, result)
        for prev_call, prev_result in history:
            if self._signature(prev_call, prev_result) == signature:
                return VerificationResult.fail(
                    FailureCategory.NO_PROGRESS,
                    "identical tool call produced an identical result as an "
                    "earlier step; the run is not making progress",
                    {"tool": call.tool_name},
                )
        return VerificationResult.ok("step made progress")

    @staticmethod
    def _signature(call: ToolCall, result: ToolResult) -> str:
        return json.dumps(
            {
                "tool": call.tool_name,
                "arguments": call.arguments,
                "output": dict(result.output),
                "success": result.success,
            },
            sort_keys=True,
            default=str,
        )


class PredicateVerifier:
    """Recompute the expected answer for the final step and compare.

    The recomputation is independent of the plan: it derives the expected
    result directly from the task inputs, so a plan that skips a step,
    aggregates the wrong records, or uses an approximate constant is caught
    even though every individual tool call succeeded.
    """

    def verify(self, task, step, call, result, history) -> VerificationResult:
        if not step.is_final or not result.success:
            return VerificationResult.ok("not a final step")
        expected = self._expected(task)
        if expected is None:
            return VerificationResult.ok("no predicate registered for this task kind")
        for key, expected_value in expected.items():
            actual = result.output.get(key)
            if not self._matches(actual, expected_value):
                return VerificationResult.fail(
                    FailureCategory.VERIFICATION_FAILED,
                    f"final output '{key}' does not match the value derived "
                    f"from the task inputs",
                    {"key": key, "expected": expected_value, "actual": actual},
                )
        return VerificationResult.ok("final output matches the task inputs")

    @staticmethod
    def _matches(actual: Any, expected: Any) -> bool:
        # A boolean is not the number 1/0 and a numeric string is not a
        # number: float(True) and float("1.0") both convert cleanly, so
        # without the type guard a wrong-typed final output verified as
        # correct whenever its coerced value happened to match.
        if isinstance(actual, bool) != isinstance(expected, bool):
            return False
        if isinstance(expected, (int, float)) and not isinstance(expected, bool):
            if not isinstance(actual, (int, float)):
                return False
            return abs(float(actual) - float(expected)) <= 0.005
        return actual == expected

    def _expected(self, task: Task) -> Optional[Mapping[str, Any]]:
        inputs = task.inputs
        if task.kind == "invoice_total":
            subtotal = sum(
                float(i["price"]) * int(i["quantity"]) for i in inputs["items"]
            )
            discounted = round(subtotal * (1.0 - float(inputs["discount_rate"])), 6)
            total = round(discounted * (1.0 + float(inputs["tax_rate"])), 6)
            return {"value": total}
        if task.kind == "record_summary":
            records = [
                r
                for r in inputs["records"]
                if r.get(inputs["filter_field"]) == inputs["filter_value"]
            ]
            total = round(sum(float(r[inputs["field"]]) for r in records), 6)
            return {"total": total, "count": len(records)}
        if task.kind == "field_extraction":
            text = str(inputs["text"])
            # Same labelled-value shapes the extract_fields tool accepts:
            # case-insensitive labels, and no trailing punctuation absorbed
            # into the expected value.
            email = re.search(
                r"Email:\s*([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})",
                text,
                re.I,
            )
            date = re.search(
                r"Date:\s*(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})", text, re.I
            )
            if email is None or date is None:
                return None
            return {"email": email.group(1), "date": date.group(1)}
        if task.kind == "distance_conversion":
            return {"miles": round(float(inputs["kilometres"]) * 0.621371, 6)}
        if task.kind == "arithmetic":
            left, right = float(inputs["left"]), float(inputs["right"])
            operation = inputs["operation"]
            value = {
                "add": left + right,
                "subtract": left - right,
                "multiply": left * right,
                "divide": left / right if right else float("nan"),
            }[operation]
            return {"value": round(value, 6)}
        return None


class CompositeVerifier:
    """Run verifiers in order; the first failure decides."""

    def __init__(self, verifiers: Sequence[Verifier]) -> None:
        self._verifiers = list(verifiers)

    def verify(self, task, step, call, result, history) -> VerificationResult:
        for verifier in self._verifiers:
            outcome = verifier.verify(task, step, call, result, history)
            if not outcome.passed:
                return outcome
        return VerificationResult.ok("all verifiers passed")


def default_verifier() -> CompositeVerifier:
    return CompositeVerifier(
        [SchemaVerifier(), NoProgressVerifier(), PredicateVerifier()]
    )
