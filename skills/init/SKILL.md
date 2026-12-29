---
name: init
description: Set foundry up in the current repo. Detects the gate, base branches, deploy workflows, merge settings and the skills enabled here, asks only what it cannot read, and writes .claude/foundry/config.json (kept out of git). Run once per clone; every worktree of the clone shares it.
argument-hint: "[--refresh]"
disable-model-invocation: true
---

# /foundry:init

Write `<repo_path>/.claude/foundry/config.json` for this repo, following `${CLAUDE_PLUGIN_ROOT}/references/config-schema.md`. Foundry writes nothing else into the repo.

## 1. Locate
- `repo_path` is the main checkout, even when init runs in a linked worktree: `dirname "$(git rev-parse --path-format=absolute --git-common-dir)"` (config-schema § Where it lives). The repo name comes from `gh repo view --json name,owner,defaultBranchRef`.
- If a config exists and `--refresh` was not passed, show it and ask whether to refresh. A refresh keeps every value the user set and proposes changes only for what has drifted.

## 2. Detect (read, don't ask)
Go through each decision point in `${CLAUDE_PLUGIN_ROOT}/references/decision-points.md` and read the repo's CLAUDE.md, `.claude/rules/**` and `.github/workflows/*`:
- **base**: branching or release rules, and the default branch. Look for a separate integration branch such as `dev`.
- **gate**: commands in CLAUDE.md, then the CI workflow's lint, typecheck and test steps, then manifest scripts. Use the package manager the lockfile implies.
- **preview**: the dev-server script and port (from config files or `.env.example`, never from `.env`). If the dev server takes its port from the command line or a `PORT` variable, write `command` and `url` with `{port}` so each job previews on its own port (`${CLAUDE_PLUGIN_ROOT}/references/preview.md`). Add the tool's strict flag where it has one (Vite: `--port {port} --strictPort`), so a taken port fails instead of silently moving to another. Make sure the flags reach the tool: `yarn dev --port {port}` passes them on, but npm needs them after `--` (`npm run dev -- --port {port} --strictPort`). Leave `port_range` at its default unless the repo's rules reserve those ports.
- **local**: only when the user works across repos (another repo in `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/repos.py list` installs this one's package or calls it, or the other way round). Propose it from the repo's own docs on running locally (config-schema § local). Read how the app starts: anything it would do to shared systems when run locally (queue workers, scheduled jobs, consumers) must be switched off by a setting in `env`, and if the repo has no such setting, leave `local` out and say why. Name variables that hold keys, never read or write their values, and put every production key in `unset`.
- **publish**: for a package others install, the workflow that publishes it, or that merging does; and a `check` command.
- **deploy**: `workflow_dispatch` workflows whose names or jobs mention deploy, with dev/staging/prod split by name or inputs.
- **merge**: `gh api repos/{owner}/{repo} --jq '{squash:.allow_squash_merge,merge:.allow_merge_commit,rebase:.allow_rebase_merge}'`. Set `backmerge_required` when merge commits are off and there is a release flow.
- **design**: true if the repo has UI files.

## 3. Map skills to stages
List every skill enabled in this session, from user plugins and the repo's own, using the available-skills list you were given. Read each one's description and propose at most two per stage, in order, with one tool per layer. The stages are spec, design, build, verify, review-security, review-code, review-ux, review-ui and research. Interactive, question-asking skills can map only to spec or design, and they run at the plan stop.

**Readiness check**, per mapped skill: **ready**, **needs setup** (give the exact step, for example a DESIGN.md that `/impeccable document` would create, or labels a setup skill creates; run it only on the user's yes, because it writes into the repo), or **skipped** (the stage falls back to foundry's own agent). Show a table.

## 4. Ask only what could not be read
Use AskUserQuestion, at most four questions per call, and only for gaps. Always ask about **review**: required? via which chat app (slack is built in)? which channel? which people to mention by default (optional; none is the default, and `--tag` names them per job)? Then show the default template, which opens with `@channel` on its own line and ends with the named reviewers, if any. If `gh` has several accounts (`gh auth status`) and the active one cannot push here, ask which `account` this repo uses. If a chat bot listens for requests (`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/listen_slack.py status` says a library is ready), ask which names people use for this repo and which channels are about it, for `intake`. Ask about models only if the user wants overrides (offer "use defaults").

## 5. Write
- `mkdir -p <repo_path>/.claude/foundry` and write `config.json` there (the whole file, via a temp file and `mv`).
- Make sure it is ignored. Run `git -C <repo_path> check-ignore -q .claude/foundry/config.json`. If it is not ignored, add `.claude/foundry/` to the user's global excludes file (`git config --global core.excludesFile`) on the user's yes. Never add it to the repo's `.gitignore`.
- Record where the repo is, so the backlog page can start its jobs: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/repos.py add <repo> <repo_path>`. Do this on a `--refresh` too, and when a config already exists and the user keeps it.
- Make sure `~/.claude/foundry/{jobs,repos,lessons,worktrees}` exist. Create `board.json` (`{"version":1,"jobs":[]}`) and `backlog.md` (`# Backlog`) if they are missing.

## 6. Report
Show the config, the skills table and what is still needed, such as a sign-in per environment for browser checks. Then say: "Start a job with `/foundry:new <request>` or `/foundry:next`."
