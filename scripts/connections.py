#!/usr/bin/env python3
"""Who may ask foundry for work from outside, and which repos each of them opens.

A connection is a program on this machine that holds a key (door.py). ~/.claude/foundry/connections.json has, for each
name, the key's hash and its repos, {name: owner/name on GitHub}. What came through a connection is remembered in
door/<ref>.json: whose it is, who asked, and what was told. Everything about such a request is held to the repos its
connection opens now, and a repo counts only while its checkout still has that origin.
"""
import contextlib
import fcntl
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import repos  # noqa: E402

NAME = re.compile(r"[a-z][a-z0-9]{1,19}")
TAKEN = ("slack", "gh", "pr", "follow", "product", "h", "b", "p",   # what other refs begin with
         "list", "posting", "answers", "following", "fixes", "limits", "pause", "resume")   # what /foundry:connect takes for something else
REF = re.compile(r"[a-z][a-z0-9-]{2,63}")
KEYCHAIN = "foundry-door"
GONE = "?"             # never a name


def home(*parts):
    return os.path.join(repos.home(), *parts)


@contextlib.contextmanager
def change(path):
    """A small JSON file, changed under a lock and replaced whole."""
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    with open(path + ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = repos.read(path)
        if not data and os.path.exists(path) and open(path, encoding="utf-8").read().strip() not in ("", "{}"):
            raise RuntimeError("cannot read " + path)
        yield data
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, path)


GITHUB = ("github.com", "ssh.github.com")
SSH = re.compile(r"(?:ssh://(?:[^@/]+@)?([\w.-]+)(?::\d+)?/|(?:[^@/:]+@)?([\w.-]+):(?!//))/?([\w.-]+/[\w.-]+?)(?:\.git)?/?")
WEB = re.compile(r"(?:https?|git)://(?:[^@/]+@)?(?:www\.)?github\.com(?::\d+)?/([\w.-]+/[\w.-]+?)(?:\.git)?/?", re.I)
resolved = {}


def leads_to(host):
    """The machine a name in an ssh address stands for: people with several accounts give GitHub names of their own in ~/.ssh/config."""
    host = host.lower()
    if host in GITHUB or host.startswith("-"):
        return host
    if host not in resolved:
        try:
            p = subprocess.run(["ssh", "-G", host], capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            return ""
        m = re.search(r"^hostname (\S+)$", p.stdout, re.M)
        if p.returncode or not m:
            return ""
        resolved[host] = m.group(1).lower()
    return resolved[host]


def origin(path):
    """owner/name on GitHub of a checkout, "" when its origin is elsewhere."""
    p = subprocess.run(["git", "-C", path, "remote", "get-url", "origin"], capture_output=True, text=True)
    at = p.stdout.strip() if p.returncode == 0 else ""
    m = WEB.fullmatch(at)
    if m:
        return m.group(1).lower()
    m = SSH.fullmatch(at)
    return m.group(3).lower() if m and leads_to(m.group(1) or m.group(2)) in GITHUB else ""


# ---- connections ----

def every():
    return {n: c for n, c in repos.read(home("connections.json")).items() if NAME.fullmatch(n) and isinstance(c, dict) and isinstance(c.get("repos"), dict)}


def hashed(key):
    return hashlib.sha256(key.encode()).hexdigest()


def who(key):
    """The name of the connection a key belongs to, or None."""
    given, found = hashed(key or ""), None
    for n, c in every().items():
        if secrets.compare_digest(given, str(c.get("key"))):
            found = n
    return found


def scope(name):
    """{repo: (its path, owner/name)} that a connection opens now."""
    c, known, out = every().get(name) or {}, repos.paths(), {}
    for repo, remote in (c.get("repos") or {}).items():
        path = known.get(repo)
        if path and isinstance(remote, str) and remote and repos.ready(path) and origin(path) == remote.lower():
            out[repo] = (os.path.realpath(path), remote.lower())
    return out


def ident(name):
    """What tells this connection from an earlier one of the same name, whose requests and events are not its own."""
    return (every().get(name) or {}).get("id")


def origins(wanted):
    """{repo: owner/name} of repos that may be opened, as their checkouts are now. Raises ValueError."""
    known, out = repos.paths(), {}
    for r in wanted:
        if r not in known or not repos.ready(known[r]):
            raise ValueError("%s is not set up in foundry; run /foundry:init in it" % r)
        out[r] = origin(known[r])
        if not out[r]:
            raise ValueError("%s has no origin on GitHub" % r)
    return out


def alter(name, id, add, remove):
    """Open more repos to a connection that exists, or fewer. The others stay as they are, also one that is closed because its
    origin changed: only naming it opens it again. Raises LookupError when the connection is gone, else ValueError."""
    opens = origins(add)
    with change(home("connections.json")) as data:
        old = data.get(name)
        if not isinstance(old, dict) or not id or old.get("id") != id:
            raise LookupError(name)
        left = dict({r: at for r, at in (old.get("repos") or {}).items() if r not in remove}, **opens)
        if not left:
            raise ValueError("leave at least one repo; to take everything away: /foundry:connect %s off" % name)
        data[name] = dict(old, repos=left)


def connect(name, wanted, new_key=False):
    """Make a connection, or change its repos. (its key, or None when it kept the old one). Raises ValueError."""
    if not NAME.fullmatch(name) or name in TAKEN:
        raise ValueError("a name is 2 to 20 small letters and digits, and not one of " + ", ".join(TAKEN))
    opens = origins(wanted)
    if not opens:
        raise ValueError("name at least one repo")
    key = None
    with change(home("connections.json")) as data:
        old = data.get(name)
        if new_key or not isinstance(old, dict) or not old.get("key"):
            key = "fk_" + secrets.token_urlsafe(32)
        data[name] = {"id": old["id"] if isinstance(old, dict) and old.get("id") else secrets.token_hex(6), "key": hashed(key) if key else old["key"], "repos": opens, "since": old["since"] if isinstance(old, dict) and old.get("since") else time.time()}
    return key


def disconnect(name):
    with change(home("connections.json")) as data:
        old = data.pop(name, None)
    if isinstance(old, dict) and re.fullmatch(r"[0-9a-f]{12}", str(old.get("id"))):
        for end in ("", ".lock", ".last"):
            with contextlib.suppress(OSError):
                os.remove(home("events", old["id"] + ".jsonl" + end))
    return old is not None


# ---- what came through them ----

def file(ref):
    return home("door", ref + ".json")


def record(ref):
    """{connection, id, from, told, at, repo} of a request that came through the door, or {}. One that is there and cannot
    be read belongs to nobody, and opens nothing."""
    if not isinstance(ref, str) or not REF.fullmatch(ref):
        return {}
    return repos.read(file(ref)) or ({"connection": GONE} if os.path.lexists(file(ref)) else {})


def of(ref):
    """The connection a request belongs to, None for one that did not come through the door, and GONE when its
    connection was withdrawn: then it opens nothing."""
    r = record(ref)
    if not r:
        return None
    name = r.get("connection")
    return name if isinstance(name, str) and r.get("id") and r["id"] == ident(name) else GONE


def leave(ref):
    """Whether a request may start by itself because its connection stands: the key is the leave."""
    return of(ref) in every()


def allowed(ref):
    """None for a request of the user's own, or one from before 0.25.0 that the Slack listener took, which see every repo; else what its connection opens."""
    name = of(ref)
    return None if name is None else scope(name)
