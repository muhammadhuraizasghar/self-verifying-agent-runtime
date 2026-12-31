"""Argument-chaining tests for the executor's $ref resolution.

Plans chain tool results with ``{"$ref": "step_id.key"}`` placeholders.
These tests pin down where placeholders are resolved (nested mappings and
lists), what is not a placeholder (a mapping with extra keys), and how an
unresolvable reference is reported (a zero-cost failure, so the runtime
classifies it as an invalid tool call rather than a tool error).
"""

from self_verifying_agent_runtime.runtime import Executor
from self_verifying_agent_runtime.tools import default_registry
from self_verifying_agent_runtime.types import Step


def _executor():
    return Executor(default_registry())


def test_ref_resolves_inside_nested_mapping_and_list():
    step = Step(
        id="total",
        tool_name="invoice_subtotal",
        arguments={
            "items": [
                {"price": {"$ref": "price.value"}, "quantity": 2},
                {"price": 10.0, "quantity": 1},
            ]
        },
    )
    call, result = _executor().execute(step, {"price": {"value": 25.0}})
    assert call.arguments["items"][0]["price"] == 25.0
    assert result.success
    assert result.output == {"subtotal": 60.0, "item_count": 2}


def test_mapping_with_extra_keys_is_not_a_reference():
    step = Step(
        id="calc",
        tool_name="arithmetic",
        arguments={
            "operation": "add",
            "left": {"$ref": "earlier.value", "note": "literal mapping"},
            "right": 1,
        },
    )
    call, result = _executor().execute(step, {"earlier": {"value": 41.0}})
    # The mapping is passed through untouched, so arithmetic rejects it as
    # a non-numeric operand instead of silently using the referenced value.
    assert call.arguments["left"] == {
        "$ref": "earlier.value",
        "note": "literal mapping",
    }
    assert not result.success


def test_unresolvable_ref_fails_without_dispatch_or_cost():
    step = Step(
        id="calc",
        tool_name="arithmetic",
        arguments={
            "operation": "add",
            "left": {"$ref": "missing.value"},
            "right": 1,
        },
    )
    _call, result = _executor().execute(step, {})
    assert not result.success
    assert result.cost_units == 0.0
    assert "unresolvable reference: missing.value" in result.error


def test_ref_to_missing_key_of_known_step_fails():
    step = Step(
        id="calc",
        tool_name="arithmetic",
        arguments={
            "operation": "add",
            "left": {"$ref": "earlier.other"},
            "right": 1,
        },
    )
    _call, result = _executor().execute(step, {"earlier": {"value": 1.0}})
    assert not result.success
    assert result.cost_units == 0.0
