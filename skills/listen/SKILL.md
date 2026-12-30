---
name: listen
description: Connect a Slack bot to the foundry backlog - walk through making the bot, then start, stop or check the listener. Tagging the bot adds a request to the backlog, and starts it by itself if you turn that on.
argument-hint: "[setup | start | stop | status | auto on | auto off | posting on | posting off | answers on | answers off | watch [off] #channel | decisions names | hello]"
disable-model-invocation: true
---

# /foundry:listen

Read ${CLAUDE_PLUGIN_ROOT}/references/intake/slack.md and ${CLAUDE_PLUGIN_ROOT}/references/intake/chat.md. The script is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/listen_slack.py`.

- `start`, `stop` or `status` in $ARGUMENTS: run it, show what it says, and finish.
- `auto on` or `auto off`: § Starting by itself.
- `posting on` or `posting off`: run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/reviews.py posting on` (or `off`) and show what it says. Before `on`, tell the user what it means, and go on when they agree: every review foundry finishes, asked for in the chat or here, is posted under their GitHub account without them reading it first, approvals included.
- `answers on` or `answers off`: run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/autostart.py answers on` (or `off`) and show what it says. Before `on`, tell the user what it means, and go on when they agree: a question someone of the workspace asks the bot is answered in the thread, from the code, without them reading the answer first.
- `watch`: run `listen_slack.py watch` with what follows it, and show what it says. Before the first channel, tell the user what it means (chat.md § The owner, tagged): a colleague who tags them there gets a review, posted under their account when `posting` is on. Then give the one step in the app's settings that slack.md names.
- `decisions`: run `listen_slack.py decisions` with what follows it (each name in quotes, with `: what they decide` when the user says it), and show what it says. Before it is set, say what it means: when a review or a bug raises something only the product people can decide, the bot asks it in that thread and tags one or two people, without the user reading it first.
- `hello`: step 7 of § Setup.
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
7. Offer an introduction for each new channel. Write a few lines with the user, show them the exact text, and on their yes run `hello` with it on standard input (a quoted heredoc). It is posted where everyone in the channel reads it.
8. Tell the user to invite the bot to a channel (`/invite @<name>`) and tag it once. Then run `status` and `backlog.py list`, and show what arrived.

## Starting by itself
`off`: run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/autostart.py off` and show what it says. What is running goes on.

`on`:
1. Tell the user what it means, from chat.md § Starting by itself: any member of the workspace who tags the bot makes Claude work on this machine, on the user's Claude usage, up to the plan, a bug's report or a finished review. That session is locked: it cannot push, run a project's code, open web pages or read key files (`${CLAUDE_PLUGIN_ROOT}/references/locked.md`). Show the limits (1 at a time, 5 in 24 hours) and ask whether to turn it on, and with which limits.
2. Ask who is told when a job waits, by their name in Slack, and run `listen_slack.py owner "<name>"`.
3. Run `autostart.py on`, with `--at-once` and `--a-day` when they chose other limits. Foundry's page server notices by itself; `status` shows it.
4. If the bot's description in Slack says that a person starts the work, tell the user to change it.
