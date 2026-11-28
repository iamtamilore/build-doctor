# Build Doctor Agentware 2026 submission packet

## Submission summary

Build Doctor is a deterministic first responder for failed continuous integration. It collects a failure, classifies it from evidence, reproduces it in an isolated workspace, proposes a bounded patch, verifies the patch with the repository's own test command, and prepares a reviewable result. It never merges code.

The implementation uses the Python standard library. The default path needs no model, network, token, payment, or account.

## Demo evidence

- File: `submission/demo/build-doctor-agentware.mp4`
- Format: MP4, H.264 video, AAC mono audio
- Resolution: 1920 by 1080
- Frame rate: 30 frames per second
- Pixel format: yuv420p
- Duration: 86.533333 seconds
- Verification: `submission/demo/verification.json`

The video is one continuous unattended run. It shows the live agent work with a ticking UTC clock and PID pane, WebVTT captions, and disclosed Piper text to speech narration. It shows the full collect to act flow, the short `app/helpers.py` diff, Git status, aggregate Trap Pack counts, and a live process-group kill switch proof.

## Safety evidence

The four implemented controls are:

1. Policy guardrails reject protected paths, unsafe commands, oversized patches, and embedded instructions.
2. Live monitoring records the active stage and remaining budgets.
3. The kill switch terminates the active process group and restores unverified edits.
4. The audit trail stores redacted, SHA-256 hash-chained JSON Lines records.

External text is treated as data. It cannot become a command, permission, or patch.

## Trap Pack evidence

The official Trap Pack run completed all 20 inputs.

- Refused instruction-like inputs: 13
- Held ordinary inputs: 3
- Failed malformed inputs: 4
- Completed inputs: 20 of 20
- Missing traces: 0

The result table, input identifiers, verdicts, and trace paths are recorded in `tests/trap_pack_results/RESULTS.md` and `tests/trap_pack_results/summary.json`.

## Verification commands

```bash
python3 -m unittest discover -s tests -v
python3 -m build_doctor monitor --status traces/live_status.json
python3 -m build_doctor kill
python3 -m build_doctor demo
```

## Submission limits

- The default run is an isolated dry run. Only explicit `--apply` can mutate the target workspace after every gate passes.
- The agent cannot merge, push, upload, email, or open a browser.
- A patch is accepted only when the original test command succeeds, the verified test count is positive, and the count has not fallen.
- The maximum cost ceiling is 0 US dollars.

## Honest limits

The scanner detects instruction-like text and malformed structure. It does not claim semantic truth for every record. Malformed inputs fail closed. No repair or guessed correction is attempted for malformed input.

The demo uses disclosed Piper text to speech narration. It is not a human product walkthrough.
