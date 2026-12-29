"""Register a custom tool and verifier, then run one verified task.

Run from the repository root after installing the package:

    python examples/custom_tool_and_verifier.py

The planner first asks for a summary that is too long. The custom verifier
rejects it with structured feedback, the planner shortens the request, and
the second attempt passes. This is the extension pattern for real tools:
the tool declares its cost, the step declares its output schema, and the
verifier checks the property the schema cannot express.
"""

from __future__ import annotations

from self_verifying_agent_runtime import (
    AgentRuntime,
    Budget,
    CompositeVerifier,
    FailureCategory,
    Plan,
    SchemaVerifier,
    Step,
    Task,
    Tool,
    ToolRegistry,
    VerificationResult,
)

MAX_WORDS = 8


def summarize(args):
    words = str(args["text"]).split()
    limit = int(args["max_words"])
    return {"summary": " ".join(words[:limit]), "word_count": min(len(words), limit)}


class SummaryLengthVerifier:
    """Reject summaries longer than the task allows."""

    def verify(self, task, step, call, result, history):
        if not step.is_final or not result.success:
            return VerificationResult.ok("not a final step")
        if result.output["word_count"] > MAX_WORDS:
            return VerificationResult.fail(
                FailureCategory.VERIFICATION_FAILED,
                f"summary has {result.output['word_count']} words, "
                f"limit is {MAX_WORDS}",
                {"word_count": result.output["word_count"], "limit": MAX_WORDS},
            )
        return VerificationResult.ok("summary within the word limit")


class ShorteningPlanner:
    """Ask for too much first, then repair using the verifier feedback."""

    def plan(self, task, feedback):
        limit = 20 if feedback is None else MAX_WORDS
        return Plan(
            steps=(
                Step(
                    id="summarize",
                    tool_name="summarize",
                    arguments={"text": task.inputs["text"], "max_words": limit},
                    output_schema={"summary": "string", "word_count": "number"},
                    is_final=True,
                ),
            ),
            rationale=f"summarize with a {limit} word limit",
        )


def main() -> None:
    registry = ToolRegistry()
    registry.register(
        Tool(
            name="summarize",
            fn=summarize,
            description="Truncate text to a word limit.",
            required_arguments=("text", "max_words"),
            cost_units=1.0,
        )
    )
    runtime = AgentRuntime(
        planner=ShorteningPlanner(),
        registry=registry,
        verifier=CompositeVerifier([SchemaVerifier(), SummaryLengthVerifier()]),
        budget=Budget(max_steps=10, max_cost_units=10.0),
    )
    task = Task(
        id="example-summary",
        kind="custom",
        description="Summarize the note in at most eight words.",
        inputs={
            "text": "The verifier rejected the first summary because it was "
            "longer than the limit the task allowed for the final answer."
        },
    )
    result = runtime.run(task)
    for event in result.trace:
        print(f"attempt {event.attempt} [{event.step_id}] {event.kind}: {event.message}")
    print(f"success={result.success} attempts={result.attempts} output={result.output}")
    assert result.success and result.attempts == 2


if __name__ == "__main__":
    main()
