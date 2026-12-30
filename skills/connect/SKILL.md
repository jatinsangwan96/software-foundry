---
name: connect
description: Give a program on this machine a key to ask foundry for work, and choose which repos it opens; list the keys, change their repos or withdraw one.
argument-hint: "[name | list | <name> off]"
disable-model-invocation: true
---

# /foundry:connect

Arguments: $ARGUMENTS. The script is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/door.py` (write the expanded path). What a key can and cannot do is in ${CLAUDE_PLUGIN_ROOT}/references/door.md.

- **Nothing, or `list`:** run `door.py list` and show it. With nothing connected, say what a connection is for in two sentences and ask for a name.
- **`<name> off`:** say what stops (nothing more is taken from it; what it asked for and has not finished opens no repo any more), ask once with AskUserQuestion, then `door.py disconnect <name>`.
- **`<name>`:**
  1. `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/repos.py list` gives the repos. Show them as a numbered list, with those the connection opens now marked, and ask in the chat which ones it may open: the user answers with numbers or names. Never suggest all of them, and never add one the user did not name. Say what it means: whoever can write to that program can have these repos read by Claude and told about, in the program's chats too.
  2. Show the final list once more and ask with AskUserQuestion: **Open these <n> repos** / **Change the list**.
  3. `door.py connect <name> --repos <a>,<b>`. It keeps the key of a connection that exists; `--new-key` makes a new one, and the program then needs it again.
  4. Print what it says. The key is in the Keychain and is never shown: do not read it, print it or put it in a file. Make sure the page server runs (`serve.py start`), since the door is there.
