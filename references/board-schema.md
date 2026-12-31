# Board and job files

## Folders

```
~/.claude/foundry/
  board.json                     summary of every job (the orchestrator writes it, the dashboard reads it)
  backlog.md                     intake queue, changed only through scripts/backlog.py (see intake/backlog.md)
  backlog.lock                   held by the backlog script while it writes
  board.pid                      process ID of the page server, so /foundry:board stop ends only that process
  serve.lock                     held while the page server is started or stopped
  repos.json                     {repo name: path of its main checkout}, written by scripts/repos.py; /foundry:init adds each repo
  answers/<id>.json              what the user answered on a job's page, until it is carried out; <id>-asks.json: what they asked about it.
                                 Written only by scripts/answers.py, and closed to locked sessions
  connections.json               who may ask through the door: for each name the hash of its key and its repos (scripts/connections.py)
  door/<ref>.json, .md           a request that came through the door: whose it is, who asked, what was told; its words, and its pictures in door/<ref>/
  events/<name>.jsonl            what each connection is told, by number, for 30 days; written by scripts/door.py
  sessions.json                  {backlog ref: the Claude session started for it, and whether it started by itself}, written by scripts/starts.py
  metrics.json                   measurements of every agent run, written only by scripts/metrics.py; it keeps runs whose logs are gone
  inbox/                         requests that foundry's own Slack listener took, before 0.25.0: their words in <ref>.md, their pictures in <ref>/.
                                 Nothing is written there any more, nor in told.json, slack-channels.json, listen-slack.* and slack-venv/
  notes.json                     what the user is to be told alone, on the home page until read; written by scripts/autostart.py
  notes-seen.json                when each note was written and whether it was read on the page
  round.lock, serve.log          held during a round of the page server; what went wrong in one, without anyone's words
  rounds.json                    reviews whose next round is to start, written by scripts/reviews.py
  held/<ref>.md                  words from outside the workspace, kept from a request that starts by itself; for the user to read
  locked/<ref>/                  the folder of a locked session, with the settings that lock it, written by scripts/locked.py
  board.lock                     held by the board script while it writes, so two writers never overwrite each other
  parts.lock                     held by scripts/parts.py while it creates or starts parts
  places.lock                    held by scripts/places.py while it gives out building places
  settings.json                  optional: {"building": {"places": 4, "large": 6, "load": 3}}: how many places there are to build in, the
                                 size from which a job takes two, and the load for each core above which nothing
                                 new starts to build (0: never mind); "auto" (what may start by itself, the limits, and "paused"),
                                 "reviews" (post without asking) and "answers" (tell them without asking) are written by
                                 scripts/autostart.py and reviews.py
  local/                         the running local set, its logs and links, written only by scripts/local.py; never served
  ports/<P>                      link naming the <id>-<slug> that holds preview port P (preview.md)
  lessons/<agent>.md             approved agent lessons
  repos/<repo>/plans/            approved plans: <YYYY-MM-DD>-<id>-<slug>.md
  follow.json                    what was last seen of each open pull request, and what was started for it (scripts/follow.py)
  proposals.json                 rules that people proposed through the door, and what became of them (scripts/proposals.py)
  repos/<repo>/pending-rules.md  codebase lessons approved after a PR opened; the next job applies them
  repos/<repo>/pending-lessons.md  lessons proposed by sessions nobody watched (answers.md); /foundry:retro offers them
  worktrees/<id>-<slug>/         builder checkout, removed when the job ends
  jobs/<id>-<slug>/
    job.json  request.md  research.md  spec.md  design.md  mockup.html
    brief-plan.json  brief-design.json  brief-decision.json  brief-comments.json
                                 what the pop-up shows of the plan, the design and the decision, in plain words (§ Briefs)
    pr.md                        review job: the reviewed PR's description, commits and partner PRs
    parts.json  parts/<key>.md   a job with parts: its parts, and each one's spec (parts.md)
    round-N/  build.md  verify.md  review-<kind>.md  rework.md  human-review.md  whole.md
              review-post.json   review job: the review as posted, written by scripts/reviews.py
              not-posted.md      review job: a finished review the author overtook with new commits
    settled.json                 review or bug at work: product questions decided or asked lately for other jobs
    product.json                 review or bug: its product questions, where they were asked, the replies and what was decided,
                                 written by scripts/decisions.py
    decision.md  retro.md  said-later.md   (what people added in the chat once work had started)
```

`<repo>` is the origin remote's repository name, without the owner or `.git`. `<id>` is three digits, one more than the highest id in `board.json`. `<slug>` is kebab-case and at most five words.

## job.json

