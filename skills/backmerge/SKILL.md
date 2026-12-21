---
name: backmerge
description: Merge the production branch back into the integration branch after a hotfix or squashed release, in a temporary worktree (or through a PR where the branch is protected), and close out waiting hotfix jobs.
argument-hint: ""
disable-model-invocation: true
model: sonnet
---

# /foundry:backmerge

Read ${CLAUDE_PLUGIN_ROOT}/references/git-safety.md. Run it once you have tested prod.

1. From the config, `to` = `base.release.to` (or `base.hotfix`) and `from` = `base.release.from` (or `base.feature`). If they are the same branch, there is nothing to back-merge. Say so and stop.
2. `git -C <repo_path> fetch origin`. If `<from>` already contains `<to>` (compare `ahead_by == 0`), say so, mark the waiting jobs done and stop.
3. Find out whether `<from>` is protected: `gh api repos/{o}/{r}/branches/<from>/protection` (a 404 means it is not).
   - **Not protected:** create a temporary worktree at `origin/<from>` and run `git merge --no-ff origin/<to> -m "<repo's back-merge message format>"`. On conflicts, stop, show them, and ask. Never resolve them silently. Check the result, then push and remove the worktree.
   - **Protected:** open a PR `<to>` → `<from>` titled per the rules. Merge only with a merge commit, never a squash, so history stays joined. Follow the same three-part merge rule.
4. Every job in `live-awaiting-backmerge` for this repo runs its closing retro and goes to `done`. Update the board.
