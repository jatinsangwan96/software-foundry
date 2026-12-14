---
name: board
description: Open the foundry board, a local page showing every job's stage, round chips, interventions and what each job is waiting on. Click a card to read its files.
argument-hint: "[stop]"
disable-model-invocation: true
---

# /foundry:board

1. Copy the page: `cp "${CLAUDE_PLUGIN_ROOT}/dashboard/index.html" ~/.claude/foundry/index.html`. Do this every time so it stays in step with the plugin version.
2. If $ARGUMENTS is `stop`: `pkill -f "http.server 4170"`, then say it has stopped and finish.
3. Check whether it is already serving: `curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:4170/board.json`. If it is not, start the server in the background (run_in_background):
   `python3 -m http.server 4170 --bind 127.0.0.1 --directory ~/.claude/foundry`
   It binds to localhost only and serves foundry's home folder, nothing else.
4. Run `open http://127.0.0.1:4170/` and print the URL.
