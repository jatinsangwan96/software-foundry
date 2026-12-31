# Intake adapter: backlog

The queue every request passes through. The file is `~/.claude/foundry/backlog.md`:

```
# Backlog
- [ ] (my-app) Search inside notes
- [ ] (my-app) [hotfix] File export retries forever on 403 {ref:b3f9a01c}
- [~] (my-app) [review] https://github.com/acme/my-app/pull/214 {ref:b77d2e40}
- [ ] (any) Let people share a saved search {ref:b44c1d02}
- [x] (my-app) Account menu badge {b1c2d3e4} → 008
```

- One request per line: the repo in parentheses (`any`, or none at all, when the plan should decide which repos it needs), the markers, the request in plain words, its ref in braces.
- `[ ]` is open, `[~]` is taken with no job yet, `[x]` has a job, named after the arrow, or was closed with a reason.
- Markers: `[hotfix]` or `[review]` (a pull request to review); neither means a feature. A request without another marker waits until someone starts it. Two say that it starts by itself, once, as soon as there is room (`scripts/autostart.py`): `[now]` is the user's own word, and runs as an ordinary session; `[auto]` came through the door, starts only while the key it came with stands (`door.md` § What starts by itself) and runs locked. Both keep to the same limits, and a pause holds both. Never write `[now]` for anyone but the user.
- The user may add or edit lines by hand, with no ref. Headings and notes between the lines are theirs.

## Changing it

Foundry changes the file only through `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/backlog.py` (write the expanded path: loop.md), never by editing it, because several sessions may write at once. If the script fails, show its error and stop.

| Operation | Command |
|---|---|
| **add** a request | `backlog.py add <repo\|any> - [--type hotfix\|review] [--now \| --auto] [--ref <ref>]`, with the words on standard input through a quoted heredoc (`<<'REQUEST'`), so the shell never reads them |
| **list** the open ones with their refs, and the taken ones with no job linked | `backlog.py list [<repo>] [--auto] [--json]` |
| **take** one, so no other session starts it | `backlog.py take [--ref <ref> \| --repo <repo>]`: that request, or the first open one of the repo, or the first of all. Prints it as JSON; exit code 3 means no such ref, or none open |
| **link** it to its job | `backlog.py link <ref> <id>` |
| **release** it when no job came of it and it can be tried again | `backlog.py release <ref>`; refused when a job already names the ref as its `source` |
| **close** it when it can never start | `backlog.py close <ref> "<why>"` |
| **abandon**: its job was abandoned | `backlog.py abandon <id>` |

Requests from a chat or another program arrive through the door (`door.md`). Any other source, such as GitHub Issues, adds its requests here with a `--ref` made from the source's own id. Adding the same ref twice changes nothing, so a repeated delivery is harmless.
