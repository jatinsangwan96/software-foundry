#!/usr/bin/env python3
"""Where each repo set up for foundry lives on this machine.

  repos.py add <name> <path>   record a repo's main checkout; /foundry:init runs it
  repos.py list                every known repo and its path, one per line, tab-separated

They are kept in ~/.claude/foundry/repos.json. Repos set up before that file existed are found
through the jobs they ran: the newest job that names a path which still exists wins.
"""
import fcntl
import glob
import json
import os
import sys
import tempfile


def home():
    return os.path.expanduser(os.environ.get("FOUNDRY_HOME", "~/.claude/foundry"))


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def paths():
    """{name: path}, recorded repos first, then those known from jobs."""
    found = {}
    for f in sorted(glob.glob(os.path.join(home(), "jobs", "*", "job.json"))):
        job = read(f)
        name, path = job.get("repo"), job.get("repo_path")
        if isinstance(name, str) and isinstance(path, str) and os.path.isdir(os.path.expanduser(path)):
            found[name] = os.path.expanduser(path)
    recorded = read(os.path.join(home(), "repos.json"))
    found.update({n: p for n, p in recorded.items() if isinstance(p, str) and os.path.isdir(p)})
    return found


def ready(path):
    """Whether /foundry:init has run there."""
    return os.path.isfile(os.path.join(path, ".claude", "foundry", "config.json"))


def add(name, path):
    path = os.path.abspath(os.path.expanduser(path))
    if not os.path.isdir(path):
        sys.exit("repos.py: no such folder: " + path)
    h = home()
    os.makedirs(h, exist_ok=True)
    target = os.path.join(h, "repos.json")
    with open(os.path.join(h, "repos.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if os.path.exists(target) and not read(target):
            with open(target, encoding="utf-8") as f:
                if f.read().strip() not in ("", "{}"):
                    sys.exit("repos.py: cannot read " + target)
        data = read(target)
        data[name] = path
        fd, tmp = tempfile.mkstemp(dir=h, prefix=".tmp-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False, sort_keys=True)
            f.write("\n")
        os.replace(tmp, target)
    print("%s\t%s" % (name, path))


def main(argv):
    if len(argv) == 4 and argv[1] == "add":
        add(argv[2], argv[3])
    elif len(argv) == 2 and argv[1] == "list":
        for name, path in sorted(paths().items()):
            print("%s\t%s" % (name, path))
    else:
        print(__doc__.strip())
        sys.exit(0 if len(argv) == 2 and argv[1] in ("-h", "--help") else 2)


if __name__ == "__main__":
    main(sys.argv)
