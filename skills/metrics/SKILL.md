---
name: metrics
description: Collect foundry's token, cost and context measurements from the session logs and open the metrics page. It shows cost per job by phase and by plugin version, context per agent, and each job's runs and rounds.
argument-hint: ""
disable-model-invocation: true
---

# /foundry:metrics

1. Collect: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/metrics.py`. It reads Claude Code's session logs and the job folders and updates `~/.claude/foundry/metrics.json`, keeping runs whose logs Claude Code has since deleted. Print its one-line summary. If it fails, show its error and finish.
2. Serve the page: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/serve.py start`, as a plain Bash command, never with `run_in_background`. It prints the URL, whether it started the server or found it running. If it fails, show its message and finish.
3. Run `open <the URL>metrics.html` and print it. Never read `metrics.json` into the conversation: the page is where it is read.
