#!/usr/bin/env python3
"""Start backlog requests as background Claude sessions, and remember which session has which.

Used by serve.py (the backlog page) and autostart.py (requests that start by themselves), so that both
see the same record and neither starts what the other is starting. It has no command of its own.
"""
import contextlib
import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import backlog  # noqa: E402
import board  # noqa: E402
import connections  # noqa: E402
import locked  # noqa: E402
import repos  # noqa: E402
import sessions as claude_sessions  # noqa: E402
from sessions import launch as launch_session, running  # noqa: E402


STARTING = "It is already starting."


class Sessions:
    """~/.claude/foundry/sessions.json, {ref: {session, at, error, auto, times}}, read and written under one lock,
    because the page server and the user's sessions both use it. auto says it came through the door and is locked, now that it started by itself on the user's word; times is when it
    started by itself before, for a review that has more than one round."""

    def __init__(self):
        self.path = os.path.join(backlog.home(), "sessions.json")
        self.lock = threading.Lock()
        self.seen = ({}, 0)

    @contextlib.contextmanager
    def change(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(os.path.join(os.path.dirname(self.path), "sessions.lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            data = self.get()
            if not data and os.path.exists(self.path) and open(self.path, encoding="utf-8").read().strip() not in ("", "{}"):
                raise RuntimeError("cannot read " + self.path)  # never replaced: it says what was tried
            yield data
            old = time.time() - 30 * 24 * 3600  # one started by itself stays: its line must never start by itself again
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(self.path), prefix=".tmp-", suffix=".json")
            with os.fdopen(fd, "w") as f:
                json.dump({r: s for r, s in data.items() if s["at"] > old or s.get("auto")}, f, indent=2)
            os.replace(tmp, self.path)

    def get(self):
        return {r: s for r, s in repos.read(self.path).items() if isinstance(s, dict) and isinstance(s.get("at"), (int, float))}

    def claim(self, ref, auto=False, now=False, over_waiting=False):
        """Mark a ref as being started. False when it is already, or its session is still running."""
        live = self.live()
        with self.change() as data:
            s = data.get(ref)
            stuck = s and (s.get("auto") or over_waiting) and waiting((live or {}).get(s.get("session")) or {})  # locked, so nobody can answer it: it is done
            if s and not s.get("error") and running(s, live) and not stuck:
                return False
            data[ref] = {"session": None, "at": time.time(), "error": None, "auto": auto, "times": self.before(s), **({"now": True} if now else {})}
            return True

    @staticmethod
    def before(s):
        old = [t for t in (s or {}).get("times") or [] if t > time.time() - 24 * 3600]
        return old + ([s["at"]] if s and (s.get("auto") or s.get("now")) and s.get("session") is not None else [])

    def put(self, ref, session=None, error=None, auto=False, round_=None, now=False):
        with self.change() as data:
            data[ref] = {"session": session, "at": time.time(), "error": error, "auto": auto, "times": (data.get(ref) or {}).get("times") or [], "round": round_, **({"now": True} if now else {})}

    def live(self, ask=False):
        """{session id: its entry} for the background sessions Claude Code knows; None if it cannot say."""
        if not ask and not self.get():
            return {}
        with self.lock:
            known, at = self.seen
            if time.time() - at < 5:
                return known
        known = claude_sessions.live()
        with self.lock:
            self.seen = (known, time.time())
        return known


def waiting(a):
    """Whether a session, as Claude Code lists it, waits for an answer."""
    return a.get("status") == "waiting" or a.get("state") == "blocked"


def jobs():
    """Every job.json, keyed by the backlog ref it came from."""
    found, root = {}, os.path.join(backlog.home(), "jobs")
    for name in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        job = repos.read(os.path.join(root, name, "job.json"))
        if job.get("source"):
            found[job["source"]] = job
    return found


def start(refs, sessions, auto=False, now=False):
    with backlog.Backlog() as b:
        items = {}
        for i in b.items():
            if i["ref"] not in items or i["state"] == "open":
                items[i["ref"]] = i
    known, by_ref = repos.paths(), jobs()

    def one(ref):
        item = items.get(ref)
        if not item:
            return "It is no longer in the backlog."
        if ref in by_ref or item["state"] == "done":
            return "It already has a job."
        if item["state"] == "taken":
            return "A session has already taken it."
        locked_ = auto or bool(connections.of(ref))  # whoever pressed start
        try:
            if not sessions.claim(ref, locked_, now):
                return STARTING
            with backlog.Backlog() as b:
                line = b.find(ref)
                if line and (line["auto"] or line["now"]):  # one try, whoever makes it
                    backlog.mark(b, line, " ", ref=True)  # a ref worked out from the words would change with the marker
                    backlog.spend(b, line)
                    b.save()
        except (OSError, RuntimeError) as e:
            return "It could not be started: %s" % e
        error, session = None, None
        try:
            error, session = launch(ref, item, known, auto)
        except Exception as e:  # a ref must never stay claimed
            error = "It could not be started: %s" % e
        sessions.put(ref, session, error, locked_, now=now)
        return error

    with ThreadPoolExecutor(5) as pool:
        return dict(zip(refs, pool.map(one, refs)))


def again(ref, code, sessions, round_):
    """Start the next round of a review, locked like the first. An error, or None."""
    if connections.allowed(ref) == {}:
        return "Its connection opens no repo any more."
    if not sessions.claim(ref, True):
        return STARTING
    try:
        own, options = locked.prepare(ref)
        error, session = launch_session("/foundry:status " + code, own, options, {"CLAUDE_CODE_TMPDIR": locked.temp(ref)})
    except Exception as e:
        error, session = "It could not be started: %s" % e, None
    sessions.put(ref, session, error, True, round_)
    return error


def make(ref, item, known):
    """The job of a request from the door, made here: its session may see this one folder and no other. (error, its code)."""
    import door
    d, job = next(((d, j) for d, j in board.every_job(backlog.home()) if j.get("source") == ref), (None, None))
    if not job:
        fields, text = door.job_fields(ref, item, known)
        if fields is None:
            return text, None
        p = subprocess.run([sys.executable, os.path.join(HERE, "board.py"), "new", door.slug(item["text"]), *fields, "source=" + ref, "--text"], input=text, capture_output=True, text=True, env=dict(os.environ, FOUNDRY_BY="foundry"))
        if p.returncode:
            return "Its job could not be made: " + p.stderr.strip()[-200:], None
        d = p.stdout.split("\n")[0]
        job = repos.read(os.path.join(d, "job.json"))
        door.furnish(d, ref, item)
    with backlog.Backlog() as b:
        line = b.find(ref)
        if line and line["state"] != "done":
            backlog.mark(b, line, "x", ref=True, suffix=" → " + job["id"])
            b.save()
    return None, board.code(job)


def launch(ref, item, known, auto=False):
    if connections.of(ref):  # whoever starts it: what is asked from outside runs locked, and held to what its key opens
        only = connections.scope(connections.of(ref))
        if item["repo"] and item["repo"] not in only:
            return "Its connection does not open this repo any more.", None
        if not only:
            return "Its connection opens no repo any more.", None
        error, code = make(ref, item, {n: p for n, (p, _) in only.items()})
        if error:
            return error, None
        own, options = locked.prepare(ref)
        error, sid = launch_session("/foundry:status " + code, own, options, {"CLAUDE_CODE_TMPDIR": locked.temp(ref)})
        if sid is None:  # its line is gone from the backlog, so the board says it
            import door
            d, _ = door.job_of(ref)
            subprocess.run([sys.executable, os.path.join(HERE, "board.py"), "set", d, "waiting_on=you", "wait=It could not be started. Go on with /foundry:status " + code], capture_output=True, env=dict(os.environ, FOUNDRY_BY="foundry"))
        return error, sid
    m = re.search(r"github\.com/[\w.-]+/([\w.-]+)/pull/\d+", item["text"]) if item["type"] == "review" else None
    if not item["repo"] and item["type"] == "review":  # it runs in the pull request's own repo
        if not m:
            return "It names no repo. Give the pull request's full address.", None
        item = dict(item, repo=m.group(1))
    if not item["repo"] and not auto:  # the plan decides where it belongs
        return launch_session("/foundry:next " + ref, backlog.home(), claude_sessions.ASKS_NOTHING)
    path = known.get(item["repo"])
    if item["repo"] and not path:
        return "Foundry does not know this repo. Run /foundry:init in it.", None
    if path and not repos.ready(path):
        return "This repo is not set up. Run /foundry:init in it.", None
    if auto:  # nobody watches it, so it is locked, and runs beside the repos instead of in one
        own, options = locked.prepare(ref)
        return launch_session("/foundry:next " + ref, own, options, {"CLAUDE_CODE_TMPDIR": locked.temp(ref)})
    return launch_session("/foundry:next " + ref, path, claude_sessions.ASKS_NOTHING)
