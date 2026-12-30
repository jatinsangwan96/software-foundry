---
name: abandon
description: Stop a foundry job. Closes its PR if one is open, removes its worktree, runs the closing retro on why it stopped, and marks it abandoned.
argument-hint: "<job> [reason]"
disable-model-invocation: true
---

# /foundry:abandon

Arguments: $ARGUMENTS. Read ${CLAUDE_PLUGIN_ROOT}/references/git-safety.md, ${CLAUDE_PLUGIN_ROOT}/references/review-jobs.md (for a review job) and ${CLAUDE_PLUGIN_ROOT}/references/board-schema.md.

1. Find the job: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py find <what the user gave>` (a code such as F-29, a number, or words of its name). If it lists several, ask which. Show its status, PR and branch. AskUserQuestion: **abandon <id> <title>?** Include whether its branch has been pushed.
   On the yes, for any job and before anything else: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/places.py drop <job folder>`, or it could start to build meanwhile, then `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/parts.py stop <job folder>`, which ends a session a script started for it.
   A job with parts: show every part with its status, and ask once for all of them. Do steps 2 to 5 for each part that is not finished, then for the job. First `drop` each part, then `stop` the job, or their sessions would go on working in folders that are gone. (For one part, give its own folder.) A part that is merged stays merged: say so. When only one part is named, follow ${CLAUDE_PLUGIN_ROOT}/references/parts.md § When something goes wrong afterwards.
2. If a PR is open: `gh pr close <n> --comment "<reason>"`. Ask before deleting the remote branch, and keep it by default. A review job's PR belongs to someone else: never close it, comment on it or touch its branch. Skip this step.
3. Stop the job's preview and release its port (`${CLAUDE_PLUGIN_ROOT}/references/preview.md` § Stop; for a part or a job with parts also `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/local.py down <job folder>`), then remove the worktree (`git -C <repo_path> worktree remove <wt>`). Delete the local branch only if the user agreed to delete the remote one. A review job has no branch of its own, and its worktree goes with `--force` (review-jobs.md § done).
4. Record the reason in `job.json.abandoned = {at, reason}`. Run the closing retro. An abandoned job often holds the best lessons.
5. Set the status to `abandoned`. If the job came from the backlog (`job.json.source`, or a `[x]` line ending in `→ <id>`), run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/backlog.py abandon <id>`. Then `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/places.py next`, since it may have made room.
