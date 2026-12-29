# Previews

The preview is the app running from a job's worktree, for the verifier's criteria checks and the
ux and ui reviewers. The orchestrator owns its whole life: it claims the port, starts the server,
waits for it, gives its URL to the agents and stops it. Agents never start or stop a server, so
the reviewers who run in parallel share one preview instead of racing for its port.

`H`, `J` and `<wt>` are as in `drive.md`, and `<job>` is the job's `<id>-<slug>`. Write every path
in a command in full, with `~` expanded. `config.preview` is described in `config-schema.md`. A part
that is built against another uses the local set instead (parts.md § The local set). With
no `config.preview`, every round has no preview (reason: `no preview configured`).

## Port

**With `{port}` in `config.preview.command`**, each job gets its own port, so several jobs can
preview at once. A port is claimed by a link, `H/ports/<P>`, that points at the job holding it.
`ln -s` either creates the link, owner and all, in one step, or fails because it exists, so two
sessions can never both hold one port.

**Claim**, when `preview.port` is null: go through `config.preview.port_range` (default
`4100-4199`) from the lowest port P.

1. `mkdir -p H/ports && ln -s <job> H/ports/<P>`. If it succeeds, go to 3.
2. It failed, so the link exists. Its owner is `readlink H/ports/<P>`. If the owner is this job, go
   to 3. If `H/worktrees/<owner>` does not exist, that job has ended and the claim is stale:
   remove it only if it still names that owner,
   `[ "$(readlink H/ports/<P>)" = "<owner>" ] && rm H/ports/<P>`, then go back to 1 for the same
   P. Otherwise go to the next P.
3. Check that the port is free: `curl -s -o /dev/null --max-time 2 http://localhost:<P>/` exits 7
   (connection refused). If anything answers, another program holds it: release it (below) and go
   to the next P. Otherwise record P in `job.json.preview.port`.

If no port is left, the round has no preview (reason: `no free port in <range>`). The job keeps its
port for every round until its worktree is removed.

**Release** only a claim this job holds, and only with `{port}`:
`[ "$(readlink H/ports/<P>)" = "<job>" ] && rm H/ports/<P>`. Then set `preview.port` to null.

Each port is its own browser origin, so a sign-in kept in cookies or local storage is separate per
port. The user signs in once per port, and the sign-in stays with that port for later jobs. Taking
the lowest free port keeps the set of ports, and so of sign-ins, small.

**Without `{port}`**, the preview has the one port in `config.preview.url`, and only one job can
preview at a time. Nothing is claimed or released; the free check in § Start decides.

Below, `<command>` and `<url>` are `config.preview.command` and `config.preview.url` with `{port}`
replaced by the job's port, and P is the port in `<url>`.

## Is it running

The job's server is running when `job.json.preview.pid` is set and this passes:

```bash
if ps -p <pid> >/dev/null; then [ "$(ps -o pgid= -p <pid> | tr -d ' ')" = "<pid>" ] && [ "$(ps -o lstart= -p <pid> | xargs)" = "<started>" ]; else kill -0 -- -<pid> 2>/dev/null; fi
```

While the leader lives, it must still lead its own group and must have started at the recorded
time, so a pid the system has since given to another process (a terminal's shell also leads its
own group) never passes. When the leader has exited, the group may live on in its children (a
server whose wrapper script died). The system never reuses a pid while a group of that number
exists, so a live group with that number is still the job's.

## Start

Start a fresh server. Verify does this once per round, after the gate.

1. If the job's server is running, stop it (§ Stop). If `preview.pid` is set but it is not
   running, set `preview.pid` and `preview.started` to null.
2. With `{port}` and `preview.port` null, claim a port (§ Port). The claim checks that it is free.
3. Without `{port}`, check that the port is free: `curl -s -o /dev/null --max-time 2
   http://localhost:<P>/` must exit 7. If anything answers, something else holds it (another job's
   preview, the user's own dev server on other code, or another program): do not start. The round
   has no preview (reason: `port <P> is in use`). With `{port}`, run the same check: if the job's
   own port has been taken since, release it and claim again (§ Port).
4. Follow anything the repo's rules say about starting a server (an environment to pick, a sign-in
   to have). Ask the user only when the rules require it.
5. Start it detached, in its own process group, as a plain Bash command. Never use
   `run_in_background`: that ties the server to this session, which then asks to stop it on exit.

   ```bash
   rm -f J/preview.pid && nohup python3 -c 'import os, sys; p = os.path.expanduser; os.chdir(p(sys.argv[1])); os.setsid(); fd = os.open(p(sys.argv[2]), os.O_WRONLY | os.O_CREAT | os.O_TRUNC); os.write(fd, str(os.getpid()).encode()); os.close(fd); os.execvp("sh", ["sh", "-c", sys.argv[3]])' "<wt>" "J/preview.pid" "<command>" >J/round-N/preview.log 2>&1 </dev/null &
   ```

   The launcher writes its own pid to `J/preview.pid` after it has made itself the leader of a new
   group, then becomes the command. That pid leads the group holding the command and every process
   it starts (a package manager script usually starts the real server as a child). Never use the
   shell's `$!` instead: bash gives the pid of a wrapper process, not of the group leader.
6. Record it: wait up to 5 seconds for `J/preview.pid`, then set `preview.pid` from it and
   `preview.started` from `ps -o lstart= -p <pid> | xargs` (`xargs` trims the padding `ps` adds).
   If the file never appears, the launcher failed: the round has no preview (reason:
   `did not start, see round-N/preview.log`).
7. Wait for it: run `curl -s -o /dev/null --max-time 2 <url>` every 2 seconds, for up to 120
   seconds, until it exits 0. A dev server's first start can be slow, so keep the full 120. If it
   never answers, stop it, and the round has no preview (reason:
   `did not start in 120s, see round-N/preview.log`).

## Ensure

Review does this: if the job's server is running and `<url>` answers, use it. Otherwise § Start.
A run that resumes at review in a new session, or after a restart, gets its preview back this way.

## Stop

If the job's server is running (§ Is it running), end its whole group, then wait up to 10 seconds
for it to exit and force it if it has not:

```bash
kill -TERM -- -<pid>; for i in 1 2 3 4 5 6 7 8 9 10; do kill -0 -- -<pid> 2>/dev/null || break; sleep 1; done; kill -0 -- -<pid> 2>/dev/null && kill -KILL -- -<pid>
```

The minus before the pid sends the signal to the whole group. Then set `preview.pid` and
`preview.started` to null.

Stop the preview:

- at the start of verify, before the gate, if one is still running from an interrupted run;
- after a verify FAIL, because no reviewer runs;
- once every reviewer of the round has written its file;
- when the job's worktree is removed. Then also release its port (§ Port).

## What the agents get

The verifier and the ux and ui reviewers get one prompt line (`loop.md` § Agent prompts):
`Preview: <url>`, `Preview: none: <reason>`, or, for the verifier's first step only,
`Preview: after the gate` (`drive.md` § verify). Nobody else gets a preview.
