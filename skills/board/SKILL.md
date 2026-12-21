---
name: board
description: Open the foundry board, a local page showing every job's stage, round chips, interventions and what each job is waiting on. Click a card to read its files.
argument-hint: "[stop]"
disable-model-invocation: true
---

# /foundry:board

1. Copy the page: `cp "${CLAUDE_PLUGIN_ROOT}/dashboard/index.html" ~/.claude/foundry/index.html`. Do this every time so it stays in step with the plugin version.
2. If $ARGUMENTS is `stop`: stop whatever is listening on the board's port, then say it has stopped and finish:
   `pids=$(lsof -ti tcp:4444 -sTCP:LISTEN); if [ -n "$pids" ]; then kill $pids; fi`
   Match the port, never the command text: `pkill -f` also kills any unrelated process whose arguments happen to contain the same words.
3. Check whether it is already serving: `curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:4444/board.json`. If it is not, start the server detached from this session, as a plain Bash command:
   `nohup python3 -m http.server 4444 --bind 127.0.0.1 --directory ~/.claude/foundry >~/.claude/foundry/board.log 2>&1 </dev/null & disown`
   Never start it with `run_in_background`: that makes it this session's task, so closing this session asks to stop it and takes the board down for every other session. Detached, it belongs to no session and runs until `/foundry:board stop` or a restart; the next `/foundry:board` after a restart starts it again.
   It binds to localhost only and serves foundry's home folder, nothing else. Wait a second and check again with the same `curl`; if it still does not answer, show the end of `~/.claude/foundry/board.log` and stop.
4. Run `open http://127.0.0.1:4444/` and print the URL.
