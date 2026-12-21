---
name: publish
description: Mark a foundry job's draft pull request ready for review and send the review request the repo's config describes.
argument-hint: "<job-id>"
disable-model-invocation: true
model: sonnet
---

# /foundry:publish

Job: $ARGUMENTS. Read ${CLAUDE_PLUGIN_ROOT}/references/drive.md § pr and ${CLAUDE_PLUGIN_ROOT}/references/notify/slack.md (or the adapter the config's `review.via` names).

1. The job must have a draft PR. If it has none, or the PR is already ready, say so and stop. A review job's PR belongs to someone else: refuse.
2. If `decision.md` is ESCALATE, show its question and confirm the user still wants it published.
3. `gh pr ready <n>`. Then, if `config.review.required`, send the review request.
4. Set `wait: "Review by another developer · #<n>"` and `waiting_on: other`, then update the board.
