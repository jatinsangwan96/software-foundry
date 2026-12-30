# Jobs with parts

A job is a whole piece of work. When it needs more than one pull request, it has **parts**: each is one pull request in one repo, with a job folder, worktree, rounds and session of its own. The job itself plans, tries the parts together and lands them in order; it has no repo, branch or pull request. With a single pull request there are no parts, and nothing here applies except § Which repos.

`H`, `J` and `<wt>` are as in `drive.md`. The scripts are `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/parts.py` and `local.py` beside it (write the expanded path: loop.md). Their usage text lists every option.

## Which repos

- A request may name no repo (`job.json.repo` is null), or turn out to need others than the one it names. The spec-writer decides, from `repos.py list` and each repo's own CLAUDE.md and README, and says in `spec.md` § Parts why each is in, and why one it considered is not.
- One pull request is enough: it writes an ordinary spec with `Repos: <repo>`. If the job has no repo yet, set `repo`, `repo_path`, `remote` and `base` from that repo before the plan stop, then run drive.md's preflight for it.
- Several are needed: it also writes `parts.json` and `parts/<key>.md` (foundry-spec-writer § Parts).
- A `review` job never has parts. A `design` or `question` job has none either: nothing is built.

## Needs

A part says what it needs from another, and what for:

| `for` | Meaning | Effect |
|---|---|---|
| `build` | it cannot be built or tried without the other: it imports a component the other adds | starts when the other is built and reviewed; runs linked to it; merges after it |
| `merge` | it can be built from the contract alone: it calls an endpoint the other adds | both are built at the same time; merges after it |

Prefer `merge`: it lets parts be built side by side. What the parts share (names, types, request and response shapes, events) is written once, in `spec.md` § Contracts, exactly enough to build against. Every part's spec carries it.

## At the plan stop

Before it, run `parts.py check J`. Problems in the plan go back to the spec-writer. What it says cannot run here is shown to the user with the plan: adding `local` to that repo's config first lets it be tried before anything merges. Unknowns are settled here, and a changed contract is written by the spec-writer; a repo that is not set up is the user's to settle (run `/foundry:init` there, or leave that part out).

Ask once, for everything: show each part (repo, what it delivers, version, branch, size, needs), the contracts and the one design. **Approve**: copy `spec.md` into `H/repos/<repo>/plans/` for each repo, run `parts.py create J`, then `parts.py next J`. When it is a plan that changed: a part `create` calls `no longer in the plan` has work in it, so abandon it with the user's yes before `next`; one it calls `changed after it started` goes through § Sending a part back. The status is then `parts`, and this session is done: print each part with its `claude attach` command, or what it waits for (loop.md § Building places). **Change something** works as for any job.

## Statuses

The job: … `plan` → `parts` → `whole-check` → `landing` → `done`, or `escalated`, `abandoned`.
A part: `queued` → `build` → `verify` → `review` → `approve` → `built` → `pr` → `merge` → … as any job, from `pr` on.

**queued** (a part, in its own session) → **build**, as drive.md says. A part that is sent back waits here too, for its next round.

**build to approve** (a part) → as drive.md says, with these differences:
- Before the builder, when the part needs another for `build`: `local.py link <part>`. Run it again before verify, because an install removes the link.
- The preview comes from § The local set when the part has a `build` need. Otherwise it is the ordinary one.
- `## Blocked` because a contract is wrong: set the job (not only the part) back to **plan** with `wait: "A contract must change: <what>"`, `waiting_on: you`. After the user's answer the spec-writer changes the contracts and the parts they touch. `parts.py create J` updates the parts that have not started and names those that have: write the change into each one's `round-N+1/rework.md`, then § Sending a part back.
- After **approve**, a part with no pull request yet goes to **built** instead of **pr**, because no teammate should be asked before the whole works. Run `parts.py next <job>`, which starts what was waiting for it, and, when it was the last, the session that tries everything together. Then stop. A part that already has a pull request goes on to **pr**, as any job.
- **escalated** offers **Rework with my instruction** / **Count it as built** (log `overrule`, set `pr.draft=true`, then **built**; its pull request will open as a draft) / **Abandon this part**.

**parts** (the job) → `parts.py next J --here`. It starts what can start and prints where things are. `all built`: go to **whole-check**. Otherwise print `parts.py state J` and stop.

**whole-check** (the job) → § The whole check. PASS: **landing**.

**landing** (the job) → § Landing.

## Sending a part back

When a part has new work (a contract change, the whole check, a human review), write what is wanted in its `round-N+1/` folder, then:
`board.py set <part> status=build round=<N+1> rework_rounds=0 waiting_on=null wait=null`, `parts.py send <part>`, `parts.py next J --here`.
It runs in its own session, inside its repo, because that is where the repo's rules and skills load. Never build a part from another part's session. When `next` says the part is this session's own, go on with it here. When it says the part goes on in an open session, give the user that `claude attach` command: that session has stopped and needs a word.

