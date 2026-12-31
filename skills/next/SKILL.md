---
name: next
description: Take a request from the foundry backlog and start it as a new job - the next one for this repo, or the one you name by its ref.
argument-hint: "[ref | repo]"
disable-model-invocation: true
---

# /foundry:next

Read ${CLAUDE_PLUGIN_ROOT}/references/intake/backlog.md. Every step below uses its script, `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/backlog.py`.

1. Take the request:
   - With an argument ($ARGUMENTS): `backlog.py take --ref <argument>`. On exit code 3 it is not a ref, so `backlog.py take --repo <argument>`.
   - Without one: `backlog.py take --repo <the current repo's name>` (`gh repo view --json name`), or plain `backlog.py take` outside any repo. When this repo has none left, say how many requests name no repo (`backlog.py list any`).
2. If nothing is open (exit code 3), say so. Run `backlog.py list` and show the count of open lines per repo and every `taken:` line it prints. If the ref is already taken, show what the script says: when a job was created from it, run the `link` command it gives and point to `/foundry:status <id>`; otherwise ask before releasing it, because another session may be starting it now.
3. Show the request. A `review` with no repo belongs to the repo in its pull request's address; when `text` holds only a number, release it and ask for the address. For any other request whose `repo` is null, the plan decides where it belongs: create the job without `repo`, `repo_path`, `remote` and `base` (${CLAUDE_PLUGIN_ROOT}/references/parts.md § Which repos). If its `repo` is not the current repo, take that repo's path from `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/repos.py list`, or ask for it, and work from there.
4. Start it by its `type`, and pass `source=<ref>` when creating the job:
   - `feature` or `hotfix`: exactly as `/foundry:new` would (read ${CLAUDE_PLUGIN_ROOT}/skills/new/SKILL.md and follow it), with `text` as the request. A `[hotfix]` line is an urgent bug, so don't ask for its kind or type. On any other line, take the kind from the words (new § 1) and ask only when two fit.
   - `review`: exactly as `/foundry:review` would (read ${CLAUDE_PLUGIN_ROOT}/skills/review/SKILL.md and follow it), with the pull request `text` names.
   When `~/.claude/foundry/inbox/<ref>.md` or `~/.claude/foundry/door/<ref>.md` exists, the request came from a chat (${CLAUDE_PLUGIN_ROOT}/references/door.md § The request's words): `request.md` is the line's `text`, then that whole file as it is, warning included. Its pictures are named in it by path; copy them into the job folder and read them.
5. As soon as the job exists, before driving it: `backlog.py link <ref> <id>`. If no job is created, say why, and:
   - it can never start (the pull request is merged, closed or already has a review job): `backlog.py close <ref> "<why>"`, so it does not block the lines below it;
   - it could start later (the repo has no config yet, the user said not now, an error): `backlog.py release <ref>`.
