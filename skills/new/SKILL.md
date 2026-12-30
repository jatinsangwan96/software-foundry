---
name: new
description: Start a foundry job from a request, in the current repo or in as many as it needs, and drive it through spec, design, build, verify, review and approval to a pull request, stopping for you at the plan, merge and deploy.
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
- ${CLAUDE_PLUGIN_ROOT}/references/parts.md, once the spec says the work needs several repos, or when there is no repo here

## 1. Parse
- `--later`: add the request to the backlog (**add** in ${CLAUDE_PLUGIN_ROOT}/references/intake/backlog.md, with `--type hotfix` when `--hotfix` is given), show the line with its ref, and stop. Outside any repo, its repo is `any`. It waits there until the user starts it. When they want it started in the background instead of here, add it with `--now`.
- **Kind:** decide what the request is by how it ends, and say which you took. When it could be two, ask with AskUserQuestion, one question, naming only the kinds that fit. Never fall back to feature because nothing else was clear.

  | Kind | What it is | Ends with |
  |---|---|---|
  | `feature` | something new or changed for users, a shared component, the start of a project | merged code |
  | `bug` | something that should work and does not | a merged fix |
  | `upkeep` | clean-up, tooling, performance, security hardening, docs | merged code, seldom a mockup |
  | `design` | a mockup, a plan or a document, with no code | the user's approval of it (drive.md § plan) |
  | `question` | something to find out, check or decide | a written answer (drive.md § plan) |

  A pull request someone else wrote is a review: say to use `/foundry:review`.
- **Type:** `hotfix` with `--hotfix`, or when a bug is broken in production and the user confirms it is urgent. Otherwise `feature`, whatever the kind: the type only says which branch the work starts from.
- `--research` sets `research: true`. `--tag @a,@b` sets `tag` to that list of names. They are mentioned in the review request in place of the config's `review.reviewers`; the channel-wide ping in the template is still sent.

## 2. Create the job (intake)
- Repo: `repo_path` is the main checkout, `dirname "$(git rev-parse --path-format=absolute --git-common-dir)"` (config-schema § Where it lives), and `gh repo view --json name,nameWithOwner`. Outside any repo, or when the user names none and the request plainly spans several, leave out `repo`, `repo_path`, `remote` and `base`: the plan decides (parts.md § Which repos).
- The name is what people will see and type: at most 45 characters, in the user's own words, naming the thing and not the task ("Saved playlist filters", not "Implement filters").
- The slug comes from the request (kebab-case, at most five words).
- Create the job with the board script: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py new <slug> kind=<kind> repo=<name> repo_path=<path> remote=<nameWithOwner> type=<feature|hotfix> base=<config base[type]>`, plus `research=true` and `tag='["@a","@b"]'` when given. Add `--text` and give `name=<name>` and `title=<title>`, one per line, on standard input through a quoted heredoc (`<<'FIELDS'`), so the shell never reads the words. It takes the next id, writes `J/job.json` (`J` = `~/.claude/foundry/jobs/<id>-<slug>`, the folder it prints) with status `intake`, and adds the job to `board.json`.

## 3. Drive
Follow drive.md from `intake` until the job waits on someone. In watched mode, which is the default, you stop at every wait for a person and print what moves the job on.
