---
name: connect
description: Give a program on this machine, such as a chat bot, a key to ask foundry for work, and choose which repos it opens; list the keys, change or withdraw one, and set what goes out without asking, whether pull requests are followed, and how much starts by itself.
argument-hint: "[name | list | <name> off | posting on|off | answers on|off | following on|off | fixes on|off | limits <at once> <a day>]"
disable-model-invocation: true
---

# /foundry:connect

Arguments: $ARGUMENTS. The script is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/door.py` (write the expanded path). What a key can and cannot do is in ${CLAUDE_PLUGIN_ROOT}/references/door.md.

- **Nothing, or `list`:** run `door.py list` and show it. With nothing connected, say what a connection is for in two sentences and ask for a name.
- **`<name> off`:** say what stops (nothing more is taken from it; what it asked for and has not finished opens no repo any more), ask once with AskUserQuestion, then `door.py disconnect <name>`.
- **`posting on` or `posting off`:** run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/reviews.py posting on` (or `off`) and show what it says. Before `on`, say what it means, and go on when they agree: every review foundry finishes, asked for through a program or here, is posted under their GitHub account without them reading it first, approvals included.
- **`answers on` or `answers off`:** run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/autostart.py answers on` (or `off`) and show what it says. Before `on`, say what it means, and go on when they agree: a question someone asks through a program is answered there, from the code, without them reading the answer first.
- **`following on` or `following off`:** `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/follow.py on` (or `off`). On, as it is unless turned off, foundry looks at the pull requests of open jobs every 20 seconds: an approved one waits at its Merge button, a review goes on when the author pushes or answers. Off, that takes `/foundry:status`.
- **`fixes on` or `fixes off`:** `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/follow.py fixes on` (or `off`). Before `on`, say what it means, and go on when they agree: small changes a teammate asks for on their pull request, and checks that fail there, are fixed, checked, pushed and answered under their name without asking. What changes the plan still comes to them.
- **`limits`:** `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/autostart.py status` shows them. To change them: `autostart.py limits --at-once <n> --a-day <n>`, either or both. They hold for everything that starts by itself, the user's own requests too, and it runs on the user's Claude usage.
- **`<name>`:**
  1. `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/repos.py list` gives the repos. Show them as a numbered list, with those the connection opens now marked, and ask in the chat which ones it may open: the user answers with numbers or names. Never suggest all of them, and never add one the user did not name. Say what it means: whoever can write to that program can have these repos read by Claude and told about, in the program's chats too.
  2. Show the final list once more and ask with AskUserQuestion: **Open these <n> repos** / **Change the list**.
  3. `door.py connect <name> --repos <a>,<b>`. It keeps the key of a connection that exists; `--new-key` makes a new one, and the program then needs it again.
  4. Say that the repos can be changed later on foundry's home page too, under Keys. Print what it says. The key is in the Keychain and is never shown: do not read it, print it or put it in a file. Make sure the page server runs (`serve.py start`), since the door is there.
