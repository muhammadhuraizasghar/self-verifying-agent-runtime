import math

import pytest

from self_verifying_agent_runtime.tools import Tool, ToolRegistry, default_registry
from self_verifying_agent_runtime.types import ToolCall


def _call(name, args):
    return default_registry().call(
        ToolCall(step_id="s", tool_name=name, arguments=args)
    )


def test_arithmetic_division_by_zero_is_a_tool_error_not_a_crash():
    result = _call("arithmetic", {"operation": "divide", "left": 1, "right": 0})
    assert not result.success
    assert "ZeroDivisionError" in (result.error or "")


def test_missing_argument_is_rejected_before_dispatch():
    result = _call("arithmetic", {"operation": "add", "left": 1})
    assert not result.success
    assert result.cost_units == 0.0
    assert "right" in (result.error or "")


def test_aggregate_records_with_filter():
    result = _call(
        "aggregate_records",
        {
            "records": [
                {"amount": 10.0, "status": "valid"},
                {"amount": 99.0, "status": "invalid"},
            ],
            "field": "amount",
            "filter_field": "status",
            "filter_value": "valid",
        },
    )
    assert result.success
    assert result.output == {"total": 10.0, "count": 1, "mean": 10.0}



def test_extract_fields_labelled_ignores_trailing_punctuation():
    result = _call(
        "extract_fields",
        {
            "text": "Reach me. Email: a@example.com, Date: 2026-12-31.",
            "mode": "labelled",
        },
    )
    assert result.output == {"email": "a@example.com", "date": "2026-12-31"}


def test_extract_fields_labelled_labels_are_case_insensitive():
    result = _call(
        "extract_fields",
        {"text": "email: a@example.com date: 31/12/2026", "mode": "labelled"},
    )
    assert result.output == {"email": "a@example.com", "date": "31/12/2026"}


def test_extract_fields_first_match_returns_earliest_date_in_text():
    result = _call(
        "extract_fields", {"text": "met 01/02/2026, reviewed 2026-12-31"}
    )
    assert result.output["date"] == "01/02/2026"


def test_arithmetic_rejects_boolean_and_non_finite_operands():
    for args in (
        {"operation": "add", "left": True, "right": 1},
        {"operation": "add", "left": math.nan, "right": 1},
        {"operation": "add", "left": 1, "right": math.inf},
        {"operation": "multiply", "left": 1e308, "right": 10},
    ):
        result = _call("arithmetic", args)
        assert not result.success, args


def test_invoice_subtotal_rejects_fractional_or_negative_quantity():
    for quantity in (2.9, -3, True):
        result = _call(
            "invoice_subtotal",
            {"items": [{"price": 10, "quantity": quantity}]},
        )
        assert not result.success, quantity


def test_convert_distance_rejects_non_positive_factor():
    result = _call("convert_distance", {"value": 10, "factor": -1})
    assert not result.success
    assert "positive" in (result.error or "")


def test_tool_rejects_negative_or_nonfinite_cost():
    # A negative cost would refund budget on every call.
    for bad_cost in (-1.0, math.inf, math.nan, True):
        with pytest.raises(ValueError):
            Tool(name="x", fn=lambda args: {}, cost_units=bad_cost)


def test_tool_rejects_empty_name_and_duplicate_required_arguments():
    with pytest.raises(ValueError):
        Tool(name="  ", fn=lambda args: {})
    with pytest.raises(ValueError):
        Tool(name="x", fn=lambda args: {}, required_arguments=("a", "a"))
    registry = ToolRegistry()
    registry.register(Tool(name="free", fn=lambda args: {"ok": True}, cost_units=0.0))
    assert registry.names() == ["free"]


def test_extract_fields_rejects_unknown_mode():
    result = _call(
        "extract_fields",
        {"text": "Email: a@example.com Date: 2026-01-01", "mode": "labelld"},
    )
    assert not result.success
    assert "unsupported extract_fields mode" in (result.error or "")


def test_tool_returning_non_mapping_is_a_tool_error_not_a_crash():
    # dict("oops") raised outside the registry's try block, crashing
    # the whole run; a contract-breaking tool is a tool_error result.
    registry = ToolRegistry()
    registry.register(Tool(name="bad", fn=lambda args: "oops", cost_units=2.0))
    registry.register(Tool(name="bad_list", fn=lambda args: [("value", 1)]))
    for name in ("bad", "bad_list"):
        result = registry.call(ToolCall(step_id="s", tool_name=name, arguments={}))
        assert not result.success
        assert "expected a mapping" in (result.error or "")
    assert registry.call(
        ToolCall(step_id="s", tool_name="bad", arguments={})
    ).cost_units == 2.0
