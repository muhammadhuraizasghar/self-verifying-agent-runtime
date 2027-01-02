"""Tool registry and the built-in deterministic tools.

Tools are plain callables that take a dict of arguments and return a dict.
The registry validates that a tool exists and that required arguments are
present before dispatch, which is what turns malformed plans into
``invalid_tool_call`` failures instead of crashes.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional

from .types import ToolCall, ToolResult

ToolFn = Callable[[Mapping[str, Any]], Mapping[str, Any]]


@dataclass(frozen=True)
class Tool:
    name: str
    fn: ToolFn
    description: str = ""
    required_arguments: tuple[str, ...] = ()
    cost_units: float = 1.0

    def __post_init__(self) -> None:
        # A negative or non-finite cost would move the run's accumulated
        # cost backwards (or to NaN), so the cost budget in the runtime
        # loop could never trip no matter how many calls were made.
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("tool name must be a non-empty string")
        if (
            isinstance(self.cost_units, bool)
            or not isinstance(self.cost_units, (int, float))
            or not math.isfinite(self.cost_units)
            or self.cost_units < 0
        ):
            raise ValueError("cost_units must be non-negative and finite")
        if len(set(self.required_arguments)) != len(self.required_arguments):
            raise ValueError("required_arguments must not contain duplicates")


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"tool already registered: {tool.name}")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Optional[Tool]:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def call(self, call: ToolCall) -> ToolResult:
        tool = self._tools.get(call.tool_name)
        if tool is None:
            return ToolResult(
                step_id=call.step_id,
                tool_name=call.tool_name,
                success=False,
                error=f"unknown tool: {call.tool_name}",
                cost_units=0.0,
            )
        missing = [a for a in tool.required_arguments if a not in call.arguments]
        if missing:
            return ToolResult(
                step_id=call.step_id,
                tool_name=call.tool_name,
                success=False,
                error=f"missing required arguments: {', '.join(missing)}",
                cost_units=0.0,
            )
        try:
            output = tool.fn(call.arguments)
            if not isinstance(output, Mapping):
                # A tool returning a bare string/list broke the output
                # contract; dict(output) below raised outside this try
                # and crashed the run, losing the trace. Report it as
                # the tool error it is, at the declared cost.
                raise TypeError(
                    f"tool returned {type(output).__name__}, expected a mapping"
                )
            output = dict(output)
        except Exception as exc:  # tool errors are data, not crashes
            return ToolResult(
                step_id=call.step_id,
                tool_name=call.tool_name,
                success=False,
                error=f"{type(exc).__name__}: {exc}",
                cost_units=tool.cost_units,
            )
        return ToolResult(
            step_id=call.step_id,
            tool_name=call.tool_name,
            success=True,
            output=output,
            cost_units=tool.cost_units,
        )


# ---------------------------------------------------------------------------
# Built-in tools
# ---------------------------------------------------------------------------

def _finite_number(value: Any, name: str) -> float:
    """Coerce a tool argument to a finite float, rejecting booleans.

    ``float(True)`` is 1.0 and NaN/infinity pass straight through float(),
    so without this guard a malformed plan could produce a NaN result that
    still satisfies a "number" output schema.
    """
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a number, not a boolean")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite")
    return number


def _arithmetic(args: Mapping[str, Any]) -> Mapping[str, Any]:
    operation = args["operation"]
    left = _finite_number(args["left"], "left")
    right = _finite_number(args["right"], "right")
    if operation == "add":
        value = left + right
    elif operation == "subtract":
        value = left - right
    elif operation == "multiply":
        value = left * right
    elif operation == "divide":
        if right == 0:
            raise ZeroDivisionError("division by zero")
        value = left / right
    else:
        raise ValueError(f"unsupported operation: {operation}")
    if not math.isfinite(value):
        raise ValueError("arithmetic result is not finite")
    return {"value": round(value, 6)}


def _invoice_subtotal(args: Mapping[str, Any]) -> Mapping[str, Any]:
    items = args["items"]
    subtotal = 0.0
    for item in items:
        price = _finite_number(item["price"], "price")
        quantity = item["quantity"]
        # int(2.9) silently truncated a fractional quantity to 2, and a
        # negative quantity produced a negative subtotal; both are plan
        # errors, not invoice lines.
        if isinstance(quantity, bool) or int(quantity) != quantity or quantity < 0:
            raise ValueError("quantity must be a non-negative integer")
        subtotal += price * int(quantity)
    return {"subtotal": round(subtotal, 2), "item_count": len(items)}


def _aggregate_records(args: Mapping[str, Any]) -> Mapping[str, Any]:
    records = list(args["records"])
    field_name = args["field"]
    filter_field = args.get("filter_field")
    filter_value = args.get("filter_value")
    if filter_field is not None:
        records = [r for r in records if r.get(filter_field) == filter_value]
    values = [_finite_number(r[field_name], field_name) for r in records]
    total = round(sum(values), 6)
    count = len(values)
    mean = round(total / count, 6) if count else 0.0
    return {"total": total, "count": count, "mean": mean}


_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_ISO_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_SLASH_DATE_RE = re.compile(r"\d{2}/\d{2}/\d{4}")


def _extract_fields(args: Mapping[str, Any]) -> Mapping[str, Any]:
    """Extract an email address and a date from free text.

    ``mode="first_match"`` returns the first email-like and date-like strings
    in the text. ``mode="labelled"`` only accepts values that follow an
    explicit label (``Email:`` / ``Date:``), which is the correct behaviour
    for documents that quote other people's details before the real ones.
    """
    text = str(args["text"])
    mode = args.get("mode", "first_match")
    if mode not in ("first_match", "labelled"):
        # A misspelled mode ("labelld") silently fell through to
        # first-match extraction, returning exactly the quoted-contact
        # values labelled mode exists to avoid.
        raise ValueError(f"unsupported extract_fields mode: {mode!r}")
    if mode == "labelled":
        # Labels are matched case-insensitively, and the value must have the
        # shape of an email/date rather than "the next run of non-space
        # characters", which swallowed trailing punctuation such as the
        # comma in "Email: a@example.com, Date: ..." and the full stop
        # ending a sentence after the date.
        email_match = re.search(r"Email:\s*(" + _EMAIL_RE.pattern + r")", text, re.I)
        date_match = re.search(
            r"Date:\s*(" + _ISO_DATE_RE.pattern + r"|" + _SLASH_DATE_RE.pattern + r")",
            text,
            re.I,
        )
        email = email_match.group(1) if email_match else None
        date = date_match.group(1) if date_match else None
    else:
        email_match = _EMAIL_RE.search(text)
        # "First match" means first in the text, whichever date format it
        # uses; searching ISO dates globally first returned a later ISO
        # date ahead of an earlier slash date.
        date_candidates = [
            m for m in (_ISO_DATE_RE.search(text), _SLASH_DATE_RE.search(text)) if m
        ]
        date_match = min(date_candidates, key=lambda m: m.start(), default=None)
        email = email_match.group(0) if email_match else None
        date = date_match.group(0) if date_match else None
    return {"email": email, "date": date}


_KM_TO_MILES = 0.621371


def _convert_distance(args: Mapping[str, Any]) -> Mapping[str, Any]:
    value = _finite_number(args["value"], "value")
    factor = _finite_number(args.get("factor", _KM_TO_MILES), "factor")
    if factor <= 0:
        raise ValueError("conversion factor must be positive")
    return {"miles": round(value * factor, 6)}


def default_registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(
        Tool(
            name="arithmetic",
            fn=_arithmetic,
            description="Binary arithmetic: add, subtract, multiply, divide.",
            required_arguments=("operation", "left", "right"),
            cost_units=1.0,
        )
    )
    registry.register(
        Tool(
            name="invoice_subtotal",
            fn=_invoice_subtotal,
            description="Sum price * quantity over invoice line items.",
            required_arguments=("items",),
            cost_units=1.0,
        )
    )
    registry.register(
        Tool(
            name="aggregate_records",
            fn=_aggregate_records,
            description="Total, count, and mean of a numeric field, optionally filtered.",
            required_arguments=("records", "field"),
            cost_units=2.0,
        )
    )
    registry.register(
        Tool(
            name="extract_fields",
            fn=_extract_fields,
            description="Extract email and date fields from free text.",
            required_arguments=("text",),
            cost_units=1.0,
        )
    )
    registry.register(
        Tool(
            name="convert_distance",
            fn=_convert_distance,
            description="Convert kilometres to miles.",
            required_arguments=("value",),
            cost_units=1.0,
        )
    )
    return registry
