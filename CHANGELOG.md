# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Security policy covering supported versions, private reporting, and the
  trust boundaries around registered tools, planners, budgets, and traces.
- Runnable example of a custom tool and verifier with a repair attempt
  (`examples/custom_tool_and_verifier.py`).
- Runnable example of cost-budget exhaustion and trace inspection
  (`examples/budget_exhaustion_trace.py`).
- Executor tests for `$ref` argument chaining in nested mappings and
  lists, literal mappings that are not references, and unresolvable
  references failing without dispatch or cost.
- Results-at-a-glance benchmark summary near the top of the README, with the
  full evaluation table and interpretation kept in the Evaluation section.
- "Reading a failed run" guidance in the README, covering each failure
  category and how to confirm a fix by diffing traces.
- Release notes draft for v0.1.0 under `docs/releases/v0.1.0.md`.
- This changelog.
- Failure-category diagnosis example
  (`examples/failure_category_diagnosis.py`) covering `planner_error`,
  `tool_error`, and `budget_exceeded` runs.

### Fixed

- Plans without exactly one final step in last position are now rejected as
  `planner_error` before execution, instead of reporting success with an
  empty, unverified output.
- Labelled field extraction no longer absorbs trailing punctuation into the
  email or date, labels are case-insensitive, and first-match mode returns
  the earliest date in the text across both supported formats.
- Built-in tools reject boolean, NaN, and infinite numeric arguments,
  fractional or negative invoice quantities, and non-positive distance
  conversion factors.
- Predicate verification and benchmark scoring no longer treat booleans or
  numeric strings as matching numbers through float coercion.
- `Budget` now rejects NaN and infinite cost or wall-time limits, which
  previously passed validation and would never trip a budget check.
- `SchemaVerifier` now fails verification when a step declares an unknown
  output-schema type name, instead of silently skipping the type check.
- The runtime now rejects empty plans and plans with duplicate step ids as
  `planner_error` before executing any step, instead of reporting an empty
  plan as success or letting duplicate ids overwrite `$ref` outputs.
- README failure guidance named a non-existent `budget_exhausted` category;
  it now uses the real `budget_exceeded` and `max_steps` categories.
- `Budget` now rejects fractional or non-integer step limits and boolean
  cost or wall-time limits, which previously passed validation while
  meaning something other than what the caller wrote.
- Tool registration now rejects empty names, duplicate required arguments,
  and negative or non-finite costs; a negative cost would have refunded
  budget on every call so the cost limit could never trip.
- `extract_fields` now rejects an unknown mode instead of silently falling
  back to first-match extraction, which returned the quoted-contact values
  labelled mode exists to avoid.
- A verifier that raises now fails the attempt as `verification_failed`
  with the exception recorded, instead of crashing the run and losing the
  trace accumulated so far.

## [0.1.0] - 2026-12-22

### Added

- Agent runtime with a verifier step in the loop: planner protocol,
  executor with `$ref` argument chaining, tool registry with declared costs,
  and structured, JSON-serializable execution traces.
- Composite verifiers: output-schema checks, no-progress detection, and
  predicate checks that recompute the expected result from task inputs.
- Fixed failure taxonomy (`verification_failed`, `invalid_tool_call`,
  `tool_error`, `budget_exceeded`, `no_progress`) returned to the planner as
  structured repair feedback.
- Budget enforcement across attempts: maximum steps, cost units, and
  wall-clock time, checked before every step.
- Deterministic evaluation harness with 10 tasks (5 straightforward,
  5 fault-exercising) measuring task success, attempts, steps, and cost with
  the verifier off (baseline) and on.
- CLI with `eval` and `run` subcommands, including `--no-verifier` and
  `--json` modes.
- Test suite covering the runtime loop, verifiers, tools, and evaluation
  harness; GitHub Actions CI on Python 3.11 and 3.12 running tests and the
  evaluation.
- Design documentation in `docs/design.md`, contributing guide, and MIT
  license.

### Measured results

`python -m self_verifying_agent_runtime eval` on the bundled suite:

| Configuration | Task success | Mean attempts | Mean steps | Mean cost units |
|---|---|---|---|---|
| Verifier off (baseline) | 5/10 (50%) | 1.00 | 1.30 | 1.50 |
| Verifier on | 10/10 (100%) | 1.50 | 2.20 | 2.50 |

[Unreleased]: https://github.com/muhammadhuraizasghar/self-verifying-agent-runtime/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/muhammadhuraizasghar/self-verifying-agent-runtime/releases/tag/v0.1.0
