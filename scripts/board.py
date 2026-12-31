#!/usr/bin/env python3
"""Write foundry's job.json and board.json in one step (board-schema.md § Writing rules).

  board.py new <slug> key=value ... [--text]   create a job; prints its folder
  board.py set <job-dir> [key=value ...] [--note TEXT] [--intervene KIND NOTE]
                                               [--chip N NAME=VALUE ...]
  board.py label <job-dir> [kind=...] [name=...] [parent=...] [children=...] [links=...]
                                               say what a job is, without marking it as updated
  board.py find <text>                         print a job's folder, from its code (F-29), its number
                                               or words of its name; "F-29 api" is the part of F-29 with
                                               that key or repo. Exit code 3 lists what matched
  board.py sync                                rebuild every board.json entry from its job.json

A job's code is its kind's letter and its number: F feature, B bug, U upkeep, R review, D design,
Q question. A new job with no kind gets it from its type: hotfix is a bug, review a review.
The name is what people see and type; title stands in when there is none.

--text reads more key=value lines from standard input, each value kept as plain text. Use it for a
name, a title or any words someone else wrote, through a quoted heredoc, so no shell ever reads them.

parent, children and links hold job ids. Setting parent or children updates the other side too.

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
import time
from datetime import datetime, timezone

REVIEWERS = ["security", "code", "ux", "ui"]
EXTRA = ["compat", "data"]
ROUND_KEYS = ["verify", "builder", "id"]          # stored on the round itself
KINDS = {"feature": "F", "bug": "B", "upkeep": "U", "review": "R", "design": "D", "question": "Q"}
LABELS = {"kind", "name", "parent", "children", "links"}
PLACED = ("queued", "build", "verify", "review", "approve")  # the statuses that keep a building place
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


def kind(job):
    return job.get("kind") or {"hotfix": "bug", "review": "review"}.get(job.get("type"), "feature")


def code(job):
    n = str(job.get("id"))
    return "%s-%s" % (KINDS.get(kind(job), "F"), int(n) if n.isdigit() else n)


def name(job):
    return job.get("name") or job.get("title") or job.get("slug") or ""


RELATIONS = ("parent", "children", "links")


def times(job):
    """How often the job came to the status it is at: a plan that was rewritten comes back as another stop."""
    seen = [h for h in job.get("history") or [] if isinstance(h, dict) and h.get("status") == job.get("status")]
    return max(1, len(seen))


def as_id(v):
    return "%03d" % v if isinstance(v, int) and not isinstance(v, bool) else v


def tidy(sets):
    """Ids are text: 120 typed on a command line would otherwise be read as a number."""
    out = []
    for k, v in sets:
        if k == "parent":
            v = as_id(v)
        elif k in RELATIONS and isinstance(v, list):
            v = [as_id(x) for x in v]
        out.append((k, v))
    return out


def check_relations(sets, jid, known):
    for k, v in sets:
        if k not in RELATIONS or (k == "parent" and v is None):
            continue
        ids = [v] if k == "parent" else v
        if not isinstance(ids, list) or not all(isinstance(x, str) for x in ids):
            die('%s is %s' % (k, 'a job id or null' if k == "parent" else 'a list of job ids, such as ["010","012"]'))
        for x in ids:
            if x not in known:
                die("%s names job %s, which does not exist" % (k, x))
            if x == jid:
                die("a job cannot be its own " + k)
        if k == "parent" and known[v][1].get("parent"):
            die("job %s is itself a part; use its parent, %s" % (v, known[v][1]["parent"]))
        if k == "children":
            for x in ids:
                if known[x][1].get("children"):
                    die("job %s has parts of its own" % x)


def relate(h, board, jid, keys):
    """Bring the other side of parent and children in step with this job."""
    jobs = {j.get("id"): (d, j) for d, j in every_job(h)}
    me, changed = jobs[jid][1], set()
    if "children" in keys:
        for i, (_, j) in jobs.items():
            want = jid if i in (me.get("children") or []) else None if j.get("parent") == jid else j.get("parent")
            if j.get("parent") != want:
                j["parent"] = want
                changed.add(i)
    for i, (_, j) in jobs.items():
        kids = [x for x in j.get("children") or [] if x in jobs and jobs[x][1].get("parent") == i]
        kids += sorted(x for x, (_, c) in jobs.items() if c.get("parent") == i and x not in kids)
        if (j.get("children") or []) != kids and (i == me.get("parent") or jid in (j.get("children") or [])):
            j["children"] = kids
            changed.add(i)
    for i in changed:
        write_json(os.path.join(jobs[i][0], "job.json"), jobs[i][1])
        sync_board(h, board, jobs[i][1], jobs[i][0])


def text_fields():
    out = []
    for raw in sys.stdin.read().splitlines():
        if raw.strip():
            k, eq, v = raw.partition("=")
            if not eq or not re.match(r"^[a-z_]+$", k.strip()):
                die("--text expects key=value lines, got " + repr(raw))
            out.append((k.strip(), v.strip()))
    return out


def check_labels(sets):
    for k, v in sets:
        if k == "kind" and v not in KINDS:
            die("kind is one of " + ", ".join(KINDS))
        if k == "name" and not (isinstance(v, str) and v.strip()):
            die("a name needs words")


def check_size(sets):
    for k, v in sets:
        if k == "size" and v is not None and not (isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 10):
            die("size is a whole number from 1 to 10")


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


def all_rounds(job, job_dir):
    """The job's rounds, with any verdict that was never recorded read from the round's own files."""
    rounds = {r.get("n", i + 1): dict(r, reviews=dict(r.get("reviews") or {})) for i, r in enumerate(job.get("rounds") or [])}
    for n in os.listdir(job_dir):
        m = re.match(r"^round-(\d+)$", n)
        if not m or not os.path.isdir(os.path.join(job_dir, n)):
            continue
        r = rounds.setdefault(int(m.group(1)), {"n": int(m.group(1)), "reviews": {}})
        for key in ["verify"] + REVIEWERS + EXTRA:
            at = r if key == "verify" else r["reviews"]
            if key in at:
                continue
            try:
                with open(os.path.join(job_dir, n, ("" if key == "verify" else "review-") + key + ".md"), encoding="utf-8") as f:
                    v = re.match(r"^\W*VERDICT:?\W*(PASS|FAIL|CHANGES)\b", f.readline())
            except (OSError, UnicodeDecodeError):
                continue
            if v:
                at[key] = v.group(1)
    return [rounds[k] for k in sorted(rounds)]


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
        "id": job["id"], "slug": job["slug"], "title": job.get("title"),
        "kind": kind(job), "name": name(job), "links": job.get("links") or [], "repo": job.get("repo"),
        "type": job.get("type"), "status": job.get("status"),
        "waiting_on": job.get("waiting_on"), "wait": job.get("wait"), "note": note,
        "version": job.get("version"), "size": job.get("size"), "pr": ("#%s" % num) if num else None,
        "draft": bool(num and pr.get("draft")),
        "interventions": len(job.get("interventions") or []),
        "rounds": chips(all_rounds(job, job_dir)),
        "files": files(job_dir),
        "parent": job.get("parent"), "children": job.get("children") or [], "part": job.get("part"),
        "updated": job.get("updated"),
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
    board["updated"] = max(board.get("updated") or "", job.get("updated") or "")
    write_json(path, board)


def line(job, old_status):
    s = job.get("status")
    head = "%s %s: " % (code(job), name(job))
    head += ("%s → %s" % (old_status, s)) if old_status and old_status != s else (s or "")
    if job.get("waiting_on"):
        head += " · waiting on %s: %s" % (job["waiting_on"], job.get("wait") or "")
    return head


def cmd_new(args):
    if not args:
        die("new needs a slug")
    more = "--text" in args
    args = [a for a in args if a != "--text"]
    slug, sets = args[0], tidy(pairs(args[1:]) + (text_fields() if more else []))
    h = home()
    if not re.match(r"^[a-z0-9]+(-[a-z0-9]+)*$", slug):
        die("slug must be kebab-case: " + repr(slug))
    check_labels(sets)
    check_size(sets)
    with Lock(h):
        board = load_board(h)
        ids = [int(j["id"]) for j in board.setdefault("jobs", []) if str(j.get("id", "")).isdigit()]
        # Count the job folders too, so a reset board.json never hands out an id again.
        jobs_root = os.path.join(h, "jobs")
        if os.path.isdir(jobs_root):
            ids += [int(n[:3]) for n in os.listdir(jobs_root) if re.match(r"^\d{3}-", n)]
        jid = "%03d" % (max(ids + [0]) + 1)
        job_dir = os.path.join(jobs_root, "%s-%s" % (jid, slug))
        check_relations(sets, jid, {j.get("id"): (d, j) for d, j in every_job(h)} if any(k in RELATIONS for k, _ in sets) else {})
        try:
            os.makedirs(job_dir)
        except FileExistsError:
            die("job folder already exists: " + job_dir)
        t = now()
        job = {
            "id": jid, "slug": slug, "title": slug, "repo": None, "repo_path": None, "remote": None,
            "kind": None, "name": None, "type": "feature", "status": "intake", "waiting_on": None, "wait": None,
            "base": None, "branch": None, "version": None, "worktree": None, "run_code": None,
            "preview": {"port": None, "pid": None, "started": None}, "pr": None,
            "round": 0, "rework_rounds": 0, "rounds": [], "skills_used": {}, "tag": [],
            "research": False, "source": None, "parent": None, "children": [], "links": [], "part": None, "needs": [], "size": None, "place": None, "interventions": [],
            "asked_by": None, "taken_over": not os.environ.get("FOUNDRY_BY"), "history": [], "created": t, "updated": t,
        }
        for k, v in sets:
            if k in ("id", "slug"):
                die("id and slug are set by new")
            assign(job, k, v)
        job["kind"] = kind(job)
        job["history"] = [{"at": t, "status": job["status"]}]
        write_json(os.path.join(job_dir, "job.json"), job)
        sync_board(h, board, job, job_dir, keep_note=False)
        relate(h, board, jid, {k for k, _ in sets if k in ("parent", "children")})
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
    check_labels(sets)
    check_size(sets)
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
        if job.get("status") not in PLACED:
            job["place"] = None  # it is not being built any more, so another job may be (places.py)
        if job.get("status") == "approve" != old:  # what is decided on the product after this, the verdict has not seen
            job["judged"] = time.time()
        if job.get("status") == "spec" != old:  # nor the report of a bug
            job["specced"] = time.time()
        job["updated"] = now()
        if job.get("status") != old:
            job["history"] = (job["history"] if isinstance(job.get("history"), list) else []) + [{"at": job["updated"], "status": job.get("status")}]
        if not os.environ.get("FOUNDRY_BY"):  # neither a locked session nor foundry itself: what is written in it from now on may be the user's own
            job["taken_over"] = True
        if job.get("waiting_on") != "you":
            job["asked_by"] = None
        elif any(k in ("status", "waiting_on") for k, _ in sets):  # which session brought it to this stop (answers.py)
            sid = os.environ.get("CLAUDE_CODE_SESSION_ID")
            job["asked_by"] = {"session": sid, "at": time.time()} if sid else None
        write_json(path, job)
        moved = job.get("status") != old
        sync_board(h, board, job, job_dir, note=note if note_given else None,
                   keep_note=not (moved or note_given))
    print(line(job, old))


def cmd_label(args):
    if len(args) < 2:
        die("label needs a job folder and at least one of " + ", ".join(sorted(LABELS)))
    job_dir = os.path.abspath(os.path.expanduser(args[0]))
    h, sets = os.path.dirname(os.path.dirname(job_dir)), tidy(pairs(args[1:]))
    check_labels(sets)
    for k, _ in sets:
        if k not in LABELS:
            die("label sets only " + ", ".join(sorted(LABELS)))
    with Lock(h):
        path = os.path.join(job_dir, "job.json")
        job, board = read_json(path), load_board(h)
        check_relations(sets, job["id"], {j.get("id"): (d, j) for d, j in every_job(h)})
        for k, v in sets:
            job[k] = v
        if not os.environ.get("FOUNDRY_BY"):
            job["taken_over"] = True
        write_json(path, job)
        sync_board(h, board, job, job_dir)
        relate(h, board, job["id"], {k for k, _ in sets if k in ("parent", "children")})
    print("%s %s" % (code(job), name(job)))


def every_job(h):
    root = os.path.join(h, "jobs")
    for n in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        try:
            with open(os.path.join(root, n, "job.json"), encoding="utf-8") as f:
                job = json.load(f)
        except (FileNotFoundError, NotADirectoryError):
            continue
        except (OSError, ValueError) as e:  # one damaged job must not stop work on the others
            sys.stderr.write("board.py: skipped %s: %s\n" % (n, e))
            continue
        if isinstance(job, dict) and isinstance(job.get("id"), str) and job.get("slug"):
            yield os.path.join(root, n), job


def sync():
    h = home()
    with Lock(h):
        board = load_board(h)
        entries = {j.get("id"): j for j in board.setdefault("jobs", [])}
        for job_dir, job in every_job(h):
            if job.get("id") in entries:
                old = entries[job["id"]]
                new = entry(job, job_dir, old.get("note"))
                old.clear()
                old.update(new)
        board["updated"] = max([board.get("updated") or ""] + [j.get("updated") or "" for j in board["jobs"]]) or None
        write_json(os.path.join(h, "board.json"), board)
    return len(board["jobs"])


def cmd_sync(args):
    print("%d jobs" % sync())


def part_of(text, jobs):
    m = re.match(r"^(?:[a-z]-?)?0*(\d+)[ /]+([\w.-]+)$", text)
    kids = [x for x in jobs if m and x[1].get("parent") == "%03d" % int(m.group(1))]
    kids = [x for x in kids if x[1].get("status") != "abandoned"] or kids
    return [x for x in kids if x[1].get("part") == m.group(2)] or [x for x in kids if str(x[1].get("repo")).lower() == m.group(2)]


def cmd_find(args):
    text = " ".join(args).strip().lower()
    if not text:
        die("find needs a code, a number or words of a name")
    jobs = list(every_job(home()))
    m = re.match(r"^(?:([a-z])-?)?0*(\d+)$", text)
    if m:
        # The number alone decides: a letter from before a job's kind was changed still finds it.
        hits = [x for x in jobs if str(x[1].get("id")).isdigit() and int(x[1]["id"]) == int(m.group(2))]
    elif part_of(text, jobs):
        hits = part_of(text, jobs)
    else:
        exact = [x for x in jobs if text in (name(x[1]).lower(), str(x[1].get("slug")))]
        words = re.findall(r"[a-z0-9]+", text)
        def has(job):
            said = " ".join([name(job), job.get("title") or "", job.get("slug") or ""]).lower()
            return all(w in said for w in words)
        hits = exact or [x for x in jobs if words and has(x[1])]
        going = [x for x in hits if x[1].get("status") not in ("done", "abandoned")]
        hits = going if len(going) == 1 else hits
    if len(hits) == 1:
        print(hits[0][0])
        return
    for _, job in hits:
        print("%s %s (%s, %s)" % (code(job), name(job), job.get("repo"), job.get("status")))
    if not hits:
        sys.stderr.write("board.py: no job matches %r\n" % text)
    sys.exit(3)


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__.strip())
        return
    cmd = {"new": cmd_new, "set": cmd_set, "label": cmd_label, "find": cmd_find, "sync": cmd_sync}.get(argv[1])
    if not cmd:
        die("unknown command " + repr(argv[1]))
    cmd(argv[2:])


if __name__ == "__main__":
    main(sys.argv)