## The local set

The parts run together on this machine, each from its worktree, pointed at each other. Nothing is published or deployed for it. How a repo runs is its own business, in its config under `local` (config-schema.md § local); foundry knows no commands, switches or variables of any repo.

- `local.py up <part> --wait 300`: the part and what it needs for `build`. `local.py up J --wait 300`: every part. Give the Bash call its full ten minutes (`timeout: 600000`); on exit code 5 it is still starting, so run the same command again. It prints each part's address, and under `missing` those that could not run, with the reason.
- One set runs at a time. Exit code 4 means it is taken, or that a part this one is built against is being changed: run the command again, up to three times, then go on with `Preview: none: <what it said>`.
- Exit code 1: something did not start. Read the end of the log it names and treat it as a verify FAIL when the part's own code is the cause; otherwise tell the user. Never copy a log into a job file or a message: it may hold secrets.
- `local.py down <the same job>` where preview.md says to stop the preview: after a verify FAIL, after the last reviewer, before the gate, and when the job ends.
- A part that has landed is not run: the others use the shared environment, as they do for everything else outside the job.
- The set may read and write a shared database or storage. No agent runs a migration, a bulk change or a delete from it without the user's yes. If a repo's `local.about` says something must not be tried, it is not.

## The whole check

1. `local.py up J --wait 300`, as in § The local set.
2. Dispatch `foundry:foundry-verifier` for the job (loop.md § Agent prompts) with `Worktree: none (several repos)`, no gate, one `Preview:` line per part (`Preview: <key> <url>`), and every `missing` part with its reason. It checks the criteria in the job's `spec.md` and writes `J/round-N/verify.md`.
3. `local.py down J`.
4. **PASS**: `parts.py checked J`, then **landing**. A criterion marked "on dev only" is not a failure: it is kept for § Landing, step 4.
5. **FAIL**: each failure names the part at fault. Log `failed-round`, write each part's failures into its `round-N+1/whole.md` and send it back (§ Sending a part back), after setting the job to **parts**: `parts.py next` starts nothing while the job is at a stop. After a second FAIL, go to **escalated** and show the user the failures: **Send them back again** / **Go on as it is** (log `overrule`) / **Abandon**.

## Landing

`/foundry:status <job>` does this, in one place. Run `parts.py state J` and take what it says each part may do, in order:

1. **can open its pull request** → drive.md § pr, first entry, for that part, from its `repo_path` and config. Before the push: `local.py unlink <part>` and `local.py clean <part>`; when it reports a local path in a commit, do not push, and send the part back.
2. **Waits for the published …** → nothing, until that part has landed. **Must take the published …** → `local.py unlink <part>`, then write `round-N+1/rework.md` ("Use the published <package> <version> in place of the linked copy. Change only the manifest and the lockfile."), and send it back. In that round, when the diff since the last approved commit touches only the manifest and the lockfile, verify is enough: skip the reviewers and the approver and set it to **built**. Then `parts.py took <part>`, once its manifest names the published version: only after that may its pull request open.
3. **can merge**, with a fresh approval and green checks (git-safety § Merging) → one question for both steps: **Merge and put it on dev** (or, with nothing to publish or deploy, **Merge**) / **Not yet**. Production is never part of this question. After the merge:
   - a package: publish as `config.publish` says, and wait until `config.publish.check` succeeds;
   - a service: `config.deploy.dev`, followed to its end (drive.md § deploy-dev);
   - neither configured: say what the user has to do, and ask when it is done, unless merging alone puts it there.

   A **hotfix** goes to production, so dev does not count: ask only **Merge** / **Not yet**, then ask for its production deploy as a question of its own (drive.md § deploy-prod), and it has landed only once that has succeeded. A part that needs it waits until then.

   Only then `board.py set <part> landed=true`, with the status drive.md gives. If publishing or deploying fails, it has not landed: say so, and nothing that needs it goes on.

   **changed since the whole check** (a teammate asked for something): before merging it, say so and run § The whole check again with the parts that are left, unless the user says it is not needed.
4. **all landed** → list the criteria that could only be tried on dev, with how to try each. With any, ask: **All good** / **Something is wrong** (a new bug job, linked to this one). Then set the job to **done**. Its parts stay on dev until `/foundry:release` in each repo.

## When something goes wrong

- A part is stuck: only the parts that need it wait. The others go on.
- A part is dropped (`/foundry:abandon <job> <key>`): the job goes back to **plan** when another needs it. Nothing already merged is undone without the user.
- A session ended half-way: `/foundry:status <job>` or `<part>` goes on from the job files. Before driving a part, look at the `session` in its `job.json`. When `$CLAUDE_CODE_SESSION_ID` begins with it, that is this session: go on. Otherwise, when `claude agents --json --all` shows it neither done, failed nor stopped, say so and give its `claude attach` command instead.
