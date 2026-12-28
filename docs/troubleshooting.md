# Troubleshooting

## The run stops before finishing the task

Check which limit stopped it: steps, tokens, cost, or repeated verifier rejections. Each has a different fix. Raising every limit at once hides whether the agent was stuck or genuinely needed more room.

## The verifier keeps rejecting similar attempts

Read the rejection reasons across attempts. If they are identical, the planner is not using the feedback or lacks a tool that can produce a passing state. If they keep changing, the task criteria may be ambiguous; tighten the verifier so each rejection names the specific unmet condition.

## Success rate changed after a model or prompt update

Re-run the same task set with the same budgets and verifier before concluding anything. Record model, prompt version, and budget with results; otherwise a configuration change is indistinguishable from a capability change.

## A tool result seems to be ignored

Confirm the result was included in the next planning context and not truncated away. Large tool outputs should be summarized with the key fields preserved, and the trace should show what the planner actually saw.
