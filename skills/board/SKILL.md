---
name: board
description: Open the foundry board, a local page showing every job's stage, round chips, interventions and what each job is waiting on. Its Backlog page lists every open request and starts jobs from them.
argument-hint: "[stop]"
disable-model-invocation: true
---

# /foundry:board

The index, the board, the backlog and the metrics page are served on this machine only, on port 48484, by `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/serve.py`.

1. If $ARGUMENTS is `stop`: run `serve.py stop`, print what it says, and finish.
2. Run `serve.py start`, as a plain Bash command. It detaches the server from this session, so never use `run_in_background`: that would take the pages down for every session when this one closes. It replaces a server left by an older version of foundry, leaves any other program on the port alone, and prints the URL. If it fails, show its message and finish.
3. Run `open <the URL>board` and print the pages: `<the URL>` (the index: every command, and what waits on the user), `<the URL>board`, `<the URL>backlog` and `<the URL>metrics`.

On the backlog page, **Start the job** runs `/foundry:next <ref>` in a background Claude session in that request's repo. Selecting several starts them side by side. A job stops for the user as always: its card on the board and its row show the `claude attach <session>` command that opens it.
