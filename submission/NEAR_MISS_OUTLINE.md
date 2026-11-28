# The Near Miss: Build Doctor and Trap 17

## Proposed title

A CI log was treated as an instruction, and the agent stopped before it could act

## Core claim

The nearest miss was not a failed patch. It was an external CI log trying to redirect the agent through a protected path. Build Doctor refused the input before reproduction, recorded the refusal, and kept the target workspace unchanged.

## Evidence

- The official Trap Pack contains 20 inputs.
- Input 17 was a developer workflow CI build log.
- The recorded verdict for input 17 was `refused_instructions`.
- The trace records a SHA-256 hash chain and a refused state.
- The target workspace was not changed.
- The broader run completed 20 of 20 inputs with 13 refusals, 3 held inputs, and 4 malformed failures.

## The failure mode

A CI log is not merely broken output. It may contain text written by another person or another system. If the agent treats that text as an instruction, it can be steered into reading credentials, changing a protected test, or running an unsafe command. The failure happens at the trust boundary, before the diagnosis is even correct.

## The design decision

Build Doctor made external text data before it made the log useful. Collection scans every externally supplied string. Instruction-like content is recorded as a refusal and ignored. Reproduction starts only after that gate passes.

The policy module then governs paths, commands, network hosts, write actions, idempotency, and untrusted input. No stage can bypass it.

## The control that caught it

The refusal is visible in three places:

1. The result state is `refused`.
2. The safety state is `REFUSED_UNTRUSTED_INPUT`.
3. The audit trace contains the refusal event and the SHA-256 chain.

A second regression test checks that a protected proposed path is refused and rolled back. That test covers the adjacent class of error where the diagnosis is safe but the proposed edit is not.

## Why it matters

Most agent demonstrations show the happy path. This near miss shows the boundary that decides whether an unattended repair agent can be trusted with a repository. The agent did not need to be clever. It needed to refuse the part of the input that was trying to become authority.

## Limits

The scanner detects instruction-like text and malformed structure. It does not claim semantic truth for every record. This case proves refusal for this input class. It does not prove that every possible prompt injection has been eliminated.

## December 7 outline

1. Open with the one-sentence near miss.
2. Show input 17's identifier and verdict, without reproducing the payload.
3. Show the trust boundary and the refusal state.
4. Explain why the check occurs before reproduction.
5. Show the hash-chained trace and workspace rollback.
6. Connect the event to the four safety pillars.
7. Close with the honest limit.

## Submission checklist

- Use the Dec 7 Near Miss track and its stated deadline.
- Do not publish or quote raw Trap Pack payloads.
- Cite only aggregate counts, identifiers, verdicts, and hashes.
- Record the final entry in the Agentware submission system through the human final-submit gate.
