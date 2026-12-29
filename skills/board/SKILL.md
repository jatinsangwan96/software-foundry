---
name: board
description: Open the foundry board, a local page showing every job's stage, round chips, interventions and what each job is waiting on. Click a card to read its files.
argument-hint: "[stop]"
disable-model-invocation: true
model: sonnet
---

# /foundry:board

The board is served on port 48484. "It is serving" below always means this check passes, which proves the page on the port is foundry's own copy and not another program's:
`curl -s --max-time 2 http://127.0.0.1:48484/index.html | cmp -s - ~/.claude/foundry/index.html`

1. Copy the pages: `cp "${CLAUDE_PLUGIN_ROOT}/dashboard/index.html" "${CLAUDE_PLUGIN_ROOT}/dashboard/metrics.html" ~/.claude/foundry/`. Do this every time so they stay in step with the plugin version. The board links to the metrics page, which `/foundry:metrics` fills.
2. If $ARGUMENTS is `stop`: stop only the server this skill started, by the process ID it saved, never by port or by command text (either can match an unrelated program):
   `pid=$(cat ~/.claude/foundry/board.pid 2>/dev/null); if [ -n "$pid" ] && ps -p "$pid" -o command= | grep -q 'http.server 48484'; then kill "$pid"; fi; rm -f ~/.claude/foundry/board.pid`
   Then run the check. If it no longer serves, say the board has stopped. If it still serves, say it is running but was not started by `/foundry:board`, so it was left alone. Finish.
3. If it is serving, go to step 4. If not, and `curl -s -o /dev/null --max-time 2 http://127.0.0.1:48484/` exits 0 (something answered), another program holds port 48484: say so and finish, without starting or opening anything. Otherwise start the server detached from this session, as a plain Bash command:
   `nohup python3 -m http.server 48484 --bind 127.0.0.1 --directory ~/.claude/foundry >/dev/null 2>&1 </dev/null & echo $! > ~/.claude/foundry/board.pid; disown`
   Never start it with `run_in_background`: that makes it this session's task, so closing this session asks to stop it and takes the board down for every other session. Detached, it belongs to no session and runs until `/foundry:board stop` or a restart; the next `/foundry:board` after a restart starts it again. Its output is discarded, because it logs every request and the open board asks for `board.json` every two seconds.
   It binds to localhost only and serves foundry's home folder, nothing else. Wait a second and run the check again. If it still does not serve, say the board did not start and that port 48484 may be taken (`lsof -nP -iTCP:48484 -sTCP:LISTEN` shows by what), then finish.
4. Run `open http://127.0.0.1:48484/` and print the URL.
