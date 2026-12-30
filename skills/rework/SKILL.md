---
name: rework
description: Send a foundry job back to the builder with your own instruction, starting a new round that goes through verify, review and approval again.
argument-hint: "<job> <instruction>"
disable-model-invocation: true
---

# /foundry:rework

Arguments: $ARGUMENTS (a job, then your instruction). Read ${CLAUDE_PLUGIN_ROOT}/references/drive.md.

1. Find the job: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py find <what the user gave>` (a code such as F-29, a number, or words of its name). If it lists several, ask which. If it is `done`, `abandoned` or merged, refuse and suggest a new job instead. A review job builds nothing: refuse, and point at `/foundry:status`, which reviews the author's next commits. If the plan has not been approved yet, treat the instruction as a plan change (drive.md § plan) rather than a round.
   For a job in `queued`, `build`, `verify`, `review` or `approve`, first run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/places.py who <job folder>`. Exit code 4: another open session is at work on it and would not see the instruction. Write nothing, give the user its command to say it there, and stop.
2. Write `round-<N+1>/rework.md` with the instruction verbatim, the time, and the status the job was in.
3. Log an intervention of kind `rework`, and set `rework_rounds` to 0.
   For a job with parts, the instruction goes to one part: take it from the words (`F-29 api …`), or ask which. Then follow ${CLAUDE_PLUGIN_ROOT}/references/parts.md § Sending a part back in place of step 4.
4. Set the status to `build` with round N+1 and drive the job from there. If it already had a PR, the round pushes to the same branch, and drive.md replies in the review thread.
