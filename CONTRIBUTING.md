# Contributing

Thanks for your interest in improving this project.

## Development setup

```bash
git clone <repository-url>
cd self-verifying-agent-runtime
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m pytest -q
```

The core package uses only the Python standard library. Please keep it that
way; new runtime dependencies need a clear justification in the pull request.

## Guidelines

- Add or update tests for any behaviour change. The evaluation harness is
  deterministic on purpose — do not introduce randomness, wall-clock
  dependence, or network calls into the benchmark suite.
- New failure modes should get a `FailureCategory` rather than a free-text
  message, so evaluation reports can aggregate by cause.
- New verifiers should implement the `Verifier` protocol and be composable
  through `CompositeVerifier`.
- Keep names descriptive: a reader should be able to tell what a module,
  class, or task does from its name alone.

## Reporting issues

Please include the task definition, the execution trace
(`python -m self_verifying_agent_runtime run --json` shows the format), and
what you expected to happen instead.
