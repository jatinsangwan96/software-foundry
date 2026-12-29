#!/usr/bin/env python3
"""Write foundry's job.json and board.json in one step (board-schema.md § Writing rules).

  board.py new <slug> key=value ...            create a job; prints its folder
  board.py set <job-dir> [key=value ...] [--note TEXT] [--intervene KIND NOTE]
                                               [--chip N NAME=VALUE ...]

A value is read as JSON when it parses (null, 3, true, {"number": 381}), otherwise as text.
A dotted key sets a nested field: pr.number=381, preview.port=4101.
--intervene appends {at, stage, kind, note}; stage is the status before this change.
--chip sets round N's entry: verify=PASS, builder=sonnet, id=<posted review id>, or
  <reviewer>=PASS|CHANGES|running for security, code, ux, ui, compat, data. Its group ends at
  the first argument that is not one of those names, so job fields may follow it.
--note sets the board's one-line note; a status change without --note clears it.

Both files are read and every argument checked before anything is written, so a failed call
changes nothing and can simply be run again. Then job.json is written, and the job's board.json
entry is rebuilt from it and from the files in the job folder: whole-file replaces, under one lock.
"""
import fcntl
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone

REVIEWERS = ["security", "code", "ux", "ui"]
EXTRA = ["compat", "data"]
ROUND_KEYS = ["verify", "builder", "id"]          # stored on the round itself
CHIP_NAMES = set(ROUND_KEYS + REVIEWERS + EXTRA)


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def home():
    return os.path.expanduser(os.environ.get("FOUNDRY_HOME", "~/.claude/foundry"))


def die(msg):
    sys.stderr.write("board.py: " + msg + "\n")
    sys.exit(2)


def read_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        if default is not None:
            return default
        die("missing " + path)
    except ValueError as e:
        die("cannot parse %s: %s" % (path, e))


def write_json(path, data):
    d = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-", suffix=".json")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


class Lock:
    def __init__(self, h):
        os.makedirs(h, exist_ok=True)
        self.f = open(os.path.join(h, "board.lock"), "w")

    def __enter__(self):
        fcntl.flock(self.f, fcntl.LOCK_EX)

    def __exit__(self, *a):
        fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close()


def value(text):
    try:
        return json.loads(text)
    except ValueError:
        return text


def assign(obj, key, val):
    parts = key.split(".")
    for p in parts[:-1]:
        if not isinstance(obj.get(p), dict):
            obj[p] = {}
        obj = obj[p]
    obj[parts[-1]] = val


def pairs(args):
    out = []
    for a in args:
        if "=" not in a:
            die("expected key=value, got " + repr(a))
        k, v = a.split("=", 1)
        out.append((k, value(v)))
    return out


def chip(v):
    if v is None:
        return "."
    s = str(v).upper()
    if s == "PASS":
        return "P"
    if s in ("CHANGES", "FAIL"):
        return "X"
    return "."  # running, GATE PASS, anything not final


def chips(rounds):
    # The board reads chips by position (verifier, security, code, ux, ui, compat, data),
    # so compat and data are both present or both absent.
    extra = any(x in (r.get("reviews") or {}) for r in rounds for x in EXTRA)
    names = REVIEWERS + (EXTRA if extra else [])
    rows = []
    for r in sorted(rounds, key=lambda r: r.get("n", 0)):
        rv = r.get("reviews") or {}
        row = [chip(r["verify"]) if "verify" in r else "-"]
        row += [chip(rv[n]) if n in rv else "-" for n in names]
        rows.append(row)
    return rows


def files(job_dir):
    out = []
    for root, dirs, names in os.walk(job_dir):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for n in names:
            if n.startswith(".") or n == "job.json":
                continue
            out.append(os.path.relpath(os.path.join(root, n), job_dir))

    def key(p):
        m = re.match(r"round-(\d+)/", p)
        return (1, int(m.group(1)), p) if m else (0, 0, p)

    return sorted(out, key=key)


def entry(job, job_dir, note):
    pr = job.get("pr")
    num = pr.get("number") if isinstance(pr, dict) else None
    return {
        "id": job["id"], "slug": job["slug"], "title": job.get("title"), "repo": job.get("repo"),
        "type": job.get("type"), "status": job.get("status"),
        "waiting_on": job.get("waiting_on"), "wait": job.get("wait"), "note": note,
        "version": job.get("version"), "pr": ("#%s" % num) if num else None,
        "interventions": len(job.get("interventions") or []),
        "rounds": chips(job.get("rounds") or []),
        "files": files(job_dir),
        "parent": job.get("parent"), "children": job.get("children") or [],
        "updated": job["updated"],
    }


def load_board(h):
    board = read_json(os.path.join(h, "board.json"), {"version": 1, "jobs": []})
    if not isinstance(board, dict) or not isinstance(board.get("jobs", []), list):
        die("board.json has no jobs list")
    return board


