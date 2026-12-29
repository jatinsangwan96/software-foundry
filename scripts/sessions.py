#!/usr/bin/env python3
"""Start Claude sessions in the background, and tell whether one is still running.

Used by serve.py (the backlog page) and parts.py (the parts of a job). It has no command of its own.
"""
import json
import os
import re
import shutil
import subprocess
import time

BLIND = 600    # seconds a session counts as running while its state cannot be read
SETTLE = 30    # seconds a new session gets before it counts as gone
# What a Claude session leaves in the environment of the commands it runs. A job is not its child.
SESSION_ENV = re.compile(r"^(CLAUDECODE|CLAUDE_PID|CLAUDE_EFFORT|CLAUDE_CODE_(CHILD|ENTRYPOINT|EXECPATH|MESSAGING|SESSION|STARTER)\w*)$")


def clean_env():
    return {k: v for k, v in os.environ.items() if not SESSION_ENV.match(k)}


def claude():
    return shutil.which("claude") or os.path.expanduser("~/.local/bin/claude")


def live():
    """{session id: its entry} for the background sessions Claude Code knows; None if it cannot say."""
    try:
        out = subprocess.run([claude(), "agents", "--json", "--all"], capture_output=True, text=True,
                             timeout=15, stdin=subprocess.DEVNULL, env=clean_env())
        return {a["id"]: a for a in json.loads(out.stdout) if isinstance(a, dict) and a.get("id")}
    except (OSError, ValueError, TypeError, subprocess.TimeoutExpired):
        return None


def running(s, known):
    """Whether a recorded session, {session, at}, is still at work or waiting on the user."""
    age = time.time() - s["at"]
    if age < SETTLE:
        return True
    if known is None:
        return age < BLIND
    a = known.get(s["session"])
    return bool(a) and a.get("state") not in ("done", "failed", "stopped")


def launch(prompt, cwd):
    """Start a session in a folder. (error, None) or (None, session id)."""
    try:
        p = subprocess.run([claude(), "--bg", prompt], cwd=cwd, env=clean_env(),
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        return "The claude command was not found.", None
    except subprocess.TimeoutExpired:
        return "Claude did not answer in 60 seconds. It may still start.", None
    m = re.search(r"backgrounded\W+([0-9a-z]{6,})", p.stdout)
    if p.returncode or not m:
        said = (p.stderr or p.stdout).strip().splitlines()
        return "Claude did not start it: " + (said[-1][:200] if said else "no message"), None
    return None, m.group(1)
