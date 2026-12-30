# foundry

A generic software factory for Claude Code. It turns a request into a reviewed pull request. It merges and deploys only when you say yes, and it learns from every time you step in.

Foundry carries no rules of its own. At fixed **decision points**, such as the base branch, the branch format, the version, the gate commands, review standards and deploy, it reads what the repo you are in says: its CLAUDE.md and `.claude/rules/`. Where the repo says nothing, it falls back to generic defaults.

## Install

```sh
claude plugin marketplace add jatinsangwan96/nexus
claude plugin install foundry@jatinsangwan
```

Then, in a repo: `/foundry:init`.

## The loop

```
SHAPE   intake → research? → spec → design (UI only) → ◆ you approve the plan
BUILD   build → verify → reviewers in parallel → approver   (max 2 rework rounds, then escalate)
SHIP    pull request → review request (per repo config) → human review → ◆ merge? → ◆ deploy?
```

Every stage is a subagent with one input folder and one output file. Agents get their context from files, never from the conversation. The orchestrator is the command you ran, and it is the only writer of the board.

| Agent | Model | Effort | Writes |
|---|---|---|---|
| foundry-researcher | opus | high | `research.md` |
| foundry-spec-writer | opus | high | `spec.md` |
| foundry-designer | opus | high | `design.md`, `mockup.html` |
| foundry-builder | sonnet, or opus when the spec says `Complexity: high` or after an escalation | high | commits in its own worktree, `build.md` |
| foundry-verifier | sonnet | medium | `verify.md` |
| foundry-review-security | opus | high | `review-security.md` |
| foundry-review-code | sonnet | medium | `review-code.md` |
| foundry-review-ux / -ui | sonnet | medium | `review-ux.md`, `review-ui.md` (UI changes only) |
| foundry-review-compat | sonnet | medium | `review-compat.md` (published packages) |
| foundry-review-data | sonnet | medium | `review-data.md` (schemas, migrations, queues) |
| foundry-approver | opus | high | `decision.md` |
| foundry-retro | sonnet | low | `retro.md` with proposed lessons |

To override a stage's model for one repo, use the config's `models` block (`build` there replaces the complexity rule).

**Keeping token use down.** The orchestrator is the session you run the commands in, and it runs on that session's model throughout, so start foundry sessions on Opus (the default): it decides every hand-off, and a session that switches model mid-job writes its whole context to the cache again. Each round starts a fresh builder instead of resuming the last one, whose cache has expired by then. Agents that don't need a browser run with a short tool list and no MCP servers; your `CLAUDE.md` files and the repo's still load in every agent. Every job's state lives in its folder, so start each new job in a fresh session (or after `/clear`); `/foundry:status <id>` picks up any job from any session.

**Measuring it.** `/foundry:metrics` reads Claude Code's session logs, which hold every agent run's tokens turn by turn, and keeps what it finds in `~/.claude/foundry/metrics.json`. Claude Code deletes old logs after about a month; the record keeps their runs, so the history only grows. Foundry refreshes it when a job closes. The page at `http://127.0.0.1:48484/metrics` shows:
- cost per job, split by phase and grouped by plugin version;
- the median job and each phase's share in every version;
- each agent's starting and peak context;
- one job at a time, in two tabs: **Path**, a map of numbered steps from intake to its last status with agents that ran at the same time framed together, round markers, your stops and each review's verdict; and **Timeline**, the same runs on a time axis, each with its round, model and context curve;
- the orchestrator sessions.

Cost is an estimate at API list prices, the same for every version, so versions compare fairly; it is not what a subscription bills.

## Jobs

A job is a whole piece of work, and its kind says how it ends: **F** feature, **B** bug, **U** upkeep (clean-up, tooling, performance, docs), **R** review, **D** design (an approved mockup or plan, no code) and **Q** question (a written answer, no code). Each has a name and a code, such as `F-7`; commands take either.

## Work across several repos

A request does not have to name a repo. When the work needs more than one pull request, the plan splits it into **parts**, one per pull request, and you approve one plan for all of them, with the contracts they share. Then:

1. Each part is built, checked and reviewed in its own background session, inside its own repo. Parts that don't wait for each other run side by side, as far as there are building places (below).
2. When all are built, foundry runs them together on your machine, linked to each other, and tries the whole. Nothing is published or deployed for this. What fails goes back to the part at fault.
3. Then their pull requests open, and merge in the right order, with your yes for each. That one yes also covers putting it on dev; production always asks separately.

