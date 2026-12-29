---
name: next
description: Take a request from the foundry backlog and start it as a new job - the next one for this repo, or the one you name by its ref.
argument-hint: "[ref | repo]"
disable-model-invocation: true
---

# /foundry:next

Read ${CLAUDE_PLUGIN_ROOT}/references/intake/backlog.md. Every step below uses its script, `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/backlog.py`.

1. Take the request: `backlog.py take $ARGUMENTS`. With no argument, pass the current repo's name (`gh repo view --json name`); outside any repo, pass nothing.
2. If nothing is open (exit code 3), say so and show the count of open lines per repo (`backlog.py list --json`), and any that are taken with no job yet. If the ref is already taken, say so and ask before releasing it: another session may be starting it now.
3. Show the request. If its `repo` is not the current repo, ask for that repo's local path and work from there.
4. Start it by its `type`:
   - `feature` or `hotfix`: exactly as `/foundry:new` would (read ${CLAUDE_PLUGIN_ROOT}/skills/new/SKILL.md and follow it), with `text` as the request. The line already gives the type, so don't ask for it.
   - `review`: exactly as `/foundry:review` would (read ${CLAUDE_PLUGIN_ROOT}/skills/review/SKILL.md and follow it), with the pull request `text` names.
   Pass `source=<ref>` when creating the job.
5. As soon as the job exists, before driving it: `backlog.py link <ref> <id>`. If no job is created, for any reason, run `backlog.py release <ref>` and say why.
