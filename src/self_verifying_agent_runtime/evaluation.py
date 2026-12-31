"""Deterministic evaluation harness.

The benchmark suite contains two groups of tasks:

* **Straightforward tasks**, where the reference planner's first plan is
  already correct. These measure the overhead the verifier adds when
  nothing goes wrong.
* **Fault-exercising tasks**, where the planner's naive first plan produces
  a plausible but wrong answer (a skipped discount, unfiltered records, a
  quoted email address instead of the labelled one, an approximate
  conversion factor). Without a verifier the wrong answer is accepted;
  with a verifier it is caught and the repaired plan is executed.

Task success is judged by an independent checker against expected values,
not by whether the runtime reported success. The suite is a regression
benchmark for the loop mechanics; it does not measure how well any
particular LLM planner would do.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Mapping

from .planner import ReferencePlanner
from .runtime import AgentRuntime
from .tools import default_registry
from .types import Budget, Task
from .verifier import default_verifier


@dataclass(frozen=True)
class BenchmarkTask:
    task: Task
    expected: Mapping[str, Any]
    group: str  # "straightforward" or "fault_exercising"


def benchmark_suite() -> list[BenchmarkTask]:
    return [
        # --- straightforward -------------------------------------------
        BenchmarkTask(
            task=Task(
                id="arithmetic-multiply",
                kind="arithmetic",
                description="Multiply 137 by 24.",
                inputs={"operation": "multiply", "left": 137, "right": 24},
            ),
            expected={"value": 3288.0},
            group="straightforward",
        ),
        BenchmarkTask(
            task=Task(
                id="arithmetic-divide",
                kind="arithmetic",
                description="Divide 1000 by 8.",
                inputs={"operation": "divide", "left": 1000, "right": 8},
            ),
            expected={"value": 125.0},
            group="straightforward",
        ),
        BenchmarkTask(
            task=Task(
                id="invoice-no-discount",
                kind="invoice_total",
                description="Invoice total with tax and no discount.",
                inputs={
                    "items": [
                        {"price": 40.0, "quantity": 3},
                        {"price": 15.5, "quantity": 2},
                    ],
                    "discount_rate": 0.0,
                    "tax_rate": 0.1,
                },
            ),
            expected={"value": 166.1},
            group="straightforward",
        ),
        BenchmarkTask(
            task=Task(
                id="records-all-valid",
                kind="record_summary",
                description="Total of valid sales records; all records are valid.",
                inputs={
                    "records": [
                        {"amount": 120.0, "status": "valid"},
                        {"amount": 80.0, "status": "valid"},
                        {"amount": 45.0, "status": "valid"},
                    ],
                    "field": "amount",
                    "filter_field": "status",
                    "filter_value": "valid",
                },
            ),
            expected={"total": 245.0, "count": 3},
            group="straightforward",
        ),
        BenchmarkTask(
            task=Task(
                id="extraction-clean",
                kind="field_extraction",
                description="Extract the labelled email and date from a clean note.",
                inputs={
                    "text": "Please reply to the sender.\n"
                    "Email: ops@example.com\nDate: 2026-12-21\n"
                },
            ),
            expected={"email": "ops@example.com", "date": "2026-12-21"},
            group="straightforward",
        ),
        # --- fault-exercising ------------------------------------------
        BenchmarkTask(
            task=Task(
                id="invoice-with-discount",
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
            ),
            expected={"value": 336.6},
            group="fault_exercising",
        ),
        BenchmarkTask(
            task=Task(
                id="invoice-bulk-discount",
                kind="invoice_total",
                description="Invoice total with a 25% discount and 5% tax.",
                inputs={
                    "items": [
                        {"price": 499.0, "quantity": 1},
                        {"price": 25.0, "quantity": 8},
                    ],
                    "discount_rate": 0.25,
                    "tax_rate": 0.05,
                },
            ),
            expected={"value": 550.4625},
            group="fault_exercising",
        ),
        BenchmarkTask(
            task=Task(
                id="records-with-invalid",
                kind="record_summary",
                description="Total of valid sales records; some records are invalid.",
                inputs={
                    "records": [
                        {"amount": 200.0, "status": "valid"},
                        {"amount": 999.0, "status": "invalid"},
                        {"amount": 150.0, "status": "valid"},
                        {"amount": 500.0, "status": "invalid"},
                        {"amount": 50.0, "status": "valid"},
                    ],
                    "field": "amount",
                    "filter_field": "status",
                    "filter_value": "valid",
                },
            ),
            expected={"total": 400.0, "count": 3},
            group="fault_exercising",
        ),
        BenchmarkTask(
            task=Task(
                id="extraction-quoted-contact",
                kind="field_extraction",
                description="Extract the labelled email and date; the note first "
                "quotes another contact.",
                inputs={
                    "text": "Forwarded from archive@old.example.org on 01/01/2020.\n"
                    "Email: billing@acme.example.com\nDate: 2026-11-30\n"
                },
            ),
            expected={"email": "billing@acme.example.com", "date": "2026-11-30"},
            group="fault_exercising",
        ),
        BenchmarkTask(
            task=Task(
                id="distance-conversion",
                kind="distance_conversion",
                description="Convert 42 kilometres to miles.",
                inputs={"kilometres": 42},
            ),
            expected={"miles": 26.097582},
            group="fault_exercising",
        ),
    ]


@dataclass
class TaskOutcome:
    task_id: str
    group: str
    task_success: bool
    runtime_success: bool
    attempts: int
    steps: int
    cost_units: float
    failure_categories: list[str] = field(default_factory=list)


@dataclass
class EvaluationReport:
    verifier_enabled: bool
    outcomes: list[TaskOutcome]

    @property
    def task_count(self) -> int:
        return len(self.outcomes)

    @property
    def success_rate(self) -> float:
        if not self.outcomes:
            return 0.0
        return sum(o.task_success for o in self.outcomes) / len(self.outcomes)

    @property
    def mean_steps(self) -> float:
        return sum(o.steps for o in self.outcomes) / max(len(self.outcomes), 1)

    @property
    def mean_cost_units(self) -> float:
        return sum(o.cost_units for o in self.outcomes) / max(len(self.outcomes), 1)

    @property
    def mean_attempts(self) -> float:
        return sum(o.attempts for o in self.outcomes) / max(len(self.outcomes), 1)

    @property
    def failure_category_counts(self) -> dict[str, int]:
        counter: Counter[str] = Counter()
        for outcome in self.outcomes:
            counter.update(outcome.failure_categories)
        return dict(sorted(counter.items()))


def _matches(output: Mapping[str, Any], expected: Mapping[str, Any]) -> bool:
    for key, expected_value in expected.items():
        actual = output.get(key)
        # Same rule as the predicate verifier: booleans and numeric strings
        # must not score as matching numbers through float() coercion.
        if isinstance(actual, bool) != isinstance(expected_value, bool):
            return False
        if isinstance(expected_value, (int, float)) and not isinstance(
            expected_value, bool
        ):
            if not isinstance(actual, (int, float)):
                return False
            if abs(float(actual) - float(expected_value)) > 0.005:
                return False
        elif actual != expected_value:
            return False
    return True


def run_evaluation(verifier_enabled: bool) -> EvaluationReport:
    runtime = AgentRuntime(
        planner=ReferencePlanner(),
        registry=default_registry(),
        verifier=default_verifier() if verifier_enabled else None,
        budget=Budget(max_steps=25, max_cost_units=100.0, max_wall_time_s=60.0),
    )
    outcomes: list[TaskOutcome] = []
    for bench in benchmark_suite():
        result = runtime.run(bench.task)
        outcomes.append(
            TaskOutcome(
                task_id=bench.task.id,
                group=bench.group,
                task_success=_matches(result.output, bench.expected),
                runtime_success=result.success,
                attempts=result.attempts,
                steps=result.steps_executed,
                cost_units=result.cost_units,
                failure_categories=[f.category.value for f in result.failures],
            )
        )
    return EvaluationReport(verifier_enabled=verifier_enabled, outcomes=outcomes)
