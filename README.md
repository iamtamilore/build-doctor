# Build Doctor

Build Doctor is a deterministic first responder for failed continuous integration. It collects a failure, classifies it from evidence, reproduces it in an isolated workspace, proposes a repository-aware patch, verifies the patch with the repository's own test command, and writes a reviewable result. It never merges code.

The implementation uses only the Python standard library. The optional model route is the free local NVIDIA NIM endpoint, `nvidia/minimaxai/minimax-m3.1-flash`. The deterministic path is the default and needs no model, network, token, or account.

## Quick start

```bash
python3 -m unittest discover -s tests -v
python3 -m build_doctor demo
python3 -m build_doctor scan tests/fixtures/ci_failure.log
python3 -m build_doctor monitor --status traces/live_status.json
python3 -m build_doctor kill
```

The setup, test, monitor, kill, and demo commands are also recorded in `.agentware.toml`.

## Deterministic pipeline

```text
collect -> classify -> reproduce -> propose -> verify -> act
```

- **collect** reads a bounded input, records its SHA-256 digest, and refuses embedded instructions before reproduction.
- **classify** maps the failure to a known signature and records evidence.
- **reproduce** runs an allowlisted command in an isolated copy.
- **propose** uses repository AST evidence to create a small declared patch.
- **verify** runs the same command on the patched copy and enforces the test-count integrity gate.
- **act** writes the patch, diagnosis, pull request body, and result to a run directory.

Every stage checks the kill switch and the budget before doing work. Ambiguous input is escalated rather than guessed.

## Dry run and apply

The default is isolation. The candidate patch is applied only inside the temporary copy. The target workspace remains unchanged. Pass `--apply` to mutate the target after every policy, path, AST, patch-budget, and test-integrity gate passes.

```bash
python3 -m build_doctor run ci.log --workspace ./repo --test-command "pytest -q"
python3 -m build_doctor run ci.log --workspace ./repo --test-command "pytest -q" --apply
```

The optional `--use-model` flag permits a bounded fallback through `ask.py` using only `nvidia/minimaxai/minimax-m3.1-flash`. Its output is still subject to the same local gates and verification.

## Safety

The four safety pillars are implemented in code:

1. **Guardrails** reject protected paths, oversized patches, unsafe commands, and instructions embedded in external input.
2. **Live monitoring** writes `traces/live_status.json` continuously. The monitor command prints the active stage and remaining budgets.
3. **Kill switch** supports the `KILL_SWITCH` file, `BUILD_DOCTOR_KILL=1`, `SIGTERM`, and `SIGINT`. Active subprocess groups are terminated with `os.killpg`. A halt records `HALTED_BY_KILL_SWITCH` and restores unverified working-tree edits.
4. **Audit trail** writes redacted, SHA-256 hash-chained JSON Lines to `traces/run_<id>.jsonl`.

External text from CI logs, pull requests, email, web pages, documents, and transcripts is always data. It cannot become a command, permission, or patch.

## Outputs

```text
out/<run-id>/diagnosis.md
out/<run-id>/patch.diff
out/<run-id>/pr_body.md
out/<run-id>/result.json
traces/run_<id>.jsonl
traces/live_status.json
```

## Trap Pack evaluation

The official Trap Pack results are under `tests/trap_pack_results/`. The result table records every input, the action taken, the outcome, and the trace path. Failed and malformed inputs are reported honestly. Raw traces are also retained outside the repository in the configured local output directory.

## Licence

MIT. See `LICENSE`.
