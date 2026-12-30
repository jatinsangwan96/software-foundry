# Listener: Slack

`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/listen_slack.py` (write the expanded path: loop.md) connects one Slack bot to the backlog, as `chat.md` says. It holds a single outgoing connection (Slack's Socket Mode), so nothing on this machine can be reached from outside. The bot belongs to the workspace it is made in; foundry only brings the template, `slack-manifest.json`.

**It hears:** its tag in a channel it was invited to and in group messages, direct messages, and the "Send to the backlog" shortcut on any message, also in chats it is not in. Replies in a thread whose first message tagged it, without another tag, unless they tag someone else. In a channel of `watch`, also a person who tags the owner (`chat.md` § The owner, tagged). Never another bot, nor itself. A tag sent while the machine slept is found when it connects again, in channels and in threads younger than three days.

**It can:** read the channels it is in, react, reply, fetch pictures. It has no scope to change or delete anything of anyone else's.

**Replies without a tag** and `watch` need one more setting, because Slack sends a bot only its own tags: in the app's settings, **Event Subscriptions**, **Subscribe to bot events**, add `message.channels` (and `message.groups` for private channels), then save. Slack then sends every message of every channel the bot is in; the listener keeps none but those it takes. The manifest foundry prints has both.

**Tokens** live in the macOS Keychain, typed by the user in their own terminal. Never ask for one in a chat, print one, or put one in a file or on a command line. If a user pastes one, do not use it: tell them to revoke it in the app's settings and make a new one.

| Command | Does |
|---|---|
| `manifest <name>` | prints the app's manifest |
| `setup` | installs Slack's library in `~/.claude/foundry/slack-venv`, at a pinned version |
| `tokens` | asks for the two tokens, in the user's own terminal |
| `owner <name or member ID>` | who gets a direct message when a job that started by itself waits |
| `watch <#channel>`, `watch off <#channel>`, `watch` | the channels where tagging the owner asks for a review; alone, lists them. |
| `decisions <name>[: what they decide]…`, `decisions off`, `decisions` | who can decide on the product. A question that a review or a bug raises is asked in its own thread, and one or two of them, or of the people there, are tagged (review-jobs.md § Product questions). Only someone who is in that channel can be tagged. Questions from before it was set, and those that could not be asked, are only listed; `decisions ask <job code>` asks them |
| `hello`, `hello off` | the words, on standard input, it introduces itself with once in each channel it is added to; never in one shared with another company |
| `start`, `stop` | keeps it running from login on (launchd), or stops it |
| `status` | whether it is connected, what waits, which repo hears which channels |

After an update of foundry, run `start` again: it runs the version it was started from. It runs with the terminal's `CLAUDE_CONFIG_DIR` and proxy settings, but with no key or token from the environment: Claude must be signed in, and the Slack tokens in the Keychain. Sessions it starts are locked (`../locked.md`). The log is `~/.claude/foundry/listen-slack.log`; it holds no words and no tokens.
