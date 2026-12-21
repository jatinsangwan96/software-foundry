# Previews

The preview is the app running from a job's worktree, for the verifier's criteria checks and the
ux and ui reviewers. The orchestrator owns its whole life: it picks the port, starts the server,
waits for it, gives its URL to the agents and stops it. Agents never start or stop a server, so
the reviewers who run in parallel share one preview instead of racing for its port.

`H`, `J` and `<wt>` are as in `drive.md`. `config.preview` is described in `config-schema.md`. With
no `config.preview`, every round has no preview (reason: `no preview configured`).

## Port

**With `{port}` in `config.preview.command`**, each job gets its own port, so several jobs can
preview at once. At the job's first preview, take the lowest port P in `config.preview.port_range`
(default `4100-4199`) that:

1. no other job holds: no `H/jobs/*/job.json` other than this job's, with a status other than
   `done` or `abandoned`, has `preview.port` P;
2. is free: `curl -s -o /dev/null --max-time 2 http://localhost:P/` exits 7 (connection refused).

Record it in `job.json.preview.port`. The job keeps it for every round until its worktree is
removed. If no port is left, the round has no preview (reason: `no free port in <range>`).

Each port is its own browser origin, so a sign-in kept in cookies or local storage is separate per
port. The user signs in once per port, and the sign-in stays with that port for later jobs. Taking
the lowest free port keeps the set of ports, and so of sign-ins, small.

**Without `{port}`**, the preview has the one port in `config.preview.url`, and only one job can
preview at a time. If that URL already answers (the curl above exits anything but 7), something
else runs there: another job's preview, or the user's own dev server on other code. Do not start
a second one; the round has no preview (reason: `<url> is in use`).

Below, `<command>` and `<url>` are `config.preview.command` and `config.preview.url` with `{port}`
replaced by the job's port.

## Start (once per round, before verify)

1. If `job.json.preview.pid` is set, an earlier run was interrupted: stop it first (§ Stop).
2. Follow anything the repo's rules say about starting a server (an environment to pick, a sign-in
   to have). Ask the user only when the rules require it.
3. Start it detached, in its own process group, as a plain Bash command. Never use
   `run_in_background`: that ties the server to this session, which then asks to stop it on exit.

   ```bash
   cd <wt> && nohup python3 -c 'import os, sys; os.setsid(); os.execvp("sh", ["sh", "-c", sys.argv[1]])' "<command>" >J/round-N/preview.log 2>&1 </dev/null & echo "preview pid $!"; disown
   ```

   The printed pid leads the group that holds the command and every process it starts (a package
   manager script usually starts the real server as a child). Record it in `job.json.preview.pid`.
4. Wait for it: run `curl -s -o /dev/null --max-time 2 <url>` every 2 seconds, for up to 120
   seconds, until it exits 0. A dev server's first start can be slow, so keep the full 120. If it
   never answers, stop it, and the round has no preview (reason:
   `did not start in 120s, see round-N/preview.log`).

## Stop

```bash
[ "$(ps -o pgid= -p <pid> | tr -d ' ')" = "<pid>" ] && kill -TERM -- -<pid>
```

The check confirms the pid still leads its own group, so a reused pid is never killed. The minus
before the pid sends the signal to the whole group. Then set `job.json.preview.pid` to null.

Stop the preview:

- after a verify FAIL, because no reviewer runs;
- once every reviewer of the round has written its file;
- before starting a new one, if `preview.pid` is still set;
- when the job's worktree is removed. Then also set `preview.port` to null, which frees the port.

## What the agents get

The verifier and the ux and ui reviewers get one prompt line (`loop.md` § Agent prompts):
`Preview: <url>`, or `Preview: none: <reason>`. Nobody else gets a preview.
