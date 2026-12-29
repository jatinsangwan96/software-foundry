---
name: listen
description: Connect a Slack bot to the foundry backlog - walk through making the bot, then start, stop or check the listener. Tagging the bot adds a request to the backlog; nothing starts by itself.
argument-hint: "[setup | start | stop | status]"
disable-model-invocation: true
---

# /foundry:listen

Read ${CLAUDE_PLUGIN_ROOT}/references/intake/slack.md and ${CLAUDE_PLUGIN_ROOT}/references/intake/chat.md. The script is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/listen_slack.py`.

- `start`, `stop` or `status` in $ARGUMENTS: run it, show what it says, and finish.
- Nothing, or `setup`: run `status`. If it is listening, show that and finish. Otherwise go through the steps below, skipping what `status` says is done.

## Setup
1. Ask for the bot's name. Run `manifest "<name>"`, save it as a file in the session's scratchpad, and copy it to the clipboard (`pbcopy < <file>`).
2. Tell the user, as numbered steps, and wait until they say it is done:
   1. Open https://api.slack.com/apps, **Create New App**, **From a manifest**, pick the workspace, paste, create. Some workspaces ask an admin to approve it: then wait for that.
   2. **Basic Information**, **App-Level Tokens**, **Generate**: any name, scope `connections:write`. Keep the page open.
   3. **Install App**, install it to the workspace.
3. Run `setup`.
4. Ask the user to run this in their own terminal, not here, because it asks for the two tokens unseen: `python3 <the expanded path>/listen_slack.py tokens`. Never take a token in the chat.
5. Which repo hears what: for each repo in `repos.py list` the user wants, ask for the names people call it and its channels, and write `intake` into its `<repo_path>/.claude/foundry/config.json` (chat.md § A repo's settings), changing nothing else in the file. This can wait: without it, repos are found by their own names and by pull request addresses.
6. Say what starting does: it runs in the background from login on, replies in Slack as the bot to anyone who tags it, and sends each message that tags it to Claude to be sorted. On the user's yes, `start`.
7. Tell the user to invite the bot to a channel (`/invite @<name>`) and tag it once. Then run `status` and `backlog.py list`, and show what arrived.
