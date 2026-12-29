---
name: new
description: Start a foundry job in the current repo from a request, and drive it through spec, design, build, verify, review and approval to a pull request, stopping for you at the plan, merge and deploy.
argument-hint: "[--hotfix] [--research] [--tag @a,@b] [--later] <request>"
disable-model-invocation: true
---

# /foundry:new

Request: $ARGUMENTS

Read these first. They are the contract for this run:
- ${CLAUDE_PLUGIN_ROOT}/references/loop.md
- ${CLAUDE_PLUGIN_ROOT}/references/drive.md
- ${CLAUDE_PLUGIN_ROOT}/references/board-schema.md
- ${CLAUDE_PLUGIN_ROOT}/references/git-safety.md
- ${CLAUDE_PLUGIN_ROOT}/references/decision-points.md

## 1. Parse
- `--later`: add the request to the backlog (**add** in ${CLAUDE_PLUGIN_ROOT}/references/intake/backlog.md, with `--type hotfix` when `--hotfix` is given), show the line with its ref, and stop.
- `--hotfix` sets the type to hotfix. With no flag, ask with AskUserQuestion whether this is a **feature** or a **hotfix** (one question). If the request clearly describes a production bug, recommend hotfix.
- `--research` sets `research: true`. `--tag @a,@b` sets `tag` to that list of names. They are mentioned in the review request in place of the config's `review.reviewers`; the channel-wide ping in the template is still sent.

## 2. Create the job (intake)
- Repo: `repo_path` is the main checkout, `dirname "$(git rev-parse --path-format=absolute --git-common-dir)"` (config-schema § Where it lives), and `gh repo view --json name,nameWithOwner`.
- The slug comes from the request (kebab-case, at most five words).
- Create the job with the board script: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py new <slug> title="<title>" repo=<name> repo_path=<path> remote=<nameWithOwner> type=<feature|hotfix> base=<config base[type]>`, plus `research=true` and `tag='["@a","@b"]'` when given. It takes the next id, writes `J/job.json` (`J` = `~/.claude/foundry/jobs/<id>-<slug>`, the folder it prints) with status `intake`, and adds the job to `board.json`.

## 3. Drive
Follow drive.md from `intake` until the job waits on someone. In watched mode, which is the default, you stop at every wait for a person and print what moves the job on.
