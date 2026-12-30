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
TAKEN = ("slack", "gh", "product", "h", "b", "p")   # what other refs begin with
REF = re.compile(r"[a-z][a-z0-9-]{2,63}")
KEYCHAIN = "foundry-door"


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


def origin(path):
    """owner/name on GitHub of a checkout, "" when its origin is elsewhere."""
    p = subprocess.run(["git", "-C", path, "remote", "get-url", "origin"], capture_output=True, text=True)
    m = re.search(r"github\.com[:/]([^/:]+/[^/]+?)(?:\.git)?/?$", p.stdout.strip())
    return m.group(1).lower() if p.returncode == 0 and m else ""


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


def connect(name, wanted, new_key=False):
    """Make a connection, or change its repos. (its key, or None when it kept the old one). Raises ValueError."""
    if not NAME.fullmatch(name) or name in TAKEN:
        raise ValueError("a name is 2 to 20 small letters and digits, and not one of " + ", ".join(TAKEN))
    known, opens = repos.paths(), {}
    for r in wanted:
        if r not in known or not repos.ready(known[r]):
            raise ValueError("%s is not set up in foundry; run /foundry:init in it" % r)
        opens[r] = origin(known[r])
        if not opens[r]:
            raise ValueError("%s has no origin on GitHub" % r)
    if not opens:
        raise ValueError("name at least one repo")
    key = None
    with change(home("connections.json")) as data:
        old = data.get(name)
        if new_key or not isinstance(old, dict) or not old.get("key"):
            key = "fk_" + secrets.token_urlsafe(32)
        data[name] = {"key": hashed(key) if key else old["key"], "repos": opens, "since": old["since"] if isinstance(old, dict) and old.get("since") else time.time()}
    return key


def disconnect(name):
    with change(home("connections.json")) as data:
        return data.pop(name, None) is not None


# ---- what came through them ----

def file(ref):
    return home("door", ref + ".json")


def record(ref):
    """{connection, from, told, at} of a request that came through the door, or {}."""
    return repos.read(file(ref)) if isinstance(ref, str) and REF.fullmatch(ref) else {}


def of(ref):
    """The connection a request belongs to, or None. One that was withdrawn still counts: its requests then open nothing."""
    r = record(ref)
    return r.get("connection") if r else None


def allowed(ref):
    """None for a request of the user's own or of a chat's listener, which see every repo; else what its connection opens."""
    name = of(ref)
    return None if name is None else scope(name)
