---
name: next
description: Take the next request from the foundry backlog for this repo and start it as a new job.
argument-hint: "[repo]"
disable-model-invocation: true
model: sonnet
---

# /foundry:next

Follow ${CLAUDE_PLUGIN_ROOT}/references/intake/backlog.md.

1. Read `~/.claude/foundry/backlog.md`. Take the first unchecked line for the current repo, or for $ARGUMENTS if given. Outside a repo, take the first unchecked line and ask for that repo's local path.
2. If none is found, say so and show the count of pending lines per repo.
3. Show the line and start it exactly as `/foundry:new` would (read ${CLAUDE_PLUGIN_ROOT}/skills/new/SKILL.md and follow it). A `[hotfix]` marker means `--hotfix`, so don't ask for the type.
4. Once the job exists, tick the line and append ` → <id>`.
