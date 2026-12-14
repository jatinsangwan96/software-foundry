# Intake adapter: backlog

This is the only intake source in phase 1. The file is `~/.claude/foundry/backlog.md`:

```
# Backlog
- [ ] (dashboard-shell) Search inside match transcripts
- [ ] (dashboard-shell) [hotfix] Clip export retries forever on 403
- [x] (dashboard-shell) Account menu badge → 008
```

- One request per line. Repo in parentheses, an optional `[hotfix]`, then the request in plain words.
- `/foundry:next` takes the first unchecked line whose repo matches the current repo. Outside any repo it takes the first unchecked line overall and asks for that repo's path. It starts the request as `/foundry:new` would, then ticks the line and appends `→ <id>`.
- Add a line with `/foundry:new --later <request>`, or by editing the file.
- Other adapters, such as GitHub Issues in phase 4, implement the same three operations: **list** pending requests, **take** one (mark it as in progress), and **link** it to a job id.