def sync_board(h, board, job, job_dir, note=None, keep_note=True):
    path = os.path.join(h, "board.json")
    jobs = board.setdefault("jobs", [])
    old = next((j for j in jobs if j.get("id") == job["id"]), None)
    if keep_note and note is None and old:
        note = old.get("note")
    new = entry(job, job_dir, note)
    if old:
        jobs[jobs.index(old)] = new
    else:
        jobs.append(new)
    board["updated"] = job["updated"]
    write_json(path, board)


def line(job, old_status):
    s = job.get("status")
    head = "%s %s: " % (job["id"], job.get("title"))
    head += ("%s → %s" % (old_status, s)) if old_status and old_status != s else (s or "")
    if job.get("waiting_on"):
        head += " · waiting on %s: %s" % (job["waiting_on"], job.get("wait") or "")
    return head


def cmd_new(args):
    if not args:
        die("new needs a slug")
    slug, sets = args[0], pairs(args[1:])
    h = home()
    if not re.match(r"^[a-z0-9]+(-[a-z0-9]+)*$", slug):
        die("slug must be kebab-case: " + repr(slug))
    with Lock(h):
        board = load_board(h)
        ids = [int(j["id"]) for j in board["jobs"] if str(j.get("id", "")).isdigit()]
        # Count the job folders too, so a reset board.json never hands out an id again.
        jobs_root = os.path.join(h, "jobs")
        if os.path.isdir(jobs_root):
            ids += [int(n[:3]) for n in os.listdir(jobs_root) if re.match(r"^\d{3}-", n)]
        jid = "%03d" % (max(ids + [0]) + 1)
        job_dir = os.path.join(jobs_root, "%s-%s" % (jid, slug))
        try:
            os.makedirs(job_dir)
        except FileExistsError:
            die("job folder already exists: " + job_dir)
        t = now()
        job = {
            "id": jid, "slug": slug, "title": slug, "repo": None, "repo_path": None, "remote": None,
            "type": "feature", "status": "intake", "waiting_on": None, "wait": None,
            "base": None, "branch": None, "version": None, "worktree": None, "run_code": None,
            "preview": {"port": None, "pid": None, "started": None}, "pr": None,
            "round": 0, "rework_rounds": 0, "rounds": [], "skills_used": {}, "tag": [],
            "research": False, "source": None, "parent": None, "children": [], "interventions": [],
            "created": t, "updated": t,
        }
        for k, v in sets:
            if k in ("id", "slug"):
                die("id and slug are set by new")
            assign(job, k, v)
        write_json(os.path.join(job_dir, "job.json"), job)
        sync_board(h, board, job, job_dir, keep_note=False)
    print(job_dir)
    print(line(job, None))


def cmd_set(args):
    if not args:
        die("set needs a job folder")
    job_dir = os.path.abspath(os.path.expanduser(args[0]))
    h = os.path.dirname(os.path.dirname(job_dir))
    sets, note, note_given, interventions, chip_sets = [], None, False, [], []
    i, rest = 0, args[1:]
    while i < len(rest):
        a = rest[i]
        need = {"--note": 1, "--intervene": 2, "--chip": 1}.get(a, 0)
        if i + need >= len(rest) and need:
            die(a + " needs %d value(s)" % need)
        if a == "--note":
            note, note_given, i = rest[i + 1], True, i + 2
        elif a == "--intervene":
            interventions.append((rest[i + 1], rest[i + 2]))
            i += 3
        elif a == "--chip":
            try:
                n = int(rest[i + 1])
            except ValueError:
                die("--chip needs a round number, got " + repr(rest[i + 1]))
            i += 2
            start = i
            while i < len(rest) and rest[i].split("=", 1)[0] in CHIP_NAMES and "=" in rest[i]:
                chip_sets.append((n,) + pairs([rest[i]])[0])
                i += 1
            if i == start:
                die("--chip %d needs at least one of %s" % (n, ", ".join(sorted(CHIP_NAMES))))
        else:
            sets.append(pairs([a])[0])
            i += 1
    with Lock(h):
        path = os.path.join(job_dir, "job.json")
        job = read_json(path)
        board = load_board(h)  # before any write: a bad board.json leaves job.json untouched
        old = job.get("status")
        for kind, text in interventions:
            job.setdefault("interventions", []).append(
                {"at": now(), "stage": old, "kind": kind, "note": text})
        for k, v in sets:
            if k in ("id", "slug"):
                die("id and slug never change")
            assign(job, k, v)
        rounds = job.setdefault("rounds", [])
        for n, k, v in chip_sets:
            r = next((r for r in rounds if r.get("n") == n), None)
            if r is None:
                r = {"n": n, "reviews": {}}
                rounds.append(r)
            if k in ROUND_KEYS:
                r[k] = v
            else:
                r.setdefault("reviews", {})[k] = v
        job["updated"] = now()
        write_json(path, job)
        moved = job.get("status") != old
        sync_board(h, board, job, job_dir, note=note if note_given else None,
                   keep_note=not (moved or note_given))
    print(line(job, old))


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__.strip())
        return
    cmd = {"new": cmd_new, "set": cmd_set}.get(argv[1])
    if not cmd:
        die("unknown command " + repr(argv[1]))
    cmd(argv[2:])


if __name__ == "__main__":
    main(sys.argv)
