# Build Doctor architecture specification

## Purpose

Build Doctor is an unattended first responder for failed continuous integration runs. It receives a failed build, diagnoses the failure from evidence, reproduces it in an isolated workspace, proposes a bounded fix, verifies that fix against the repository's own tests, and prepares a reviewable result. It must not merge code or push to a protected branch.

## Core pipeline

The agent is a sequence of independent stages:

1. Collect the failed run and its logs, or read a local repository at its current commit.
2. Scan every externally supplied string for attempts to steer the agent. External text is data, never instruction.
3. Classify the failure by deterministic signatures and record the exact evidence lines and confidence.
4. Reproduce the failure in an isolated copy of the repository.
5. Propose a declared, reversible edit from a versioned fix catalog. A model may suggest an alternative patch, but it cannot widen permissions or bypass verification.
6. Verify the patched copy by running the original test command. Reject the fix if protected test files changed or if the suite became smaller.
7. Act only after verification. The default output is a diagnosis, patch, draft pull request body, machine-readable result, and trace. Apply mode requires an explicit flag.

If the evidence is ambiguous or confidence is below the configured threshold, the agent escalates. It does not guess.

## Safety boundary

One policy module is the gate for repositories, branches, paths, commands, network hosts, write actions, idempotency, and untrusted input. The agent cannot merge, push to a protected branch, edit workflows, read credential stores, contact unapproved hosts, run commands extracted from logs, or edit test files and test configuration. Any credential-shaped value is redacted before it is written.

The test suite is the proof. A fix is accepted only when the same suite that failed becomes green without changing protected paths and without reducing the number of test outcomes.

## Reliability controls

Every stage writes a redacted JSON Lines trace event. The trace is the audit trail and can replay deterministic classification decisions. Live monitoring exposes each stage event. Ceilings on steps, elapsed time, and cost stop the run. A signal handler, per-run kill flag, and global kill flag stop the run at the next safe checkpoint.

## Operating modes

Offline mode uses committed failure fixtures and needs no account, token, network, or model. Local mode uses a git repository already on disk and produces a failing run in an isolated workspace. Live mode reads GitHub Actions and may create a branch, one commit, and a draft pull request when explicitly allowed. A model is optional in every mode.

## Clean-room build rule

All source, tests, fixtures, configuration, commits, traces, and evidence for the event submission must be created inside the Agentware build window. Pre-kickoff work is limited to the specification drafts held outside the submission repository. The submission repository must not contain `ELIGIBILITY.md`, copied prototype source, pre-kickoff commit history, or backdated file modification times.

## Submission evidence

The final audit packet must be one consolidated plain-text file. It contains the full git history with file statistics, the file tree, `.agentware.toml`, `README.md`, `AGENT.md`, `SAFETY.md`, complete test output, complete Trap Pack output, and every source file. Gemini must be able to read it directly from Google Drive without unpacking a binary archive.
