"""Core data types for the self-verifying agent runtime.

These types are deliberately plain dataclasses with JSON-friendly fields so
that plans, traces, and results can be logged, replayed, and diffed without
custom encoders.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Optional, Sequence


class FailureCategory(str, Enum):
    """Taxonomy of the ways a run can fail.

    Every failure recorded by the runtime carries exactly one category, so
    evaluation reports can aggregate failures by cause instead of by message
    text.
    """

    INVALID_TOOL_CALL = "invalid_tool_call"
    TOOL_ERROR = "tool_error"
    VERIFICATION_FAILED = "verification_failed"
    BUDGET_EXCEEDED = "budget_exceeded"
    NO_PROGRESS = "no_progress"
    MAX_STEPS = "max_steps"
    PLANNER_ERROR = "planner_error"


@dataclass(frozen=True)
class Budget:
    """Hard limits for a single run.

    ``max_cost_units`` is an abstract unit: each tool declares the cost of a
    call, which lets callers model token spend, API charges, or compute time
    in whatever unit they already track.
    """

    max_steps: int = 25
    max_cost_units: float = 100.0
    max_wall_time_s: float = 60.0

    def __post_init__(self) -> None:
        # NaN compares false against every limit and infinity never trips
        # one, so either value would silently disable a budget check in the
        # runtime loop instead of failing at construction time.
        # A fractional step limit (2.5) or a boolean cost (True == 1.0)
        # would pass the comparisons below while meaning something other
        # than what the caller wrote, and a string raised TypeError from
        # the comparison instead of a clear validation error.
        if isinstance(self.max_steps, bool) or not isinstance(self.max_steps, int) or self.max_steps <= 0:
            raise ValueError("max_steps must be a positive integer")
        for name, value in (
            ("max_cost_units", self.max_cost_units),
            ("max_wall_time_s", self.max_wall_time_s),
        ):
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value <= 0
            ):
                raise ValueError(f"{name} must be positive and finite")


@dataclass(frozen=True)
class Task:
    """A unit of work for the runtime.

    ``kind`` selects the reference planner/verifier behaviour for the
    built-in task families. Real deployments would put the user request in
    ``description`` and structured context in ``inputs``.
    """

    id: str
    kind: str
    description: str
    inputs: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Step:
    """One planned tool call.

    ``output_schema`` maps expected output keys to type names (``"number"``,
    ``"string"``, ``"boolean"``, ``"object"``, ``"array"``) and is checked by
    the schema verifier. ``is_final`` marks the step whose output is treated
    as the run's answer and checked by predicate verifiers.
    """

    id: str
    tool_name: str
    arguments: Mapping[str, Any] = field(default_factory=dict)
    description: str = ""
    output_schema: Mapping[str, str] = field(default_factory=dict)
    is_final: bool = False


@dataclass(frozen=True)
class Plan:
    steps: Sequence[Step]
    rationale: str = ""


@dataclass(frozen=True)
class ToolCall:
    step_id: str
    tool_name: str
    arguments: Mapping[str, Any]


@dataclass(frozen=True)
class ToolResult:
    step_id: str
    tool_name: str
    success: bool
    output: Mapping[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
    cost_units: float = 1.0


@dataclass(frozen=True)
class VerificationResult:
    passed: bool
    reason: str = ""
    category: Optional[FailureCategory] = None
    details: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def ok(cls, reason: str = "verified") -> "VerificationResult":
        return cls(passed=True, reason=reason)

    @classmethod
    def fail(
        cls,
        category: FailureCategory,
        reason: str,
        details: Optional[Mapping[str, Any]] = None,
    ) -> "VerificationResult":
        return cls(
            passed=False,
            reason=reason,
            category=category,
            details=dict(details or {}),
        )


@dataclass(frozen=True)
class FailureRecord:
    category: FailureCategory
    step_id: Optional[str]
    message: str
    attempt: int


@dataclass(frozen=True)
class TraceEvent:
    index: int
    kind: str
    attempt: int
    step_id: Optional[str]
    message: str
    data: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "kind": self.kind,
            "attempt": self.attempt,
            "step_id": self.step_id,
            "message": self.message,
            "data": dict(self.data),
        }


@dataclass
class RunResult:
    task_id: str
    success: bool
    output: Mapping[str, Any] = field(default_factory=dict)
    attempts: int = 0
    steps_executed: int = 0
    cost_units: float = 0.0
    wall_time_s: float = 0.0
    failures: list[FailureRecord] = field(default_factory=list)
    trace: list[TraceEvent] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "success": self.success,
            "output": dict(self.output),
            "attempts": self.attempts,
            "steps_executed": self.steps_executed,
            "cost_units": self.cost_units,
            "wall_time_s": round(self.wall_time_s, 6),
            "failures": [
                {
                    "category": f.category.value,
                    "step_id": f.step_id,
                    "message": f.message,
                    "attempt": f.attempt,
                }
                for f in self.failures
            ],
            "trace": [event.to_dict() for event in self.trace],
        }


@dataclass(frozen=True)
class Feedback:
    """What the planner is told after a failed attempt."""

    attempt: int
    category: FailureCategory
    step_id: Optional[str]
    message: str
    details: Mapping[str, Any] = field(default_factory=dict)


class Clock:
    """Monotonic clock wrapper so tests can substitute a fake."""

    def __init__(self) -> None:
        self._start = time.monotonic()

    def elapsed(self) -> float:
        return time.monotonic() - self._start
