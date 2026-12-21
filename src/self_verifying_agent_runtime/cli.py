"""Command-line interface.

Usage:
    python -m self_verifying_agent_runtime eval
    python -m self_verifying_agent_runtime run [--no-verifier] [--json]
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Optional, Sequence

from .evaluation import EvaluationReport, run_evaluation
from .planner import ReferencePlanner
from .runtime import AgentRuntime
from .tools import default_registry
from .types import Task
from .verifier import default_verifier


def _format_report(report: EvaluationReport) -> str:
    label = "verifier ON " if report.verifier_enabled else "verifier OFF"
    lines = [
        f"[{label}] tasks={report.task_count} "
        f"success_rate={report.success_rate:.1%} "
        f"mean_attempts={report.mean_attempts:.2f} "
        f"mean_steps={report.mean_steps:.2f} "
        f"mean_cost_units={report.mean_cost_units:.2f}"
    ]
    for outcome in report.outcomes:
        status = "pass" if outcome.task_success else "FAIL"
        lines.append(
            f"  {status}  {outcome.task_id:<26} group={outcome.group:<16} "
            f"attempts={outcome.attempts} steps={outcome.steps} "
            f"cost={outcome.cost_units:.1f}"
        )
    counts = report.failure_category_counts
    if counts:
        rendered = ", ".join(f"{k}={v}" for k, v in counts.items())
        lines.append(f"  failure categories: {rendered}")
    return "\n".join(lines)


def _cmd_eval(_args: argparse.Namespace) -> int:
    for enabled in (False, True):
        print(_format_report(run_evaluation(verifier_enabled=enabled)))
        print()
    return 0


def _demo_task() -> Task:
    return Task(
        id="demo-invoice",
        kind="invoice_total",
        description="Invoice total with a 15% discount and 10% tax.",
        inputs={
            "items": [
                {"price": 120.0, "quantity": 2},
                {"price": 30.0, "quantity": 4},
            ],
            "discount_rate": 0.15,
            "tax_rate": 0.1,
        },
    )


def _cmd_run(args: argparse.Namespace) -> int:
    runtime = AgentRuntime(
        planner=ReferencePlanner(),
        registry=default_registry(),
        verifier=None if args.no_verifier else default_verifier(),
    )
    result = runtime.run(_demo_task())
    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
        return 0 if result.success else 1
    print(f"task: {_demo_task().description}")
    print(f"verifier: {'off' if args.no_verifier else 'on'}")
    for event in result.trace:
        step = f" [{event.step_id}]" if event.step_id else ""
        print(f"  attempt {event.attempt}{step} {event.kind}: {event.message}")
    print(
        f"success={result.success} output={dict(result.output)} "
        f"attempts={result.attempts} steps={result.steps_executed} "
        f"cost_units={result.cost_units:.1f}"
    )
    return 0 if result.success else 1


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="self-verifying-agent-runtime",
        description="An agent runtime with a verifier step in the loop, "
        "budget-aware planning, and measured task-success evaluation.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser(
        "eval", help="Run the benchmark suite with the verifier off and on."
    ).set_defaults(handler=_cmd_eval)

    run_parser = subparsers.add_parser(
        "run", help="Run the demo invoice task and print the execution trace."
    )
    run_parser.add_argument(
        "--no-verifier",
        action="store_true",
        help="Run without verification (the naive plan is accepted as-is).",
    )
    run_parser.add_argument(
        "--json", action="store_true", help="Print the full result as JSON."
    )
    run_parser.set_defaults(handler=_cmd_run)

    args = parser.parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    sys.exit(main())
