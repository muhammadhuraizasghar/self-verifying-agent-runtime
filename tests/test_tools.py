from self_verifying_agent_runtime.tools import default_registry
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