How a repo runs locally is said in that repo's own config (`local` in `references/config-schema.md`). Foundry only starts what it says, on free ports, waits until it answers, passes each address on, and stops it all again. A linked package needs no change in `package.json`; for Vite apps foundry brings a small config that makes linked React packages work.

## How much is built at once

**Answering a job.** Click it on the board. The pop-up says in plain words what will be done and what it asks you: choose an answer, write your own, or ask about it first. Then press the button, and it goes on in the background; nothing has to be typed in a terminal. An answer the plan was not written for brings the plan back to you once more before anything is built. Reviews are posted, and pull requests merged and deployed, from the same pop-up. It also shows how the job got here, and opens the plan and the mockup on a page of their own, easy to read or as they were written. A part of a job, and a job of several parts after its plan, are still answered with `/foundry:status`.

Plans, mockups and reviews start as they come. Building is what loads a machine, so there are four building places. The plan gives each job a size from 1 to 10, which you see and can change when you approve it: 1 to 5 takes one place, 6 to 10 takes two. A job with no place waits, urgent ones first, its card says for which jobs, and it starts by itself in a background session once there is room (while foundry's page server runs, or when another job finishes). A place is free again when the job is ready for its pull request, waits for your answer, or its session closes. Nothing new starts while the machine is overloaded, and background builds give way to your own work. You can always say to start one anyway.

To change it: `{"building": {"places": 4, "large": 6, "load": 3}}` in `~/.claude/foundry/settings.json`. This replaces `max_parts`, which is no longer read.

## Requests from Slack

**From another program.** `/foundry:connect <name>` gives a program on this machine a key, and you choose which repos it opens. With it the program can add requests, to start now or later, ask how things stand, pass on answers, and hear what becomes of them (`references/door.md`). It cannot approve, build, merge or deploy. What it asks for runs in a locked session that can read those repos and its own job, and nothing else on this machine that is foundry's or in your home folder; every other repo is answered as if it did not exist.

`/foundry:listen` connects a Slack bot of your own to the backlog. Tag it on a bug, an issue, a feature, a change or a pull request, write to it directly, or use its "Send to the backlog" shortcut. It works out what is asked and which repo it is for, adds it to the backlog and answers in the thread. You start it from the backlog page, unless you let requests start by themselves.

The bot is an app in your own workspace, made from foundry's template. The listener runs on your machine over one outgoing connection, keeps its tokens in the macOS Keychain, and sorts each message with one small model call that has no tools. Which names and channels belong to a repo is said in that repo's config (`intake`).

**Now or later.** Every request says when it starts. Add one on the backlog page and choose *Start now* or *Keep for later*; `/foundry:new` starts at once and `/foundry:new --later` keeps it. What is to start now begins as soon as there is room, in the background, and stops for you at its plan. **Pause** on the backlog page holds everything that would start by itself. The pages are served from login on (macOS), and that is also what starts, posts and builds: no chat is needed. It uses the sign-ins of `claude` and `gh`, not keys that only a terminal has. After an update of foundry, run `/foundry:board` once, so that the new version takes over. `/foundry:board stop` ends it.

**Starting from the chat** is off until you turn it on with `/foundry:listen auto on`. Then a request from anyone in your own workspace starts as soon as there is room (one at a time and five a day, unless you say otherwise), and goes as far as the plan and mockup of a feature, the report of a bug, or a finished review. The bot reports in the thread, and writes to you directly when a job waits for your answer. Every stop stays yours: nothing said in Slack approves a plan, a merge or a deploy. Reviews wait for your yes too, until `/foundry:listen posting on`: then they are posted under your GitHub account as comments, or as an approval when nothing is open and the checks are green. Ask again in the same thread after new commits, and the next round starts. It answers questions about the code in the thread too, once you turn that on (`/foundry:listen answers on`). When a review or a bug raises something only the product people can decide, it can ask that in the same thread, tag whoever can decide it, and bring the answer back (`/foundry:listen decisions names`). You can also ask it, in a channel, to review all open pull requests there that nobody approved, or to look into all the bugs posted there. With `/foundry:listen watch #channel`, tagging you there on a pull request counts as asking the bot for its review. Such a session is locked: Claude Code's sandbox gives it no network, no key files and nothing to write but its own report, and it cannot push, build or run a project's code. You go on from its report in a session of your own. It does use your Claude usage. Requests from guests and other companies always wait for you.

## Commands

| Command | Does |
|---|---|
| `/foundry:init` | Detects the repo's setup, maps your enabled skills to stages, and writes `.claude/foundry/config.json` (kept local) |
| `/foundry:new <request>` | Starts a job and drives it to a PR. Flags: `--hotfix`, `--research`, `--tag @a,@b`, `--later` |
| `/foundry:next [ref \| repo]` | Takes a request from `~/.claude/foundry/backlog.md` and starts it: the next one for this repo, or the one you name by its ref. A `[review]` line starts a review job |
| `/foundry:status` | Checks every job against GitHub, moves each one forward, and asks about what is waiting on you |
| `/foundry:rework <job> <instruction>` | Starts a new round with your instruction |
| `/foundry:publish <job>` | Marks a draft PR ready and sends the review request |
| `/foundry:release` | Releases the integration branch to production in one PR, then merges, tags, back-merges and deploys |
| `/foundry:backmerge` | Merges production back into the integration branch |
| `/foundry:abandon <job>` | Stops a job and runs its retro |
| `/foundry:review <pr…>` | Reviews other developers' PRs in parallel and, after your yes, posts one review per PR |
| `/foundry:board` | Opens foundry's local pages at `http://127.0.0.1:48484`: the index (every command, what waits on you, the agents and repos), `/board`, `/backlog` (every open request, its source, and a button to start one or several as parallel jobs) and `/metrics` |
| `/foundry:metrics` | Collects token, cost and context measurements and opens the metrics page beside the board |

## What foundry writes where

- **Your repo:** the job's code, plus any rule edits you approved from the retro, all through the job's PR. Also `.claude/foundry/config.json`, which stays out of git. No plan files, no lessons folders and no settings entries.
- **`~/.claude/foundry/`:** `board.json`, `metrics.json`, `backlog.md`, `jobs/`, `worktrees/`, `repos/<repo>/plans/` and `lessons/<agent>.md`.
- **`~/.claude/rules/working-style.md`:** lessons about how you like to work, loaded in every repo.

## Safety

Foundry never merges on its own. A merge needs three things: an approval from another developer that is newer than the last commit, green CI, and your yes. It never touches your checkouts, because every job works in its own worktree. Before every push it checks `git show --stat`, and it never amends a pushed commit. See [`references/git-safety.md`](references/git-safety.md).

## Layout

```
.claude-plugin/plugin.json
skills/<command>/SKILL.md      one skill per command
agents/foundry-*.md            13 stage agents
references/                    loop, drive, decision points, config schema, git safety, board schema,
                               preview, review jobs, parts, intake/backlog, notify/slack
dashboard/*.html               the pages: index, board, backlog, metrics, and view for one file of a job
dashboard/css/, dashboard/js/  base.css and common.js are shared; each page adds one file of each
scripts/board.py               the one writer of job.json and board.json
scripts/backlog.py             the one writer of backlog.md: add, list, take, link, release, close, abandon
scripts/serve.py               serves the pages on this machine, starts jobs from the backlog page and takes answers from the board
scripts/answers.py             what a job waits for, what you answered on its page, and the session that does it
tests/                         python3 -m unittest discover tests
scripts/parts.py               creates and starts the parts of a job, and says what each may do next
scripts/local.py               runs a job's parts together on this machine; vite-linked.mjs is its Vite config
scripts/sessions.py            starts background Claude sessions; used by starts.py and parts.py
scripts/starts.py              starts backlog requests, and remembers which session has which
scripts/connections.py         who holds a key, and which repos it opens
scripts/door.py                requests and events for programs that hold a key
scripts/launchd.py             keeps the page server running from login on (macOS)
scripts/autostart.py           which requests start by themselves, the limits, and what to report
scripts/reviews.py             posts a finished review, and begins its next round
scripts/locked.py              the lock on a session that started by itself
scripts/listen_slack.py        the Slack listener: hears, fetches and replies
scripts/intake.py              turns a chat message into backlog lines, for any listener
scripts/repos.py               where each repo set up for foundry lives
scripts/metrics.py             collects measurements from the session logs into metrics.json
```

## Roadmap

1. Pilot: one repo, the full loop, release, back-merge, backlog, board and retro
2. Range: a repo with no UI, a package, a repo with no rules
3. Several repos: parts, tried together locally, landed in order; then a warning when a release goes out of order
4. GitHub Issues intake; requests that start with no one watching
5. Model adapters for other providers

MIT licensed.
