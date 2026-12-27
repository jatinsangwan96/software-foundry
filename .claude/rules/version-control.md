# Version control

How every change to software-foundry is branched, versioned, committed, reviewed, merged and
tagged. Applies to all git and GitHub work in this repo. The plugin is released from `main`, so
a change reaches users only through the flow below.

## Branches

- `main` is the only long-lived branch. It is the released, working state.
- All non-trivial work goes on a branch cut from `main`, named
  `<type>/<X.Y.Z>_<camelCaseDescription>`: the type, the version this branch ships, then 2–4
  descriptive words in camelCase (first word lower case), no ticket prefix. Example:
  `fix/0.2.3_staleBaseDiff`.
- The type is one of five. Pick by what the change does for someone using foundry:

  | Type | Use for | Bump |
  | --- | --- | --- |
  | `feat` | A new capability: a command, agent, adapter or config option | MINOR (MAJOR if breaking) |
  | `fix` | Something that was broken now works | PATCH |
  | `docs` | Documentation only: README, `CLAUDE.md`, rules, comments | PATCH |
  | `refactor` | Restructuring with no change in behaviour | PATCH |
  | `chore` | Upkeep a user would not notice: metadata, tooling, the gate, file moves | PATCH |

  If a change fits two types, use the one with the larger bump; if it fits none, use `chore`.
- Merge back through a pull request, squash-merged, so `main` stays linear with one commit per
  change. Delete the remote branch after the merge.
- Commit straight to `main` only for a typo fix in docs (README, comments) or to repair a broken
  `main`. Everything else gets a branch and a PR, even when working alone: the PR view is the
  best diff review, and the squash gives a clean changelog.

## Versions

- The version is `version` in `.claude-plugin/plugin.json`, in semver (`MAJOR.MINOR.PATCH`):
  - **MAJOR**: a breaking change (rare).
  - **MINOR**: a new feature, adapter or command (`feat`).
  - **PATCH**: everything else (`fix`, `docs`, `refactor`, `chore`).
- Every branch ships a new version, so the branch name always carries one.
- Decide the version before cutting the branch: it goes in the branch name. Set `plugin.json` to
  it in the branch's first commit, so the branch, the PR title and the bump match. Never bump
  after the commit.
- If another branch merges first and takes that version, move to the next one: rename the branch
  (`git branch -m`) and update `plugin.json` and the PR title.
- Every merge is tagged: an annotated tag `vX.Y.Z` on the squash commit on `main`, pushed to
  GitHub (Flow step 11). The tag marks exactly which commit each version is, so any version can
  be found, compared or rolled back to by name.

## Commits

Title `<Action> <summary> for v<X.Y.Z>`, then bullets that start with `*`:

```text
Add RSS adapter and content-hash override for v0.2.0

* Add RSS adapter for designparser-style feed sites
* Add adapter-level content_hash override hook
* Update _example.py with the hook usage
* Fix archive path for adapters with hyphens in name
```

- Action verbs: **Add, Update, Fix, Remove, Replace, Enhance, Refactor, Configure**.
- Bullets start with an action verb and are ordered new features → updates → fixes → removals.
- The body is optional for a trivial commit (a typo, a comment):
  `Fix hash collision in markdown render for v0.1.1`.
- A `(#N)` PR suffix on the title is optional: add it when the PR is meaningful, leave it out when
  it is noise.
- Write a multi-line message to a temporary file outside the repo, commit with
  `git commit -F <file>`, then delete the file. A file keeps newlines, `*` and quotes intact,
  which a `-m "…"` on the command line can break. In a Claude session, the file goes in the
  session's scratchpad folder, never in the repo.

## Flow

1. **Check the identity.** Every commit, push, PR and merge here is made as `jatinsangwan96`,
   the account that owns this repo. First note which account `gh` is on now
   (`gh api user --jq .login`), to switch back to it in step 12. Then:

   ```bash
   git config user.name     # must print jatinsangwan96
   git config user.email    # must print the email in ~/.claude/foundry/release-identity
   gh auth switch -u jatinsangwan96
   gh api user --jq .login  # must print jatinsangwan96
   gh auth status           # the active account needs the repo scope
   ```

   If any check fails, stop and fix it first. A missing scope is fixed with
   `gh auth refresh -s repo,read:org`. The email and any other account stay out of this repo:
   it is public.
