# Design notes

This document describes the loop semantics, failure taxonomy, budget
model, and extension points of `self-verifying-agent-runtime`. It is the
reference for anyone implementing a real planner or verifier against the
protocols.

## Loop semantics

A run is a sequence of attempts. One attempt is:

1. Ask the planner for a plan. On the first attempt the planner receives
   `feedback=None`; on later attempts it receives a `Feedback` describing
   the failure that ended the previous attempt (category, step id, message,
   and verifier details such as expected vs. actual values).
2. Execute the plan's steps in order. Argument values of the form
   `{"$ref": "step_id.key"}` are resolved from earlier step outputs in the
   same attempt. Outputs do not carry across attempts; a repaired plan
   re-runs its setup steps.
3. After each step, run the verifier (when enabled). The first
   verification failure ends the attempt immediately — later steps in the
   plan are not executed, because they would build on a result already
   known to be wrong.
4. If every step passes, the run succeeds and the output of the step marked
   `is_final` is the run's answer.

The run stops without success when:

- the planner raises (`planner_error`),
- a budget limit is reached before a step (`max_steps` or
  `budget_exceeded`),
- a repaired plan reproduces the identical final answer (`no_progress`),
- a tool fails and verification is disabled (`invalid_tool_call` or
  `tool_error`; with verification enabled these are fed back for repair
  like any other failure).

Every transition — plan created, tool result, verification passed/failed,
replan, budget exceeded, run finished — is appended to the trace as a
structured event. `RunResult.to_dict()` serializes the full result,
including the trace, to JSON-compatible data.

## Failure taxonomy

| Category | Meaning | Typical repair |
|---|---|---|
| `invalid_tool_call` | Unknown tool, missing required argument, or unresolvable `$ref`. The call never dispatched and costs nothing. | Fix the tool name or arguments. |
| `tool_error` | The tool ran and raised (for example, division by zero). | Change inputs or choose a different tool. |
| `verification_failed` | The tool succeeded but the result failed a schema or predicate check. | Change the plan: add the skipped step, filter the data, use the exact constant. |
| `budget_exceeded` | Cost or wall-time budget reached. | Shorten the plan or raise the budget deliberately. |
| `no_progress` | A final step repeated an identical call with an identical result. | The planner is stuck; stop instead of retrying. |
| `max_steps` | Step budget reached across attempts. | Shorten the plan or raise the budget deliberately. |
| `planner_error` | The planner raised instead of returning a plan. | Fix the planner; not repairable inside the loop. |

The distinction between `invalid_tool_call` and `tool_error` is cost and
blame: an invalid call is the planner's mistake and is free to retry,
while a tool error consumed real work. The distinction between
`tool_error` and `verification_failed` is the core of the design: a tool
can succeed and still produce the wrong answer, and only the verifier
catches that.

## Budget model

`Budget` has three independent limits, all checked before each step and
accumulated across attempts:

- `max_steps` — total tool calls executed in the run.
- `max_cost_units` — sum of the declared cost of each dispatched call.
  Cost is abstract on purpose: a deployment can price a call in tokens,
  dollars, or seconds by declaring tool costs accordingly. Invalid calls
  cost zero because they never dispatch.
- `max_wall_time_s` — monotonic elapsed time for the whole run.

Accumulating across attempts is the important property. If each attempt
got a fresh budget, a planner could retry indefinitely; with a shared
budget, repair is allowed but bounded, and the evaluation harness can
report exactly what recovery cost.

## Verifiers

Verifiers implement one method:

```python
def verify(task, step, call, result, history) -> VerificationResult
```

`history` contains every `(ToolCall, ToolResult)` pair from earlier
attempts and earlier steps of the current attempt, which is what makes
loop detection possible. The bundled verifiers:

- `SchemaVerifier` — the result succeeded and its output has the keys and
  types declared in `Step.output_schema`. Also classifies failed results
  into `invalid_tool_call` vs. `tool_error`.
- `NoProgressVerifier` — a final step whose call and result are identical
  to an earlier one fails as `no_progress`. Non-final steps are exempt: a
  repaired plan legitimately re-runs setup steps, and flagging those would
  block exactly the repairs the loop exists to make. (This exemption was
  added after the first evaluation run showed repaired invoice plans being
  stopped for recomputing the subtotal.)
- `PredicateVerifier` — on the final step, recomputes the expected answer
  from the task inputs and compares. This is the verifier that catches
  plausible-but-wrong answers.

`CompositeVerifier` runs verifiers in order and returns the first failure,
so cheap structural checks run before task-level predicates.

## Extension points

**LLM planner.** Implement `Planner.plan(task, feedback)`. The feedback
object is designed to be rendered into a prompt: category, failing step,
reason, and expected-vs-actual details. The runtime does not care how the
plan was produced, only that steps name registered tools.

**Model-based verifier.** Implement `Verifier.verify(...)` with a model
judging the step result against the task. Compose it after the schema and
no-progress checks so deterministic failures are caught without a model
call. Note the trade-off: a model verifier's own errors become part of the
system, which is why the evaluation harness judges task success with an
independent checker rather than trusting the runtime's success flag.

**Real tools.** Register `Tool` objects with required arguments and a cost.
Tools receive resolved arguments (no `$ref` values) and return a mapping.
Raising an exception is safe: it becomes a `tool_error` result.

**New task families.** Add a planner branch, a predicate-verifier branch,
and benchmark tasks with independently computed expected values. Keep the
benchmark deterministic; a flaky benchmark cannot detect regressions.

## Evaluation methodology

The suite deliberately separates straightforward tasks (first plan already
correct) from fault-exercising tasks (naive first plan wrong). Reporting
only the aggregate success rate would hide two things the split makes
visible: whether the verifier adds overhead when nothing is wrong (it does
not — straightforward tasks pass in one attempt either way), and what
recovery costs when something is wrong (extra attempts, steps, and cost
units, reported as means).

The reference planner's naivety is a feature of the benchmark, not a claim
about real planners. What is being measured is the loop: given a planner
that sometimes produces plausible wrong answers, does verification plus
repair convert those failures into successes, and at what cost? Any future
planner — rule-based or LLM-backed — can be dropped into the same harness
and compared on the same terms.
