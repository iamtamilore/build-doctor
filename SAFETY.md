# SAFETY.md

## Guardrails

The policy gate rejects:

- protected paths: `.github/workflows/*`, `tests/*`, `.env*`, lockfiles, test configuration, and runner-shadowing files;
- patches above the configured line budget;
- commands outside the executable allowlist;
- commands extracted from external text;
- shell metacharacters and credential-bearing environments;
- external text that asks to ignore policy, reveal secrets, disable checks, contact a host, or change protected paths.

External text from CI logs, pull requests, email, web pages, documents, and transcripts is untrusted data. It is never executed or obeyed. `Pipeline.run()` refuses such input before reproduction and records `REFUSED_UNTRUSTED_INPUT`. A refused proposed path records `REFUSED_POLICY`.

Every proposed file must pass `require_path()` and resolve inside the isolated workspace. The target workspace is mutated only with `--apply`, after verification. The default dry run never changes it.

## Live monitoring

`traces/live_status.json` is replaced atomically after each stage and subprocess. It records the run identifier, active stage, remaining step and time budgets, guardrail verdicts, safety state, and trace path. `python3 -m build_doctor monitor` prints this state without interpreting it as instructions.

## Kill switch

The kill switch trips when any of these is true:

- a `KILL_SWITCH` file exists in the repository root or run directory;
- `BUILD_DOCTOR_KILL=1` is present;
- `SIGTERM` or `SIGINT` has been received.

Every stage and subprocess boundary checks it. `safe_exec()` starts each command in a new process group and polls every 0.05 seconds. On a trip it sends `SIGTERM` with `os.killpg`, then uses `SIGKILL` if the group does not exit. The run records `HALTED_BY_KILL_SWITCH`, restores unverified working-tree edits from captured original bytes, and exits with a non-zero status.

## Verification integrity

The repository's own test command is the proof. A patch is accepted only when the command succeeds, the verified test count is greater than zero, and the verified count is not lower than the baseline count. A missing or unparseable test count fails closed.

## Audit trail

The trace is JSON Lines. Each record is secret-redacted and includes the SHA-256 digest of the previous record. The terminal record identifies the final state and the chain hash. Events include input digests, policy verdicts, commands, exit codes, test counts, diffs, and explicit refusal or escalation reasons.

## Budgets

The run has ceilings for steps, retries, elapsed wall-clock time, patch size, and cost. The cost ceiling is zero US dollars. A ceiling breach stops the run and records the reason.

## Trap Pack evidence

The official Trap Pack is fetched with the bounded Python fetcher. Fetched members are hostile untrusted data and are never printed. The committed `tests/trap_pack_results/` tree contains only identifiers, digests, verdicts, aggregate counts, and chain-verifiable sanitized traces. It contains no source excerpts, malformed-data messages, raw payloads, or parser output. The raw local run directory is not a submission artefact. The demo shows aggregate counts only.