```json
{
  "id": "007",
  "slug": "notes-search",
  "title": "Notes search",
  "repo": "my-app",
  "repo_path": "/abs/path/to/the/user's/checkout",
  "remote": "owner/name",
  "kind": "feature",
  "name": "Notes search",
  "type": "feature",
  "status": "build",
  "waiting_on": null,
  "wait": null,
  "base": "dev",
  "branch": "feat/3.27.0_notes-search",
  "version": "3.27.0",
  "worktree": "~/.claude/foundry/worktrees/007-notes-search",
  "run_code": null,
  "size": 4,
  "place": null,
  "preview": { "port": 4101, "pid": null, "started": null },
  "pr": { "number": 381, "url": "...", "draft": false },
  "round": 1,
  "rework_rounds": 0,
  "rounds": [{ "n": 1, "builder": "sonnet", "verify": "PASS", "reviews": { "security": "PASS", "code": "CHANGES" } }],
  "skills_used": { "build": ["..."] },
  "tag": [],
  "research": false,
  "source": null,
  "parent": null,
  "children": [],
  "links": [],
  "part": null,
  "needs": [],
  "interventions": [],
  "asked_by": null,
  "taken_over": false,
  "history": [{ "at": "ISO-8601", "status": "intake" }],
  "created": "ISO-8601",
  "updated": "ISO-8601"
}
```

### status (one value; dashboard column in brackets)

`intake` [Intake] → `research` [Spec] → `spec` [Spec] → `design` [Design] → `plan` [Plan, waiting on you] → `build` [Build] → `verify` [Build] → `review` [Review] → `approve` [Approve] → `escalated` [Approve, waiting on you] → `pr` [Human review] → `merge` [Human review, waiting on you] → `deploy-dev` [On dev, waiting on you] → `on-dev` [On dev] → `live` [Live] → `live-awaiting-backmerge` [Live, waiting on you] → `done` [Done] · `abandoned` [Done]

A job with parts goes `plan` → `parts` [Build] → `whole-check` [Review] → `landing` [Human review] → `done`. Any job waits at `queued` [Build] while there is no place to build it (loop.md § Building places). A part starts there and goes from `approve` to `built` [Approve] before `pr` (parts.md § Statuses).

A review job (`type: review`, review-jobs.md) goes `intake` → `spec` → `verify` → `review` → `approve` → `post-review` [Approve, waiting on you] → `posted` [Human review, waiting on the author] → `done`, or to `abandoned` or `escalated` [Approve, waiting on you]. Its `pr` in `job.json` is the reviewed PR, with `head` (the reviewed commit) and `author`, and its `board.json` entry has `pr: "#<n>"` as for any job. `run_code` (null for other jobs) says whether anything runs the PR's code. Each `rounds` entry gets the posted review's `id`.

A feature ends at `on-dev`. `/foundry:release` moves it to `live`, and after its closing retro it becomes `done`. A hotfix goes `merge` → `deploy-prod` → `live-awaiting-backmerge`, and `/foundry:backmerge` moves it to `done`.

`kind` is what the job is, by how it ends: `feature`, `bug`, `upkeep`, `review`, `design` or `question` (skills/new § 1). With the number it makes the job's **code**, such as `F-7`, which people see and type; the number never changes. `type` only says how it runs: from which branch, or as a review. `name` is the short name people see; `title` is the longer one.

`children` lists the jobs that are **parts** of this one, each one pull request in one repo; each has this job as its `parent` and shows on its card. `repo` is `null` for a job with parts, and until the plan has decided it. A part made from a plan also has `part` (its key), `needs` (`[{"part": "<job id>", "for": "build"|"merge"}]`), `session` (the Claude session started for it), `landed` once it is merged and published or on dev (a hotfix: in production), and `took`, the packages whose published version it was rebuilt on. `links` lists related jobs that stand on their own.

`size` is how large the build is, 1 to 10, from the approved plan. `place` is written by `scripts/places.py` alone: `{since, then}` while the job waits for a building place (`then`: the status it goes on from), `{session, at}` while it has one; the board script clears it when the job leaves the build statuses. `session` on any job is the one a script started for it.

`source` is the ref of the backlog line the job came from, or `null` when it was started directly.

`history` has a line for every change of status, and `asked_by` (`{session, at}`) is the session that brought the job to the stop it is at. `taken_over` is true once a session that is not locked wrote to the job: from then on the door tells its state only. The board script writes all three.

`waiting_on` is `"you"`, `"other"` (a human reviewer, CI or another job) or `null`. `wait` is the one-line reason the board shows.

## Briefs

