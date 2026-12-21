---
name: rework
description: Send a foundry job back to the builder with your own instruction, starting a new round that goes through verify, review and approval again.
argument-hint: "<job-id> <instruction>"
disable-model-invocation: true
model: sonnet
---

# /foundry:rework

Arguments: $ARGUMENTS (a job id, then your instruction). Read ${CLAUDE_PLUGIN_ROOT}/references/drive.md.

1. Load the job. If it is `done`, `abandoned` or merged, refuse and suggest a new job instead. A review job builds nothing: refuse, and point at `/foundry:status`, which reviews the author's next commits. If the plan has not been approved yet, treat the instruction as a plan change (drive.md § plan) rather than a round.
2. Write `round-<N+1>/rework.md` with the instruction verbatim, the time, and the status the job was in.
3. Log an intervention of kind `rework`, and set `rework_rounds` to 0.
4. Set the status to `build` with round N+1 and drive the job from there. If it already had a PR, the round pushes to the same branch, and drive.md replies in the review thread.
