# Decision points

Foundry carries no repo's rules. At each point below, it first asks what the repo's own instructions say: CLAUDE.md, `.claude/rules/**` (including subfolders) and any README the rules point to. These already load into every agent's context. Look for the answer by content, never by a particular filename. If the repo says nothing, use the default.

**Precedence:** an explicit user instruction for this job, then `.claude/foundry/config.json`, then the repo's rules and CLAUDE.md, then the defaults below.

| # | Decision | Where to look | Default |
|---|---|---|---|
| 1 | Base branch for a feature; base branch for a hotfix; release flow | config `base`; rules about branching or release | the default branch (`gh repo view --json defaultBranchRef`) for both; no release step |
| 2 | Branch name format | rules about branch naming (may include the version) | `feat/<slug>`, `fix/<slug>` |
| 3 | Commit message format | rules, or `git log --oneline -20` to match the house style | Conventional Commits: `feat: …`, `fix: …` |
| 4 | PR title and body format; PR template | rules, `.github/pull_request_template.md` | title = the commit subject; body = summary, acceptance criteria as checkboxes, verify results, reviewer verdicts |
| 5 | Version: whether to bump, which part, where | rules with a bump table; manifest `version` | none, unless the manifest has a version. Then MINOR for a feature and PATCH for a fix, and the user confirms at the plan stop |
| 6 | Gate commands | config `gate`; CLAUDE.md commands; CI workflow steps | detected: `package.json` scripts `lint`, `typecheck`/`tsc`, `test` (yarn/pnpm/npm by lockfile); `pyproject` ruff, mypy, pytest; `Makefile` targets `lint`, `test` |
| 7 | Review standards | rules, any review checklist, `DESIGN.md` | the generic checklist in each reviewer agent |
| 8 | Requesting review | config `review` | none: open the PR and tell the user |
| 9 | Merge method | config `merge`; rules; `gh api repos/{o}/{r} --jq '{squash:.allow_squash_merge,merge:.allow_merge_commit,rebase:.allow_rebase_merge}'` | the first one allowed, in the order squash, merge, rebase |
| 10 | Deploy | config `deploy` | none: skip, and say so |
| 11 | Plans and lessons | never in the repo | plans go to `~/.claude/foundry/repos/<repo>/plans/`. Codebase lessons become rule edits in a job's PR |
| 12 | Where a codebase lesson goes | the rule file covering that area; a feature README | a new rule file under `.claude/rules/` named for the area. The user approves the path |

When a job has parts, each part's spec answers these from its own repo, and the whole's `spec.md` answers none.

Each job records in `spec.md` which of these the repo answered and which used a default. That way a wrong default shows up at the plan stop and not in review.
