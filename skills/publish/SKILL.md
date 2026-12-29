---
name: publish
description: Mark a foundry job's draft pull request ready for review and send the review request the repo's config describes.
argument-hint: "<job>"
disable-model-invocation: true
---

# /foundry:publish

Job: $ARGUMENTS. Read ${CLAUDE_PLUGIN_ROOT}/references/drive.md § pr and ${CLAUDE_PLUGIN_ROOT}/references/notify/slack.md (or the adapter the config's `review.via` names).

1. Find the job: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py find <what the user gave>` (a code such as F-29, a number, or words of its name). If it lists several, ask which. It must have a draft PR. If it has none, or the PR is already ready, say so and stop. A review job's PR belongs to someone else: refuse.
2. If `decision.md` is ESCALATE, show its question and confirm the user still wants it published.
3. `gh pr ready <n>`. Then, if `config.review.required`, send the review request.
4. Set `pr.draft=false`, `wait: "Review by another developer · #<n>"` and `waiting_on: other`, then update the board.
