---
name: board
description: Open the foundry board, a local page showing every job's stage, round chips, interventions and what each job is waiting on. Its Backlog page lists every open request and starts jobs from them.
argument-hint: "[stop]"
disable-model-invocation: true
---

# /foundry:board

The index, the board, the backlog and the metrics page are served on this machine only, on port 48484, by `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/serve.py`.

1. If $ARGUMENTS is `stop`: run `serve.py stop`, print what it says, add that nothing starts by itself, is posted or built from the queue until `/foundry:board` runs again, and finish.
2. Run `serve.py start`, as a plain Bash command. It detaches the server from this session, so never use `run_in_background`: that would take the pages down for every session when this one closes. On macOS it then keeps running, and starts again at login: it is what starts, posts and builds by itself. It replaces a server left by an older version of foundry, leaves any other program on the port alone, and prints the URL. After an update of foundry this is also how the new version takes over. If it fails, show its message and finish; show the user whatever else it says.
3. Run `open <the URL>board` and print the pages: `<the URL>` (the index: every command, and what waits on the user), `<the URL>board`, `<the URL>backlog` and `<the URL>metrics`.

On the backlog page, **Add a request** takes a new one, to start now or to keep for later, and **Pause** holds everything that would start by itself. **Start the job** runs `/foundry:next <ref>` in a background Claude session in that request's repo. Selecting several starts them side by side. A job stops for the user as always, and is answered in its pop-up on the board.