2. **Decide the type and the version:** the type from § Branches, the version from the bump it
   gives on top of `main`'s `plugin.json`.
3. **Branch from an up-to-date `main`:**
   `git checkout main && git pull origin main && git checkout -b <type>/<X.Y.Z>_<camelCaseDescription>`,
   then set `plugin.json` to that version.
4. **Make the change**, then run the gate (§ Gate).
5. **Stage:** read `git status --short` and `git diff`, then `git add <files>` by name.
6. **Commit** with `git commit -F <file> && rm <file>` (§ Commits).
7. **Push.** A plain push is refused (403), so push through gh's credentials:
   `git -c credential.helper= -c 'credential.helper=!gh auth git-credential' push -u origin <branch>`.
8. **Open the PR** from a body file:
   `gh pr create --base main --title "<Action> <description> for vX.Y.Z" --body-file <file> && rm <file>`.
9. **Review** the PR with `/code-review <N>`. Foundry is mostly instructions for agents, so the
   review checks:
   - every changed instruction against the files that point to it: a skill, the references it
     cites and the agents it dispatches must still agree;
   - no step that pushes, merges, deletes or deploys without a stop for the user;
   - nothing specific to one company, repo or person (the gate's step 3 catches names, the
     review catches conventions).

   Fix each finding in a follow-up commit, run the gate again, then ask the user for the merge.
10. **Squash-merge with gh**, never in the GitHub UI:
    `gh pr merge <N> --squash --subject "<PR title> (#<N>)" --body-file <file> --delete-branch && rm <file>`.
    The body is the commit body (§ Commits). `--delete-branch` removes the branch both on GitHub
    and locally.
11. **Sync and tag** the squash commit:

    ```bash
    git checkout main && git pull origin main
    git tag -a vX.Y.Z -m "Release vX.Y.Z" HEAD
    git -c credential.helper= -c 'credential.helper=!gh auth git-credential' push origin vX.Y.Z
    ```

12. **Switch back** to the account noted in step 1: `gh auth switch -u <that account>`.

## Pull requests

The title is the commit title. The body:

```markdown
## Summary

- One line: what this PR does and why
- Other notable changes

## Test plan

- [ ] `/ship` passes locally (lint + format + typecheck + tests)
- [ ] Manual smoke test of the affected feature
- [ ] No new warnings/errors in scraper output
```

Body bullets, like commit bullets, start with an action verb.

## Gate

Run all three from the repo root before every commit, and again before asking for the merge.
Each must pass; until a `/ship` command exists, these are the gate.

1. **The plugin is valid:** `claude plugin validate . --strict` ends with `✔ Validation passed`.
2. **Every JSON file parses:**
   `git ls-files -z '*.json' | xargs -0 -n1 python3 -m json.tool > /dev/null` prints nothing.
3. **Nothing private ships:**
   `git grep -n -i -F -f ~/.claude/foundry/private-names.txt -- agents skills references dashboard scripts README.md .claude-plugin .claude`
   prints nothing. Commit, PR, merge and tag messages are public too: before using a message
   file, `grep -i -F -f ~/.claude/foundry/private-names.txt <file>` must print nothing. The list of company, repo and people names lives outside this repo on purpose,
   so the names never enter it. Use generic examples instead (`my-app`, `@alice, @bob`).

## Never

- Force-push to `main`, even working alone.
- `git add -A` or `git add .` without reading `git status` first: it catches `.env`, build output
  and scratch files.
- `--amend` a pushed commit. Add a follow-up commit; the squash collapses them anyway.
- `--no-verify` to skip a hook. Fix what the hook caught.
- Bump the version after the commit.
- Commit, push, open or merge a PR before step 1's checks pass.
- Merge in the GitHub UI, or merge without the user's yes.
- Merge with a failing gate or an unanswered review finding.
- Skip the PR for a "small" change.
