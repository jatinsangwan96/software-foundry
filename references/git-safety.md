# Git safety

These are not negotiable. Each line comes from a real failure.

## Merging
- A merge needs all three: (1) an approving review from another developer **of the last commit**, (2) green required checks, (3) the user's explicit yes at the merge stop. This holds even when the platform would allow more, for example an unprotected branch.
- Foundry never approves its own PR and never asks the PR author to approve their own PR. On someone else's PR, a review job posts an approval only when the user picks it, or when the user turned posting on and the PR's own checks are green (review-jobs.md § Posting).
- Check approval freshness:
  `gh pr view <n> --json headRefOid,reviews --jq '{head: .headRefOid, last: ([.reviews[] | select(.state!="COMMENTED")] | group_by(.author.login) | map(max_by(.submittedAt) | {who: .author.login, may: .authorAssociation, state, of: .commit.oid}))}'`
  At least one must be `APPROVED` and `of` the `head`, by someone who may write (`gh api repos/{o}/{r}/collaborators/<login>/permission`), and none `CHANGES_REQUESTED`. Dates do not tell: a commit can be made long before it is pushed, and approved code be older than it looks.
- Merge through `gh pr merge <n> --<method> --match-head-commit <head>`, with the commit that was approved, and never switch a local branch to do it. `gh pr merge` can fail locally when the base branch is checked out in another worktree. In that case use `gh api -X PUT repos/{o}/{r}/pulls/<n>/merge -f merge_method=<method> -f sha=<head>`.
- Read the merge methods the repo allows before handover (decision point 9). If merge commits are off, a release dev → main is squashed and the back-merge main → dev is **required**. The release PR body says why.

## Commands
- Chain dependent steps with `&&`, never with `;`. (A failed `git add` followed by a commit made the wrong commit.)
- Before every push, run `git -C <wt> show --stat HEAD`, or `git log --stat origin/<base>..HEAD` for several commits, and confirm the files are the intended ones. Anything unexpected stops the push.
- Never amend, rebase or force-push a commit that has been pushed. A fix is a follow-up commit. Use `--force-with-lease` only on a branch foundry created that has had no review yet, and say so.
- Never `git add -A` or `git add .`. Name the paths. Never commit `.env*`, credentials, `*.local.*`, `.claude/foundry/` or `.claude/settings.local.json`.
- Never bypass hooks (`--no-verify`) or signing.

## The user's checkouts
- Never switch branches, stash or reset in `repo_path`. All work happens in `~/.claude/foundry/worktrees/<id>-<slug>`, created with `git -C <repo_path> worktree add -b <branch> <wt> origin/<base>` after `git -C <repo_path> fetch origin <base>`.
- Compare only against `origin/<base>`, never the local `<base>` branch. The local branch belongs to the user's checkout and is often behind (job 002's reviewers all found `dev` stale). Fetch first: `git -C <repo_path> fetch origin <base>`. Every diff, log and file list a stage takes against the base uses `origin/<base>`.
- Back-merges and releases use a temporary worktree, `~/.claude/foundry/worktrees/_tmp-<op>-<ts>`, that is removed afterwards with `git worktree remove`.
- When a job ends, stop its preview and release its port (`preview.md` § Stop), then remove its worktree: `git -C <repo_path> worktree remove <wt>`. Delete the local branch only if it is merged.
- A review job (review-jobs.md) is the one exception to the two rules above: its worktree is detached at the PR's head commit (`worktree add --detach <wt> <head>`), it creates no branch, and it is removed with `worktree remove --force`, since nothing of foundry's lives in it and the gate's or the install's leftovers would block a plain remove.

- A package linked from another part's worktree (parts.md § The local set) is never committed: before every push of a part, `local.py unlink` and `local.py clean`.

## Tool versions
- The verifier records `node -v`, the package manager version, `python --version` and whatever the gate uses, and compares them with the versions CI pins (`.nvmrc`, `engines`, the workflow's `node-version`). A mismatch is reported as a warning. (A test passed on Node 22.22 and failed on CI's 22.23.)

## Identity
- Before the first commit in a worktree, confirm that `git config user.email` resolves (it inherits from the repo). Foundry never sets identity itself.
- When the repo's config names an `account`, use it for that repo's commands only, and never switch the machine's active account: `export GH_TOKEN="$(gh auth token -u <account>)"` in the same command as each `gh` call, and push with `git -c credential.helper= -c 'credential.helper=!gh auth git-credential' push …` in that same command. Never print the token.
- Before any `gh` write, check `gh auth status` and confirm that the active account can push to `remote`. If it can't, stop and tell the user which account to switch to.
