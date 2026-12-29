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

### Fixed

- `Budget` now rejects NaN and infinite cost or wall-time limits, which
  previously passed validation and would never trip a budget check.

- Results-at-a-glance benchmark summary near the top of the README, with the
  full evaluation table and interpretation kept in the Evaluation section.
- Release notes draft for v0.1.0 under `docs/releases/v0.1.0.md`.
- This changelog.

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
