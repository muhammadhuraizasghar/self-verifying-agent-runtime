# self-verifying-agent-runtime

An agent runtime with a verifier step in the loop, budget-aware planning,
and measured task-success evaluation.

## Results at a glance

Measured on the bundled deterministic suite of 10 tasks
(`python -m self_verifying_agent_runtime eval`, re-run 2026-12-22):

| Configuration | Task success | Mean attempts | Mean steps | Mean cost units |
|---|---|---|---|---|
| Verifier off (baseline) | 5/10 (50%) | 1.00 | 1.30 | 1.50 |
| Verifier on | 10/10 (100%) | 1.50 | 2.20 | 2.50 |

Sample output (`python -m self_verifying_agent_runtime run`): the first plan
applies tax but skips the 15% discount, the predicate verifier rejects the
total, and the repaired plan passes — `success=True output={'value': 336.6}
attempts=2 steps=5 cost_units=5.0`. See [Evaluation](#evaluation) for how
success is judged and what the numbers do and do not claim, and
[CHANGELOG.md](CHANGELOG.md) for release history.

Most agent loops accept whatever the planner produces as long as the tool
calls succeed. That is how a skipped discount, an unfiltered aggregate, or
an approximate constant becomes a confident, wrong answer. This runtime
puts a verifier between execution and acceptance: every step is checked,
failures are classified into a fixed taxonomy, and the planner receives
structured feedback and repairs the plan — all inside explicit step, cost,
and wall-time budgets. A deterministic evaluation harness measures what the
verifier actually adds, with the verifier switched off as the baseline.

## Quickstart

Requires Python 3.11+. The core package has no runtime dependencies.

```bash
git clone <repository-url>
cd self-verifying-agent-runtime
pip install -e ".[dev]"

# Run the benchmark suite with the verifier off and on
python -m self_verifying_agent_runtime eval

# Run one task and print the execution trace
python -m self_verifying_agent_runtime run
python -m self_verifying_agent_runtime run --no-verifier   # accept the naive plan
python -m self_verifying_agent_runtime run --json          # full trace as JSON

# Tests
python -m pytest -q
```

Example trace (`run`): the first plan applies tax but skips the discount.
The predicate verifier recomputes the expected total from the task inputs,
rejects the answer, and the repaired plan produces the correct total.

```text
attempt 1 [total] verification_failed: final output 'value' does not match
    the value derived from the task inputs
attempt 1 [total] replan: repairing after verification_failed
attempt 2 [total] verification_passed: all verifiers passed
success=True output={'value': 336.6} attempts=2 steps=5 cost_units=5.0
```

## How it works

```text
            +------------------ feedback (category, reason, details)
            |                                                        |
            v                                                        |
  Task --> Planner --> Plan --> Executor --> Tool result --> Verifier
                              (tool registry)                  |
                                                    pass ------+--> accept
                                                    fail ------+--> replan
  Budget (steps / cost / wall time) is checked before every step.
  Every transition is recorded in a structured, JSON-serializable trace.
```

- **Planner** (`planner.py`) — a protocol with one method:
  `plan(task, feedback)`. `feedback` is `None` on the first attempt and
  describes the failure afterwards. The bundled `ReferencePlanner` is
  deterministic and rule-based so evaluation runs are reproducible; an
  LLM-backed planner implements the same protocol.
- **Executor** (`runtime.py`) — runs steps through the tool registry and
  resolves `{"$ref": "step_id.key"}` argument references from earlier step
  outputs, so plans can chain tool results.
- **Tools** (`tools.py`) — a registry that validates tool names and
  required arguments before dispatch, turning malformed plans into
  `invalid_tool_call` failures instead of crashes. Each tool declares a
  cost in abstract units.
- **Verifiers** (`verifier.py`) — composited checks that run after every
  step: output-schema checks, no-progress detection (a repaired plan that
  reproduces the identical final answer is stopped), and predicate checks
  that recompute the expected final result directly from the task inputs.
- **Budget** (`types.py`) — `max_steps`, `max_cost_units`, and
  `max_wall_time_s`, enforced before each step across all attempts.
- **Failure taxonomy** — every failure is classified as one of
  `invalid_tool_call`, `tool_error`, `verification_failed`,
  `budget_exceeded`, `no_progress`, `max_steps`, or `planner_error`, so
  reports aggregate by cause.

## Evaluation

The benchmark suite (`evaluation.py`) has 10 deterministic tasks in two
groups: 5 straightforward tasks where the reference planner's first plan is
already correct, and 5 fault-exercising tasks where its naive first plan
produces a plausible but wrong answer (skipped discount, unfiltered
records, a quoted email address instead of the labelled one, an approximate
conversion factor). Task success is judged by an independent checker
against expected values, not by the runtime's own success flag.

Measured results (`python -m self_verifying_agent_runtime eval`):

| Configuration | Task success | Mean attempts | Mean steps | Mean cost units |
|---|---|---|---|---|
| Verifier off (baseline) | 5/10 (50%) | 1.00 | 1.30 | 1.50 |
| Verifier on | 10/10 (100%) | 1.50 | 2.20 | 2.50 |

All 5 straightforward tasks pass in one attempt either way, so the verifier
adds no overhead when the first plan is correct. All 5 fault-exercising
tasks fail without the verifier and pass with it, each repaired in a second
attempt after a `verification_failed` result (5 recorded in total). The
cost of that recovery is visible in the table: mean steps rise from 1.30
to 2.20 and mean cost from 1.50 to 2.50 units. Verification is not free;
the harness exists so the trade-off is measured rather than assumed.

## Design decisions

- **Verification is independent of the plan.** Predicate verifiers derive
  the expected result from the task inputs, not from the planner's stated
  intent, so a plan that is internally consistent but wrong is still
  caught.
- **Failures are data.** Tool errors, invalid calls, and verification
  failures are recorded with a category and returned in the trace instead
  of raised as exceptions. The planner repairs from structured feedback,
  not from parsing error strings.
- **Budgets span attempts.** Steps and cost accumulate across repairs, so
  a planner cannot spend its way out of a failure loop; the no-progress
  check stops identical repeated answers even earlier.
- **Deterministic reference components.** The planner, tools, and benchmark
  contain no randomness or network calls, so the evaluation numbers above
  are exactly reproducible and regressions show up as diffs.
- **Standard library only.** The core has no runtime dependencies, which
  keeps the loop mechanics readable and the install trivial.

See [docs/design.md](docs/design.md) for loop semantics, the failure
taxonomy, the budget model, and extension points.

## Limitations

- The reference planner is rule-based and covers the built-in task
  families. It exists to make evaluation deterministic; it is not a
  substitute for an LLM planner, and the benchmark measures the
  verifier-and-repair loop, not planner quality.
- Predicate verifiers need an independent way to derive the expected
  result. For open-ended tasks that derivation may itself require a model
  or a human, which this version does not provide.
- Steps execute sequentially. There is no parallel step execution,
  streaming, or persistence of traces beyond the returned result object.
- Cost units are declared per tool, not measured from real token or API
  usage.

## Roadmap

- LLM-backed planner and verifier implementations behind the existing
  protocols, with the deterministic suite kept as a regression benchmark.
- Per-step verification policies (verify only final steps, sample
  intermediate steps) measured against the same harness.
- Trace export in OpenTelemetry format.
- Additional task families, including multi-tool data pipelines.

## Reading a failed run

When a run does not pass, start from the failure category in the trace rather than the final answer text:

- `tool_error` and `invalid_tool_call` point at the tool interface: check the arguments the planner produced against the tool's declared schema before changing the plan logic.
- `planner_error` means the planner raised, returned an empty plan, reused
  a step id, or returned a plan without exactly one final step in last
  position. All of these are rejected before any step executes: `$ref`
  chaining keys outputs by step id, and a plan with no final step would
  otherwise report success with an empty answer that no predicate ever
  checked.
- `verification_failed` means the executed plan produced a result the independent predicate rejected; inspect the expected-versus-actual detail in the trace, since the repair attempt is driven by that feedback. The same category is recorded, with the exception named in the message, when a verifier itself raises instead of returning a result, so a broken predicate shows up in the trace rather than crashing the run.
- `budget_exceeded`, `max_steps`, and `no_progress` mean the loop stopped itself: steps and cost accumulate across repairs, and identical repeated answers are cut off early, so raise the budget only if the trace shows the repairs were converging.

Because the reference components are deterministic, re-running the same task reproduces the same trace, which makes it possible to confirm a fix by diffing the failure category before and after the change.

`examples/failure_category_diagnosis.py` runs one scenario per category
(`planner_error`, `tool_error`, `budget_exceeded`) and prints the operator
action each category implies; the first failure record is the root cause,
later records are the repair loop reacting to it.

## License

PolyForm Noncommercial License 1.0.0 — see [LICENSE](LICENSE).

Free for local, personal, research, educational and other non-commercial use. Commercial use is not permitted without prior written permission from Muhammad Huraiz Asghar.
