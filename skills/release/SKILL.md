---
name: release
description: Release the current repo's integration branch to production. Lists everything waiting (foundry jobs and hand-made PRs), proposes the version, opens one release PR, and after approval and your yes merges, tags, back-merges if needed and deploys.
argument-hint: "[version]"
disable-model-invocation: true
model: sonnet
---

# /foundry:release

Read ${CLAUDE_PLUGIN_ROOT}/references/git-safety.md, ${CLAUDE_PLUGIN_ROOT}/references/decision-points.md (points 1, 5, 9 and 10) and ${CLAUDE_PLUGIN_ROOT}/references/board-schema.md. A release belongs to the repo, not to a job.

## 1. What is waiting
- Read `config.base.release`, for example `{from: dev, to: main}`. If there is none, say the repo has no release flow and stop.
- `git -C <repo_path> fetch origin`. Then `gh api repos/{o}/{r}/compare/<to>...<from>` and list its commits and the PRs they came from (`gh pr list --state merged --base <from> --search <sha>`, or the PR numbers in the commit subjects).
- Mark each PR as a foundry job (match `job.json.pr` of a job whose `type` is not `review`) or hand-made. A review job's PR is someone else's work that foundry only reviewed: list it as hand-made, and never move a review job's status.
- Show the table. Ask with AskUserQuestion: **all ready to release?**

## 2. Version and branch
- Propose the version from the repo's bump rules, as the highest bump among the included changes, unless $ARGUMENTS gives one. The user confirms.
- If the rules want a release branch or a version-bump commit, create it in a temporary worktree (git-safety § checkouts) and push it. Otherwise open the PR straight from `<from>`.

## 3. Release PR
- Title and body per the repo's rules. The body lists the included PRs, and if `merge.backmerge_required` it says why a back-merge follows.
- Send the review request per the config. Record the release in `~/.claude/foundry/repos/<repo>/releases.json` with `{version, pr, jobs, status}`.
- Stop and wait for review. `/foundry:status` doesn't track releases, so tell the user to re-run `/foundry:release`, which resumes from `releases.json`.

## 4. On resume: merge, tag, back-merge, deploy
- Check git-safety § merging (a fresh approval, green CI), then AskUserQuestion **merge?** and merge with the allowed method.
- Tag: `gh release create v<version> --target <to> --generate-notes`, if the rules tag releases.
- If `backmerge_required`, run the `/foundry:backmerge` procedure now (${CLAUDE_PLUGIN_ROOT}/skills/backmerge/SKILL.md).
- AskUserQuestion **deploy to prod?** and run `config.deploy.prod` per drive.md § deploy.
- Every included foundry job goes to `live`, then runs its closing retro, then goes to `done`. Update the board.
