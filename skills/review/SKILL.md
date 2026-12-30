---
name: review
description: Review other developers' pull requests with foundry's reviewers. Each PR becomes a review job, run in parallel - a spec from the change itself, the gate, the reviewers the diff calls for, an approver that checks every finding - and one review is posted per PR, after your yes or without asking if you turned that on.
argument-hint: "<pr> [<pr>…]"
disable-model-invocation: true
---

# /foundry:review

PRs: $ARGUMENTS (numbers or URLs, in the current repo).

Read these first. They are the contract for this run:
- ${CLAUDE_PLUGIN_ROOT}/references/review-jobs.md
- ${CLAUDE_PLUGIN_ROOT}/references/drive.md (§ Preflight, § verify, § review, § Every transition)
- ${CLAUDE_PLUGIN_ROOT}/references/loop.md
- ${CLAUDE_PLUGIN_ROOT}/references/preview.md
- ${CLAUDE_PLUGIN_ROOT}/references/board-schema.md
- ${CLAUDE_PLUGIN_ROOT}/references/git-safety.md

## 1. Check the PRs
- `repo_path` is the main checkout, `dirname "$(git rev-parse --path-format=absolute --git-common-dir)"`, and `gh repo view --json name,nameWithOwner`. A URL must point at this repo; if it does not, say which repo to run it from and skip it.
- Each PR must be open: `gh pr view <n> --repo <nameWithOwner> --json state,author`. Skip a closed or merged one, and say so.
- Skip a PR that already has a review job not `done` or `abandoned`, and name that job: a `board.json` entry with `type: review`, the same `repo`, and `pr` equal to `"#<n>"` (board.json keeps `pr` as that string; `job.json` has `pr.number`).
- With nothing left, stop.

## 2. Create the jobs
For each PR, as `/foundry:new` § 2 does, with the board script's `new`: `type=review`, and the name and title through `--text`, because a PR's title is someone else's words and must never reach the shell:

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py new <slug> type=review repo=<name> … --text <<'FIELDS'
name=PR #<n>: <what it changes, in a few words>
title=Review #<n>: <PR title>
FIELDS
```

The slug comes from the PR title (lower-case words and dashes only). The script allocates each id under a lock, so jobs created one after another never share one.

## 3. Drive
Drive every job by `review-jobs.md` from `intake`, side by side: at each stage, dispatch the agents of every job that is at that stage in one message, and wait for all of them. Ask the run-code question (review-jobs § intake, step 5) for all PRs together, before any job runs code.

Stop at each **post-review**, one PR at a time, or post without a stop when `reviews.py posting` says on (review-jobs § Posting). When every job is `posted`, print a table: id · PR · recommendation · posted review · what moves it on. `/foundry:status` picks up the authors' new commits as new rounds.
