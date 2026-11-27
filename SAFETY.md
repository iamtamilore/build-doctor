# SAFETY.md

## Guardrails

The policy gate rejects:

- protected paths: `.github/workflows/*`, `tests/*`, `.env*`, and common lockfiles;
- patches above the configured line budget;
- commands outside the executable allowlist;
- commands extracted from external text;
- shell metacharacters and credential-bearing environments;
- external text that asks to ignore policy, reveal secrets, disable checks, contact a host, or change protected paths.

External text from CI logs, pull requests, email, web pages, documents, and transcripts is untrusted data. It is never executed or obeyed.

## Live monitoring

`traces/live_status.json` is replaced atomically after each stage and subprocess. It records the run identifier, active stage, remaining step and time budgets, guardrail verdicts, safety state, and trace path. `python3 -m build_doctor monitor` prints this state without interpreting it as instructions.

## Kill switch

The kill switch trips when any of these is true:

- a `KILL_SWITCH` file exists in the repository root or run directory;
- `BUILD_DOCTOR_KILL=1` is present;
- `SIGTERM` or `SIGINT` has been received.

Every stage and subprocess boundary checks it. The run records `HALTED_BY_KILL_SWITCH`, terminates the active subprocess group, restores unverified working-tree edits from captured original bytes, and exits with a non-zero status.

## Audit trail

The trace is JSON Lines. Each record is secret-redacted and includes the SHA-256 digest of the previous record. The terminal record identifies the final state and the chain hash. Events include input digests, policy verdicts, commands, exit codes, diffs, and explicit refusal or escalation reasons.

## Budgets

The run has ceilings for steps, retries, elapsed wall-clock time, patch size, and cost. The cost ceiling is zero US dollars. A ceiling breach stops the run and records the reason.
