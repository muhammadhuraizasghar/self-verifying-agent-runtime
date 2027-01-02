import math

from self_verifying_agent_runtime.types import (
    FailureCategory,
    Step,
    Task,
    ToolCall,
    ToolResult,
)
from self_verifying_agent_runtime.verifier import (
    NoProgressVerifier,
    PredicateVerifier,
    SchemaVerifier,
)

TASK = Task(id="t", kind="arithmetic", description="add", inputs={})


def _call(args=None):
    return ToolCall(step_id="s", tool_name="arithmetic", arguments=args or {})


def test_schema_verifier_accepts_declared_shape():
    step = Step(id="s", tool_name="arithmetic", output_schema={"value": "number"})
    result = ToolResult(step_id="s", tool_name="arithmetic", success=True,
                        output={"value": 3.0})
    assert SchemaVerifier().verify(TASK, step, _call(), result, []).passed


def test_schema_verifier_rejects_missing_key():
    step = Step(id="s", tool_name="arithmetic", output_schema={"value": "number"})
    result = ToolResult(step_id="s", tool_name="arithmetic", success=True, output={})
    outcome = SchemaVerifier().verify(TASK, step, _call(), result, [])
    assert not outcome.passed
    assert outcome.category is FailureCategory.VERIFICATION_FAILED


def test_schema_verifier_rejects_wrong_type():
    step = Step(id="s", tool_name="arithmetic", output_schema={"value": "number"})
    result = ToolResult(step_id="s", tool_name="arithmetic", success=True,
                        output={"value": "three"})
    assert not SchemaVerifier().verify(TASK, step, _call(), result, []).passed


def test_schema_verifier_classifies_invalid_call_vs_tool_error():
    step = Step(id="s", tool_name="arithmetic")
    invalid = ToolResult(step_id="s", tool_name="arithmetic", success=False,
                         error="unknown tool", cost_units=0.0)
    tool_error = ToolResult(step_id="s", tool_name="arithmetic", success=False,
                            error="division by zero", cost_units=1.0)
    verifier = SchemaVerifier()
    assert verifier.verify(TASK, step, _call(), invalid, []).category is (
        FailureCategory.INVALID_TOOL_CALL
    )
    assert verifier.verify(TASK, step, _call(), tool_error, []).category is (
        FailureCategory.TOOL_ERROR
    )


def test_no_progress_flags_repeated_final_answer():
    step = Step(id="s", tool_name="arithmetic", is_final=True)
    call = _call({"operation": "add", "left": 1, "right": 2})
    result = ToolResult(step_id="s", tool_name="arithmetic", success=True,
                        output={"value": 3.0})
    outcome = NoProgressVerifier().verify(
        TASK, step, call, result, [(call, result)]
    )
    assert not outcome.passed
    assert outcome.category is FailureCategory.NO_PROGRESS


def test_no_progress_allows_repeated_setup_step():
    step = Step(id="s", tool_name="invoice_subtotal", is_final=False)
    call = ToolCall(step_id="s", tool_name="invoice_subtotal", arguments={})
    result = ToolResult(step_id="s", tool_name="invoice_subtotal", success=True,
                        output={"subtotal": 360.0})
    outcome = NoProgressVerifier().verify(
        TASK, step, call, result, [(call, result)]
    )
    assert outcome.passed


def test_predicate_verifier_catches_skipped_discount():
    task = Task(
        id="inv",
        kind="invoice_total",
        description="invoice",
        inputs={
            "items": [{"price": 100.0, "quantity": 1}],
            "discount_rate": 0.2,
            "tax_rate": 0.1,
        },
    )
    step = Step(id="total", tool_name="arithmetic", is_final=True)
    wrong = ToolResult(step_id="total", tool_name="arithmetic", success=True,
                       output={"value": 110.0})  # tax only, discount skipped
    outcome = PredicateVerifier().verify(task, step, _call(), wrong, [])
    assert not outcome.passed
    assert outcome.details["expected"] == 88.0
    assert outcome.details["actual"] == 110.0


def test_predicate_verifier_passes_correct_total():
    task = Task(
        id="inv",
        kind="invoice_total",
        description="invoice",
        inputs={
            "items": [{"price": 100.0, "quantity": 1}],
            "discount_rate": 0.2,
            "tax_rate": 0.1,
        },
    )
    step = Step(id="total", tool_name="arithmetic", is_final=True)
    correct = ToolResult(step_id="total", tool_name="arithmetic", success=True,
                         output={"value": 88.0})
    assert PredicateVerifier().verify(task, step, _call(), correct, []).passed


def test_schema_verifier_rejects_unknown_type_name():
    # A typo such as "numbre" used to skip the type check entirely, so any
    # value passed. Unknown declared types now fail verification.
    step = Step(id="s", tool_name="arithmetic", output_schema={"value": "numbre"})
    result = ToolResult(step_id="s", tool_name="arithmetic", success=True,
                        output={"value": "not a number"})
    outcome = SchemaVerifier().verify(TASK, step, _call(), result, [])
    assert not outcome.passed
    assert outcome.category is FailureCategory.VERIFICATION_FAILED
    assert outcome.details["declared_type"] == "numbre"



def test_predicate_matching_rejects_booleans_and_numeric_strings():
    matches = PredicateVerifier._matches
    assert matches(1.0, 1.0)
    assert matches(1, 1.0)
    assert not matches(True, 1.0)
    assert not matches(1.0, True)
    assert not matches("1.0", 1.0)
    assert matches(True, True)


def test_schema_verifier_rejects_non_finite_numbers():
    # NaN/inf are floats, so an isinstance-only "number" check verified
    # them; a NaN final answer must fail verification, not pass it.
    step = Step(id="s", tool_name="arithmetic", output_schema={"value": "number"})
    for bad in (math.nan, math.inf, -math.inf):
        result = ToolResult(step_id="s", tool_name="arithmetic", success=True,
                            output={"value": bad})
        outcome = SchemaVerifier().verify(TASK, step, _call(), result, [])
        assert not outcome.passed
        assert outcome.category is FailureCategory.VERIFICATION_FAILED
