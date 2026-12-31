# software-foundry

The `foundry` Claude Code plugin: a generic software factory that takes a request through spec,
design, build, verify, review and approval to a pull request, stopping for the user at the plan,
the merge and the deploy. Listed in the catalog repo `nexus` (marketplace `jatinsangwan`),
installed at user scope as `foundry@jatinsangwan`.

## Hard rules

- **Generic only.** No company, product, repo or person names in anything that ships (agents,
  skills, references, dashboard, README). Foundry reads each repo's own rules at its decision
  points; it never carries them. A convention that belongs to one codebase goes in that repo.
- **Public repo.** Nothing private goes in a commit: no work email, no internal names, no tokens.

- **No chat in foundry.** It knows no chat app but a repo's own choice of how to ask for a review (`references/notify/`). A bot is
  a program of its own that asks through the door.

## Layout

| Path | What |
| --- | --- |
| `.claude-plugin/plugin.json` | Name and version. The version is the one to bump. |
| `skills/<command>/SKILL.md` | One skill per `/foundry:<command>`; all user-only (`disable-model-invocation`). |
| `agents/foundry-*.md` | The stage agents, dispatched by the skills. |
| `references/` | The contracts the skills and agents follow: loop, drive, decision points, config and board schemas, git safety, intake and notify adapters. |
| `dashboard/` | The pages (index, board, backlog, metrics), served by `scripts/serve.py`. Plain HTML, CSS and JavaScript modules with no build step: `css/base.css` and `js/common.js` are shared, and each page adds one file of each. |
| `scripts/board.py` | The one writer of `job.json` and `board.json`, run by the orchestrator at every transition. |
| `scripts/backlog.py` | The one writer of `backlog.md`: every intake adds requests through it, and `/foundry:next` takes them. |
| `scripts/serve.py` | Serves the pages on localhost, starts jobs from the backlog page, and every 20 seconds makes the round that keeps foundry working with no chat: `round_()` is the only place it is made. Its start action takes refs only, from its own page only (Host, Origin and token checks): keep it that way. Answers are taken behind the same checks, and so is the choice of the repos a key opens: never through the door. A job's mockup is shown without scripts, its other files never as HTML. |
| `scripts/answers.py` | The user's answer to a waiting job, from its pop-up: what can be answered, whether it is still what the user saw, and the session that carries it out by `references/answers.md`. Only the button gives leave; text from the job is passed on marked as the job's. |
| `scripts/parts.py` | Creates the parts of a job from its plan, starts their sessions and says what each may do next. Writes through `board.py`. |
| `scripts/places.py` | Who may build now: the building places, the sizes, the queue. The only way into `build`, for jobs and parts alike; it starts what waited. A locked session must never be able to put its job in that queue. |
| `scripts/local.py`, `scripts/vite-linked.mjs` | Run a job's parts together on this machine, from what each repo's config says under `local`. No command, variable or port of any repo belongs in them. |
| `scripts/sessions.py` | Starts background Claude sessions, for `starts.py`, `places.py` and `parts.py`. |
| `scripts/starts.py` | Starts backlog requests and keeps `sessions.json`, for the page server and every session alike, so neither starts what the other is starting. |
| `scripts/connections.py` | Who holds a key, which repos it opens, and what came through it. Every limit of such a request is looked up here. |
| `scripts/door.py` | The requests and events for programs outside foundry (`references/door.md`). No request approves, builds, merges, deploys, reads a file or runs a command: keep it that way. What a key does not open is answered in the same words as what does not exist. |
| `scripts/launchd.py` | Keeps the page server running on macOS, from login on. |
| `scripts/autostart.py` | Which requests start by themselves, the limits, the pause, and notes to the user. `[now]` is the user's word: an ordinary session. `[auto]` came through the door: only while its key stands, and always locked. Once each; it never answers a stop. |
| `scripts/repos.py` | Where each repo set up for foundry lives (`repos.json`), so a job can be started in it. |
| `scripts/reviews.py` | The one place a review is posted from: it checks the draft against the diff and the PR as it is now, and posts only what is written for the author. Also the next round of a review. |
| `scripts/decisions.py` | Product questions a review or a bug raised: kept, and brought back once decided. `door.py` tells whoever asked; nothing here asks anyone. A question is asked once: `settled.json` shows a job what others decided or asked, held to what its connection asked for, to one GitHub owner, and never from a private repo into a public one. |
| `scripts/follow.py` | Looks at the pull requests of open jobs in every round: an approval brings the Merge button, comments and new commits start a session. It never merges, comments or pushes itself. A review's next round is always locked, and a job with a session at work is left alone. A start counts only once the job has moved. |
| `scripts/proposals.py` | Rules people proposed through the door. Only `/foundry:retro` settles one, on the user's yes, and the script writes it. |
| `scripts/locked.py` | The lock on sessions nobody started by hand: Claude Code's sandbox settings, and a hook that carries out a few exact read commands outside it. A request from the door is held to its key's repos and its own job. Anything unknown stays in the sandbox. A new command there needs an attack tried against it. |
| `scripts/metrics.py` | Collects token, cost and context measurements from Claude Code's session logs into `metrics.json`, which `dashboard/metrics.html` shows. Use it to judge any change meant to save tokens. |

