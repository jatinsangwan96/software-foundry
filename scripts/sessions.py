#!/usr/bin/env python3
"""Start Claude sessions in the background, and tell whether one is still running.

Used by starts.py (requests from the backlog), places.py (jobs that wait to be built) and parts.py (the parts of a job). It has no command of its own.
"""
import json
import os
import re
import shutil
import subprocess
import time

BLIND = 600    # seconds a session counts as running while its state cannot be read
SETTLE = 30    # seconds a new session gets before it counts as gone
# What a Claude session leaves in the environment of the commands it runs. A job is not its child, and never gets the bot's tokens.
SESSION_ENV = re.compile(r"^(FOUNDRY_SLACK_\w+|CLAUDECODE|CLAUDE_PID|CLAUDE_EFFORT|CLAUDE_CODE_(CHILD|ENTRYPOINT|EXECPATH|MESSAGING|SESSION|STARTER)\w*)$")


# For a session that nobody watches and that is not locked: what else needs the user becomes the job's next stop, on the page.
ASKS_NOTHING = ["--append-system-prompt", "Nobody is watching this session: the user answers on foundry's page. Before anything else read %s and follow it; where it "
                "differs from another instruction of foundry, it wins." % os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "references", "answers.md")]


def clean_env():
    return {k: v for k, v in os.environ.items() if not SESSION_ENV.match(k)}


def claude():
    return shutil.which("claude") or os.path.expanduser("~/.local/bin/claude")


def everyone():
    """{session id: its entry} for every session Claude Code knows, the user's own too; None if it cannot say."""
    try:
        out = subprocess.run([claude(), "agents", "--json", "--all"], capture_output=True, text=True,
                             timeout=15, stdin=subprocess.DEVNULL, env=clean_env())
        return {a.get("id") or a["sessionId"]: a for a in json.loads(out.stdout) if isinstance(a, dict) and (a.get("id") or a.get("sessionId"))}
    except (OSError, ValueError, TypeError, subprocess.TimeoutExpired):
        return None


def live():
    """The same for the background sessions, which alone have a short id."""
    known = everyone()
    return None if known is None else {i: a for i, a in known.items() if a.get("id")}


def running(s, known):
    """Whether a recorded session, {session, at}, is still at work or waiting on the user."""
    age = time.time() - s["at"]
    if known is None or not s["session"]:  # no answer, or Claude did not say which session it started
        return age < BLIND
    a = known.get(s["session"])
    return a.get("state") not in ("done", "failed", "stopped") if a else age < SETTLE


def find(sid, known):
    """The entry of a session, from its short or its full id."""
    return next((a for i, a in (known or {}).items() if sid and (i.startswith(sid) or sid.startswith(i) or str(a.get("sessionId")) == sid)), None)


def mine(s):
    """Whether a recorded session is the one this command runs in."""
    return bool(s.get("session")) and os.environ.get("CLAUDE_CODE_SESSION_ID", "").startswith(s["session"])


def stop(sid):
    try:
        return subprocess.run([claude(), "stop", sid], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL, env=clean_env()).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def launch(prompt, cwd, options=(), env=None):
    """Start a session in a folder. (None, its id), or (error, None); the id is "" when it may have started."""
    try:
        p = subprocess.run([claude(), "--bg"] + list(options) + (["--"] if options else []) + [prompt], cwd=cwd, env=dict(clean_env(), **(env or {})),
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        return "The claude command was not found.", None
    except subprocess.TimeoutExpired:
        return "Claude did not answer in 60 seconds. It may still start.", ""
    m = re.search(r"backgrounded\W+([0-9a-z]{6,})", p.stdout)
    if p.returncode or not m:
        said = (p.stderr or p.stdout).strip().splitlines()
        return "Claude did not start it: " + (said[-1][:200] if said else "no message"), None
    return None, m.group(1)
