# `.claude/foundry/config.json` (per repo, local only)

`/foundry:init` writes it. Keep it out of git with a line in the user's global gitignore, `.claude/foundry/`, and never commit it.

**Where it lives:** `<repo_path>/.claude/foundry/config.json`, where `repo_path` is the repo's main checkout, never a linked worktree: `dirname "$(git rev-parse --path-format=absolute --git-common-dir)"`. Every worktree of a repo (foundry's own, or the user's) therefore shares the one file, so run init once per clone, from any of its worktrees. Never read the config relative to the current directory.

```json
{
  "version": 1,
  "repo": "my-app",
  "base": { "feature": "dev", "hotfix": "main", "release": { "from": "dev", "to": "main" } },
  "gate": ["yarn lint", "yarn typecheck", "yarn test"],
  "preview": { "command": "yarn dev --port {port} --strictPort", "url": "http://localhost:{port}", "port_range": "4100-4199" },
  "deploy": { "dev": "deploy-dev.yml", "prod": "deploy-prod.yml" },
  "design": true,
  "models": { "review-code": "opus" },
  "skills": {
    "spec": [], "design": [], "build": [], "verify": [],
    "review-security": [], "review-code": [], "review-ux": [], "review-ui": [],
    "research": []
  },
  "review": {
    "required": true,
    "via": "slack",
    "channel": "#reviews",
    "reviewers": [],
    "template": "@channel\nPR Review: {title} (#{number})\n{repo} · {type} → {base}\nWhat: {what}\n{url}\n\n{reviewers}"
  },
  "merge": { "method": "squash", "backmerge_required": true }
}
```

| Key | Meaning | When absent |
|---|---|---|
| `base` | where each job type branches from and opens its PR to; release direction | the repo's default branch for everything, no release flow |
| `gate` | commands the verifier runs in order, from the worktree root | detected from the manifest at job start |
| `preview` | how to run the app for the ux/ui reviewers and the verifier's criteria checks: `command` and `url`, where `{port}` gives each job its own port from `port_range` (default `4100-4199`); see `preview.md` | reviewers work from the diff and the mockup only, and say so |
| `deploy` | GitHub Actions workflow file per target, run with `gh workflow run <file> --ref <branch>` | deploy stops are skipped, and the job reports "no deploy configured" |
| `design` | whether the design stage may run | `true` |
| `models` | per-stage model override: `opus`, `sonnet`, `haiku`, `fable` or a full id. `build` replaces the builder's complexity rule (loop.md § Agent prompts, Builder model) | agent defaults; the builder's model follows the spec's `Complexity:` |
| `skills` | per-stage skill names, in order; one tool per layer | the stage uses only foundry's own agent |
| `review` | how review is requested | open the PR and tell the user |
| `merge` | method allowed by the repo's settings; whether a squashed release needs a back-merge | read from `gh api repos/{o}/{r}` at handover |

Stage keys: `research spec design build verify review-security review-code review-ux review-ui review-compat review-data approve retro`. `models` takes any of them. `skills` takes all but `approve` and `retro`: those agents run without the Skill tool, to keep their starting context small.

Template placeholders: `{reviewers} {title} {number} {repo} {type} {base} {what} {ci} {verdicts} {url} {version} {branch}`. `{what}` is the spec's one-line summary. `{verdicts}` looks like `security ✓ code ✓ ui ✓`.

**Who gets mentioned.** The channel-wide ping is literal text in the template (`@channel` or
`@here`), so it is always sent. `{reviewers}` adds named people on top: the job's `tag` (set with
`/foundry:new --tag @a,@b`) when there is one, otherwise `review.reviewers`, a list of names that
is empty by default. Names render comma-separated (`@alice, @bob`). When both are empty,
`{reviewers}` renders as nothing: a line holding only `{reviewers}` is dropped, with the blank line
before it, so the message ends at the PR link.

**Older configs (0.1.x)** have `review.mention` and `{mention}`. Read `mention` as part of the
template's text: `@channel`/`@here` stays a literal ping, and a person's name is read as
`reviewers: [name]`. `/foundry:init --refresh` rewrites the config in the new shape.
