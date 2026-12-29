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
  "local": { "run": "…", "url": "…", "uses": {} },
  "publish": { "workflow": "publish.yml", "check": "npm view my-package@{version} version" },
  "account": null,
  "intake": { "names": [], "slack": { "channels": [] } },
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
| `local` | how the repo runs next to other repos of the same job, and how it is pointed at them; § local | `preview` is used, and the part is pointed at nothing |
| `publish` | for a package that other repos install: `workflow`, the GitHub Actions file to run after a merge (leave out when merging publishes it), and `check`, a command that succeeds once `{version}` can be installed | the user is told to publish, and asked when it is done |
| `intake` | how requests from a chat find this repo: other `names` people use for it, and per chat the `channels` that are about it (`intake/chat.md`) | the repo's own name and pull request addresses |
| `account` | the GitHub login to use for this repo, when it is not the machine's active one (git-safety § Identity) | the active account |
| `deploy` | GitHub Actions workflow file per target, run with `gh workflow run <file> --ref <branch>` | deploy stops are skipped, and the job reports "no deploy configured" |
| `design` | whether the design stage may run | `true` |
| `models` | per-stage model override: `opus`, `sonnet`, `haiku`, `fable` or a full id. `build` replaces the builder's complexity rule (loop.md § Agent prompts, Builder model) | agent defaults; the builder's model follows the spec's `Complexity:` |
| `skills` | per-stage skill names, in order; one tool per layer | the stage uses only foundry's own agent |
| `review` | how review is requested | open the PR and tell the user |
| `merge` | method allowed by the repo's settings; whether a squashed release needs a back-merge | read from `gh api repos/{o}/{r}` at handover |

## local

Used only when a job has parts in several repos (parts.md § The local set). Everything that is particular to a repo is said here and nowhere in foundry.

A service or an app:

```json
"local": {
  "build": "npm run build",
  "run": "node {worktree}/dist/index.js",
  "cwd": "empty",
  "env": { "PORT": "{port}", "WORKERS": "off", "CACHE_URL": "redis://127.0.0.1:{cache.port}" },
  "unset": ["PROD_KEY"],
  "helpers": [{ "name": "cache", "run": "redis-server --port {port} --save ''" }],
  "url": "http://localhost:{port}",
  "ready": "http://localhost:{port}/health",
  "timeout": 120,
  "about": "Uses the shared dev database. Queue workers are off, so nothing that runs in a queue can be tried here.",
  "uses": {
    "my-ui-kit": { "link": "@acme/ui-kit" },
    "my-api": { "env": { "VITE_API_URL": "{url}" } }
  }
}
```

A package that others install:

```json
"local": { "build": "npm run build", "run": "npm run watch", "output": "dist" }
```

| Key | Meaning | When absent |
|---|---|---|
| `run`, `url` | the command that serves it, and its address | `preview.command` and `preview.url` |
| `build` | run once first, in the worktree | nothing |
| `output` | makes it a package: the folder its build writes, which others link. `run` is then optional: a watch build, so a change shows at once | it is a service or an app |
| `cwd` | `empty` starts it in an empty folder, for an app that reads settings from the current one | the worktree |
| `env`, `unset` | variables to set and to remove. Name a key's variable here, never its value | none |
| `helpers` | what it needs beside it, each on a free port of its own, as `{<name>.port}` | none |
| `ready` | an address that answers with success once it can be used | any answer from `url` |
| `port` | a port to take when it is free, for an app that only works fully on that one | a free one from 4200 to 4299 |
| `timeout` | seconds until it must be ready | 120 |
| `about` | what an agent must know or must not try | nothing |
| `uses` | per other repo: `link`, the package name to link in `node_modules`, or `env`, variables to set with that part's `{url}`. All addresses are chosen before anything starts, so two repos may each name the other | that repo's shared version is used |

`{worktree}` and `{port}` may stand in any command. An app served by Vite that links a package puts `{vite_config}` where its command takes options (`npx vite {vite_config} --port {port} --strictPort`): foundry fills in a config that wraps the repo's own, so the linked package shares its React and shows changes; it is empty when nothing is linked.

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
