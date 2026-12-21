"""Planner protocol and the deterministic reference planner.

A planner turns a task into a plan, and — when the previous attempt failed
verification — receives structured feedback and produces a repaired plan.
An LLM-backed planner would implement the same protocol; the reference
planner here is rule-based so that evaluation runs are deterministic and
reproducible.

The reference planner is intentionally simple. Its first attempt at each
task family uses the naive strategy a quick implementation would choose
(for example, aggregating records before filtering out invalid ones). The
point of the benchmark is to measure what the verifier-and-repair loop adds
on top of such a planner, not to claim the planner itself is good.
"""

from __future__ import annotations

from typing import Optional, Protocol, runtime_checkable

from .types import Feedback, Plan, Step, Task


@runtime_checkable
class Planner(Protocol):
    def plan(self, task: Task, feedback: Optional[Feedback]) -> Plan:
        """Return a plan for ``task``.

        ``feedback`` is ``None`` on the first attempt and describes the
        failure of the previous attempt otherwise.
        """
        ...


def _ref(step_id: str, key: str) -> dict[str, str]:
    return {"$ref": f"{step_id}.{key}"}


class ReferencePlanner:
    """Deterministic planner for the built-in task families."""

    def plan(self, task: Task, feedback: Optional[Feedback]) -> Plan:
        repair = feedback is not None
        handler = {
            "invoice_total": self._invoice_total,
            "record_summary": self._record_summary,
            "field_extraction": self._field_extraction,
            "distance_conversion": self._distance_conversion,
            "arithmetic": self._arithmetic,
        }.get(task.kind)
        if handler is None:
            raise ValueError(f"unsupported task kind: {task.kind}")
        return handler(task, repair)

    def _invoice_total(self, task: Task, repair: bool) -> Plan:
        inputs = task.inputs
        steps = [
            Step(
                id="subtotal",
                tool_name="invoice_subtotal",
                arguments={"items": inputs["items"]},
                description="Compute the invoice subtotal.",
                output_schema={"subtotal": "number"},
            )
        ]
        if repair:
            steps.append(
                Step(
                    id="discounted",
                    tool_name="arithmetic",
                    arguments={
                        "operation": "multiply",
                        "left": _ref("subtotal", "subtotal"),
                        "right": round(1.0 - float(inputs["discount_rate"]), 6),
                    },
                    description="Apply the discount to the subtotal.",
                    output_schema={"value": "number"},
                )
            )
            base = _ref("discounted", "value")
            rationale = "Repaired plan: discount applied before tax."
        else:
            # Naive first attempt: tax applied to the gross subtotal and the
            # discount step omitted entirely.
            base = _ref("subtotal", "subtotal")
            rationale = "Initial plan: tax applied to the subtotal."
        steps.append(
            Step(
                id="total",
                tool_name="arithmetic",
                arguments={
                    "operation": "multiply",
                    "left": base,
                    "right": round(1.0 + float(inputs["tax_rate"]), 6),
                },
                description="Apply tax to produce the invoice total.",
                output_schema={"value": "number"},
                is_final=True,
            )
        )
        return Plan(steps=tuple(steps), rationale=rationale)

    def _record_summary(self, task: Task, repair: bool) -> Plan:
        inputs = task.inputs
        arguments: dict[str, object] = {
            "records": inputs["records"],
            "field": inputs["field"],
        }
        if repair:
            arguments["filter_field"] = inputs["filter_field"]
            arguments["filter_value"] = inputs["filter_value"]
            rationale = "Repaired plan: aggregate only the matching records."
        else:
            rationale = "Initial plan: aggregate all records."
        return Plan(
            steps=(
                Step(
                    id="summary",
                    tool_name="aggregate_records",
                    arguments=arguments,
                    description="Aggregate the numeric field over the records.",
                    output_schema={"total": "number", "count": "number"},
                    is_final=True,
                ),
            ),
            rationale=rationale,
        )

    def _field_extraction(self, task: Task, repair: bool) -> Plan:
        mode = "labelled" if repair else "first_match"
        rationale = (
            "Repaired plan: extract only labelled fields."
            if repair
            else "Initial plan: extract the first matching fields."
        )
        return Plan(
            steps=(
                Step(
                    id="extract",
                    tool_name="extract_fields",
                    arguments={"text": task.inputs["text"], "mode": mode},
                    description="Extract the email address and date.",
                    output_schema={"email": "string", "date": "string"},
                    is_final=True,
                ),
            ),
            rationale=rationale,
        )

    def _distance_conversion(self, task: Task, repair: bool) -> Plan:
        arguments: dict[str, object] = {"value": task.inputs["kilometres"]}
        if not repair:
            # Naive first attempt: a rounded conversion factor remembered
            # from memory instead of the exact constant.
            arguments["factor"] = 0.62
            rationale = "Initial plan: convert with an approximate factor."
        else:
            rationale = "Repaired plan: convert with the exact factor."
        return Plan(
            steps=(
                Step(
                    id="convert",
                    tool_name="convert_distance",
                    arguments=arguments,
                    description="Convert kilometres to miles.",
                    output_schema={"miles": "number"},
                    is_final=True,
                ),
            ),
            rationale=rationale,
        )

    def _arithmetic(self, task: Task, repair: bool) -> Plan:
        inputs = task.inputs
        return Plan(
            steps=(
                Step(
                    id="compute",
                    tool_name="arithmetic",
                    arguments={
                        "operation": inputs["operation"],
                        "left": inputs["left"],
                        "right": inputs["right"],
                    },
                    description="Compute the requested arithmetic operation.",
                    output_schema={"value": "number"},
                    is_final=True,
                ),
            ),
            rationale="Direct computation.",
        )
