---
name: metrics
description: Collect foundry's token, cost and context measurements from the session logs and open the metrics page. It shows cost per job by phase and by plugin version, context per agent, and each job's runs and rounds.
argument-hint: ""
disable-model-invocation: true
model: sonnet
---

# /foundry:metrics

1. Collect: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/metrics.py`. It reads Claude Code's session logs and the job folders and updates `~/.claude/foundry/metrics.json`, keeping runs whose logs Claude Code has since deleted. Print its one-line summary. If it fails, show its error and finish.
2. Copy the page: `cp "${CLAUDE_PLUGIN_ROOT}/dashboard/metrics.html" ~/.claude/foundry/metrics.html`.
3. The page is served by the board's server. Read `${CLAUDE_PLUGIN_ROOT}/skills/board/SKILL.md` and run its steps 1 and 3 (copy the board, and start the server if it is not serving). If step 3 finishes without a server, finish here too.
4. Run `open http://127.0.0.1:48484/metrics.html` and print the URL. Never read `metrics.json` into the conversation: the page is where it is read.