`${CLAUDE_PLUGIN_ROOT}` expands in SKILL.md text but not in the Bash environment.

## The pages (`dashboard/`)

- **The index reads the plugin.** Commands and agents come from the skill and agent files through
  `/api/plugin`. When a command gains an option, add its meaning to `OPTIONS` in `js/home.js`.
- **More than four values is a select.** Use `choice()` from `js/common.js` for every filter or
  picker (the choices of a job's question are radio buttons, each with room for a sentence): it draws buttons for up to four values and foundry's own select beyond that. Repos are
  always a select, but for the ticks of a key on the index, where several are chosen at once. Never a native `<select>`.
- **Each page has a yard name beside its plain one:** Gate office (index), Job yard (board), Loading
  dock (backlog), Fuel log (metrics). The header and the index show both; the links and addresses use
  the plain one.
- **Draw only what changed.** A click on a row must not redraw the list.

## Jobs

- **A job is a whole piece of work; a part is one pull request in one repo.** People see its code
  (F-7, B-8) and its name, never a bare number. `references/parts.md` is the contract for parts. The kinds and what each ends with are in
  `skills/new/SKILL.md` § 1.
- **Words, not symbols.** What a job or part is doing is said in words, from `js/jobs.js`. Yellow
  means "your call" and nothing else.

## The board (`dashboard/board.html`)

- **All stages at once.** Every stage is a column on one screen. Stages are never tabs or
  click-to-reveal; a separate view (a job list, say) may be a tab.
- **One fixed column width.** Every stage column, empty or full, keeps the same width whatever
  the viewport or how many jobs a column holds. When the columns don't fit, the board scrolls
  sideways in its own container, with a visible affordance and keyboard and shift+wheel support;
  the header never scrolls sideways.

## The opened job (`dashboard/js/ask.js`)

- **It answers.** What a job asks is answered in its pop-up, never by a command, unless `answers.py`
  has no button for that stop. A new stop gets its button there, its paragraph in
  `references/answers.md` and its place in `answerable()`.
- **Plain words.** The pop-up shows the brief (`references/board-schema.md` § Briefs), not the plan.
- **Nothing typed is lost.** The board redraws every 2 seconds: what the user writes lives in the
  page's state, and focus is put back.

## The backlog (`dashboard/backlog.html`)

- **One flat list, no sections.** Every open request is a row. Its source (by hand, Slack, GitHub
  Issues, …) is a value in a column and a filter, so a new intake never changes the layout.

## Runtime state (not in this repo)

Foundry keeps its state in `~/.claude/foundry/`: `board.json`, `backlog.md`, `jobs/`,
`lessons/<agent>.md`, `repos/<repo>/plans/` and `worktrees/`. Each repo's settings are in that
repo's `.claude/foundry/config.json`, kept out of git.

## Checking a change

Run `python3 -m unittest discover tests`: it uses a home of its own and a stand-in for Claude. Every change must pass the gate in [version-control § Gate](./rules/version-control.md). Branching, committing, merging and tagging follow
[.claude/rules/version-control.md](./rules/version-control.md).

## After a merge

A change in this clone does nothing until it is merged and the installed plugin is updated. Once
the merge is tagged (version-control § Flow, step 11):

1. Update the installed plugin from GitHub:
   `claude plugin marketplace update jatinsangwan && claude plugin update foundry@jatinsangwan`.
   It should report the new version.
2. Check the cached copy is the new one: `ls ~/.claude/plugins/cache/jatinsangwan/foundry/`
   lists the new version's folder.
3. Change the running parts over: `python3 <that folder>/scripts/serve.py start`. Restart every Claude Code session that uses foundry. A running session keeps the version it
   started with.
4. If the change touched an agent, skill or reference, run it once on a real or sample job and
   watch the changed step.
5. Log the version in `.claude/plans/foundry-phases.md` (§ Versions shipped) and in the current
   phase's plan.

## Where things are

- **Version control** (branches, versions, commits, PRs, pushing as the personal account, the gate):
  [.claude/rules/version-control.md](./rules/version-control.md).
- **Construction plans:** `.claude/plans/`: the phase roadmap (`foundry-phases.md`) and one plan
  per phase. Kept local (`.git/info/exclude`), because they log real jobs in real repos.