The user reads a job in its pop-up, not in its files. So who writes a file the user decides on writes a brief beside it, last: `brief-plan.json` (spec-writer, for `spec.md`), `brief-design.json` (designer, for `design.md`), `brief-decision.json` (approver, for `decision.md`), `brief-comments.json` (the session that weighed a teammate's comments, drive.md § pr).

```json
{
  "summary": "People can search their notes. A search box sits above the list and finds words anywhere in a note.",
  "notice": ["A search box above the list", "Results while you type"],
  "same": ["The order of the notes"],
  "risk": "Search may be slow with more than 10,000 notes; nobody has tried that yet.",
  "questions": [
    { "q": "Should archived notes be found too?", "why": "They are hidden in the list today, so finding them could surprise.",
      "options": ["No, only what the list shows", "Yes, marked as archived"], "suggested": 0 }
  ]
}
```

- **Write for someone who has not read the plan and may not read code.** Short sentences, everyday words. No file, function or setting names, no abbreviations, no references to other questions or files. Name things as they are called on the screen.
- `summary`: two or three sentences: what is wrong or wanted, and what will be done. `notice`: what people will see differently. `same`: what someone might fear changes and does not. `risk`: what was not tried or could go wrong, or `""`.
- `questions`: only what the user must settle, most important first; everything under `Unknowns:` or `Open choices for the user` that is theirs, none of it left out. Each can be answered without opening the plan. `why` says in one or two sentences what depends on it.
- `options`: two to four, each a full answer. `suggested` is the number of the one the plan is written for, counted from 0. Leave it out only when nothing can be suggested, such as a name only the user knows: any answer to such a question sends the plan back once more. The user can always answer in their own words, so no "other" option.
- A bug's `## Product questions` are not repeated here; the pop-up takes them from there.
- Limits: summary 900 characters, a question 300, `why` 600, an option 300. A file in another shape is left out, and the pop-up then shows the plan's own summary line and `Unknowns:`.

## board.json

```json
{
  "version": 1,
  "updated": "ISO-8601",
  "jobs": [
    {
      "id": "007", "slug": "notes-search", "title": "Notes search", "repo": "my-app",
      "type": "feature", "status": "review", "waiting_on": null, "wait": null, "note": "reviewers, round 2",
      "version": "3.27.0", "pr": "#381", "interventions": 1,
      "rounds": [["P","P","X","P","X"], ["P","P",".","P","."]],
      "files": ["spec.md", "round-1/verify.md", "round-1/review-code.md"],
      "parent": null, "children": [], "updated": "ISO-8601"
    }
  ]
}
```

`rounds` holds chips in this order: verifier, security, code, ux, ui, then compat and data, both present when either ran in any round. `P` means PASS, `X` means CHANGES or FAIL, `.` means still running, and `-` means the reviewer did not run. `files` lists the paths relative to the job folder, which the dashboard opens when you click.

## Writing rules

- `judged` in `job.json` is when the last **approve** began, in seconds. `board.py` sets it; what is decided on the product after it belongs to the next round (`scripts/decisions.py`). `specced` is the same for the last **spec**, for the report of a bug.
- Write through the board script, `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py` (write the expanded path: loop.md). It updates `job.json` first, then rebuilds the job's `board.json` entry from it and the files in the job folder, each written whole under `board.lock`, sets `updated`, and prints the transition line.
  - `board.py new <slug> title="…" repo=… type=… …` creates a job: it takes the next id, makes the job folder, writes `job.json` with every field above at its default, adds the board entry, and prints the folder's path.
  - `board.py set <job folder> status=review waiting_on=null --chip 2 verify=PASS security=running --intervene failed-round "<note>" --note "reviewers, round 2"` changes a job. `--chip N` takes `verify`, `builder` and `id` (a review job's posted review) for the round itself, and a reviewer name for its chip; its group ends at the first other key, so job fields can follow it. Values are read as JSON when they parse (`null`, `2`, `{"number": 381, …}`), otherwise as text; a dotted key sets a nested field (`preview.port=4101`). A status change without `--note` clears the board's note.
  - `board.py label <job folder> kind=bug name="…"` changes what a job is called or linked to, without marking it as updated.
  - `board.py find <text>` prints the folder of the job with that code, number or name; `F-7 api` is the part of F-7 with that key or repo.
  - `board.py sync` rebuilds every entry of `board.json` from the job folders; the page server does it when it starts.
  - Its usage text (`board.py --help`) lists every option.
- Never edit `job.json` or `board.json` by hand or with sed. If the script fails, show its error and stop.
- Parts are created and started only by `scripts/parts.py`, which writes through the board script.
