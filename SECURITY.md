# Security policy

## Supported versions

This project is at version 0.1.0 and does not yet maintain parallel release
branches. Security fixes are applied to the `main` branch and included in the
next release. Please test against the current `main` before reporting an
issue that may already be fixed.

## Reporting a vulnerability

Please do not open a public issue with exploit details. Use GitHub private
vulnerability reporting for this repository if it is available under the
Security tab. If that option is not available, contact the maintainer through
the GitHub profile linked from this repository and share only enough detail
to arrange a private exchange. Include the affected version or commit, the
smallest reproduction you have, and the impact you observed.

## Security boundaries

The runtime is a verification loop, not a sandbox. A registered tool runs
with the full privileges of the host process, so only register tools you
trust and validate tool arguments inside the tool when they cross a trust
boundary. The planner is also trusted code: a malicious or compromised
planner can request any registered tool, and the verifier only checks the
results it is configured to check.

Budgets limit steps, declared cost units, and wall time between steps. They
do not interrupt a tool that blocks or runs indefinitely, so tools that call
external services should set their own timeouts. Traces and run results may
contain task inputs and tool outputs; treat exported JSON as sensitive if
your tasks carry private data, and redact it before sharing.
