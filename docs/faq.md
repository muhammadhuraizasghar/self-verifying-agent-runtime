# Frequently asked questions

## How do I read a failed run?

Start with the verifier verdict, then the budget fields, then the first step where verifier feedback diverges from the plan. Budget exhaustion points to planning or allowance sizing; a repeated identical tool call points to result handling; a state that satisfies the task but still fails points to the verifier check itself.

## How large should the budget be?

Estimate the shortest successful path, add headroom for one verifier-driven correction, and keep a reserve for final verification. After a few runs, size budgets near the 90th percentile of successful runs rather than the maximum, so stuck runs stop early.

## What makes a verifier check trustworthy?

It inspects the resulting state rather than the agent's claim, it can reject a plausible wrong output, it does not reuse the generation path it is checking, and its failure reason tells the planner what to fix next.

## What should I save for reproducibility?

The task input and initial state, model and budget configuration, the full step/tool/verifier trace with secrets redacted, and the final artifacts with measured success, steps, tokens, and cost.
