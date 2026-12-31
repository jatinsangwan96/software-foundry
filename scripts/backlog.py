#!/usr/bin/env python3
"""Read and change foundry's backlog.md safely (references/intake/backlog.md).

  backlog.py add <repo> <text> [--type hotfix|review] [--now | --auto] [--ref REF]
                                 append a request, to start as soon as there is room (--now: the user's
                                 own word; --auto: from the door, in a locked session) or to wait; prints its ref and line. With a --ref already
                                 in the file, changes nothing and prints the line that has it
  backlog.py list [<repo>] [--auto] [--json]
                                 the open requests, each with its ref, and the taken ones that have
                                 no job linked; takes nothing. In JSON, state tells them apart
  backlog.py take [--ref <ref> | --repo <repo>]
                                 claim one request, [ ] -> [~]: that one, or the first open one of
                                 the repo, or the first open one overall. Prints it as JSON; exit
                                 code 3 when there is no such ref or nothing is open
  backlog.py link <ref> <id>     a job was created for it: [~] -> [x], and "→ <id>" is appended
  backlog.py release <ref>       no job was created, and it can be tried again: [~] -> [ ]. Refused
                                 when a job already names this ref as its source
  backlog.py close <ref> <why>   it can never start: [~] -> [x], and "→ closed: <why>" is appended
  backlog.py abandon <id>        that job was abandoned: "(abandoned)" is appended to its line

A <text> of "-" is read from standard input: use it for words someone else wrote, so they never
reach a shell command line.

A line is `- [ ] (<repo>) [hotfix|review] [now|auto] <text> {ref:<ref>}`. "any" as the repo, or no
parentheses at all, means the plan decides which repos it needs; in JSON its repo is null. A line
written by hand needs no ref: list shows one worked out from its text, and take writes it into the line.
Every change happens under one lock and replaces the file whole. Lines that are not requests
(headings, notes) and lines not being changed are kept byte for byte.
"""
import fcntl
import glob
import hashlib
import json
import os
import re
import secrets
import sys
import tempfile

LINE = re.compile(r"^- \[([ xX~])\] (?:\(([^()\n]+)\) )?(.*?)(\r?\n?)$", re.S)
ANY = "any"  # written for a request that names no repo: the plan decides where it belongs
MARK = re.compile(r"^\[(hotfix|review|auto|now)\]\s*")
# The last {ref:...} of the line, with nothing after it but what this script appends.
REF = re.compile(r"^(.*?)\s*\{ref:([a-z][a-z0-9-]{2,63})\}((?: → (?:\d{3,}(?: \(abandoned\))?|closed: [^{}\n]*))?)\s*$", re.S)
REF_ARG = re.compile(r"^[a-z][a-z0-9-]{2,63}$")
STATES = {" ": "open", "~": "taken", "x": "done", "X": "done"}


def die(msg, code=2):
    sys.stderr.write("backlog.py: " + msg + "\n")
    sys.exit(code)


def home():
    return os.path.expanduser(os.environ.get("FOUNDRY_HOME", "~/.claude/foundry"))


class Backlog:
    """The file, locked from open to close. save() is the only write."""

    def __init__(self):
        h = home()
        os.makedirs(h, exist_ok=True)
        self.path = os.path.realpath(os.path.join(h, "backlog.md"))
        self.lock = open(os.path.join(h, "backlog.lock"), "w")

    def __enter__(self):
        fcntl.flock(self.lock, fcntl.LOCK_EX)
        try:
            with open(self.path, encoding="utf-8", newline="") as f:
                self.lines = split(f.read())
        except FileNotFoundError:
            self.lines = ["# Backlog\n"]
        return self

    def __exit__(self, *a):
        fcntl.flock(self.lock, fcntl.LOCK_UN)
        self.lock.close()

    def save(self):
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(self.path), prefix=".tmp-", suffix=".md")
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write("".join(self.lines))
        os.chmod(tmp, os.stat(self.path).st_mode & 0o777 if os.path.exists(self.path) else 0o644)
        os.replace(tmp, self.path)

    def items(self):
        items = [i for i in (parse(n, line) for n, line in enumerate(self.lines)) if i]
        used = {i["ref"] for i in items if i["ref"]}
        for i in items:
            if not i["ref"]:  # identical hand-written lines still get a ref each
                base = "h" + hashlib.sha1(("(%s) %s" % (i["repo"] or ANY, i["raw"])).encode()).hexdigest()[:8]
                ref, k = base, 2
                while ref in used:
                    ref, k = "%s-%d" % (base, k), k + 1
                i["ref"] = ref
                used.add(ref)
        return items

    def find(self, ref, state="open"):
        """The request with this ref; one in the wanted state wins if a line was copied by hand."""
        hits = [i for i in self.items() if i["ref"] == ref]
        return next((i for i in hits if i["state"] == state), hits[0] if hits else None)


def split(text):
    # Only \n ends a line: str.splitlines would also cut at characters that can sit inside a request.
    return re.findall(r"[^\n]*\n|[^\n]+$", text)


def parse(n, line):
    m = LINE.match(line)
    if not m:
        return None
    state, repo, rest, _ = m.groups()
    if not rest.strip():
        return None
    repo = None if repo == ANY else repo
    item = {"ref": None, "repo": repo, "type": "feature", "auto": False, "now": False, "text": "", "state": STATES[state],
            "n": n, "raw": rest, "after": ""}
    r = REF.match(rest)
    if r:
        rest, item["ref"], item["after"] = r.groups()
    while True:
        k = MARK.match(rest)
        if not k:
            break
        if k.group(1) in ("auto", "now"):
            item[k.group(1)] = True
        else:
            item["type"] = k.group(1)
        rest = rest[k.end():]
    item["text"] = rest.strip()
    return item


def public(item):
    return {k: v for k, v in item.items() if k not in ("n", "raw", "after")}


def job_for(ref):
    """The id of a job that names this ref as its source, linked or not."""
    for path in sorted(glob.glob(os.path.join(home(), "jobs", "*", "job.json"))):
        try:
            with open(path, encoding="utf-8") as f:
                job = json.load(f)
        except (OSError, ValueError):
            continue
        if job.get("source") == ref:
            return job.get("id")
    return None


def mark(b, item, state, ref=False, suffix=""):
    """Change one line's checkbox, and write its ref or a suffix at its end."""
    _, repo, rest, end = LINE.match(b.lines[item["n"]]).groups()
    if ref and not REF.match(rest):
        rest = "%s {ref:%s}" % (rest.rstrip(), item["ref"])
    b.lines[item["n"]] = "- [%s] (%s) %s%s" % (state, repo or ANY, rest.rstrip() + suffix if suffix else rest, end)


def spend(b, item):
    """Take the [now] or [auto] marker off a line: someone is trying it now, so it never starts by itself again."""
    while True:
        m = re.match(r"^(- \[.\] (?:\([^()\n]+\) )?(?:\[(?:hotfix|review)\]\s*)*)\[(?:auto|now)\]\s*", b.lines[item["n"]])
        if not m:
            return
        b.lines[item["n"]] = m.group(1) + b.lines[item["n"]][m.end():]


def options(args, flags, valued):
    pos, opt = [], {}
    it = iter(args)
    for a in it:
        if a in flags:
            opt[a] = True
        elif a in valued:
            opt[a] = next(it, None)
            if opt[a] is None:
                die(a + " needs a value")
        elif a.startswith("--"):
            die("unknown option " + a)
        else:
            pos.append(a)
    return pos, opt


def words(text):
    """A request's words on one line. They must not set its type, or start it."""
    text = " ".join(text.split())
    while MARK.match(text):
        text = MARK.sub("", text, count=1)
    return text.strip()


def add(repo, text, kind="feature", start="", ref=None):
    """Append a request: (its ref, its line, the state of the one that had this ref already or None). start is "now", "auto" or ""."""
    text = words(text)
    if not text:
        die("the request is empty")
    ref = ref or "b" + secrets.token_hex(4)
    with Backlog() as b:
        old = b.find(ref)
        if old:
            return ref, b.lines[old["n"]].strip(), old["state"]
        marks = ("" if kind == "feature" else "[%s] " % kind) + ("[%s] " % start if start else "")
        line = "- [ ] (%s) %s%s {ref:%s}\n" % (repo, marks, text, ref)
        if b.lines and not b.lines[-1].endswith("\n"):
            b.lines[-1] += "\n"
        b.lines.append(line)
        b.save()
    return ref, line.strip(), None


def set_auto(ref):
    """A request that was kept for later may start by itself now, in a locked session. Its state, or None."""
    with Backlog() as b:
        item = b.find(ref)
        if item and item["state"] == "open" and not item["auto"]:
            mark(b, item, " ", ref=True)
            m = re.match(r"^(- \[.\] (?:\([^()\n]+\) )?(?:\[(?:hotfix|review)\]\s*)*)", b.lines[item["n"]])
            b.lines[item["n"]] = m.group(1) + "[auto] " + b.lines[item["n"]][m.end():]
            b.save()
        return item and item["state"]


def cmd_add(args):
    pos, opt = options(args, {"--auto", "--now"}, {"--type", "--ref"})
    if len(opt.keys() & {"--auto", "--now"}) == 2:
        die("--now is the user's own word and --auto a program's: give one")
    if len(pos) != 2:
        die("add needs a repo and one text (quote it, or pass - to read it from standard input)")
    repo, text = pos
    if not re.match(r"^[^()\s][^()\n]*$", repo):
        die("not a repo name: " + repr(repo))
    if text == "-":
        text = sys.stdin.read()
    kind = opt.get("--type", "feature")
    if kind not in ("feature", "hotfix", "review"):
        die("--type is hotfix or review (leave it out for a feature)")
    ref = opt.get("--ref")
    if ref is not None and not REF_ARG.match(ref):
        die("a ref is lower-case letters, digits and dashes, starting with a letter: " + repr(ref))
    ref, line, old = add(repo, text, kind, "now" if "--now" in opt else "auto" if "--auto" in opt else "", ref)
    print("%s already there (%s): %s" % (ref, old, line) if old else "%s added: %s" % (ref, line))


def cmd_list(args):
    pos, opt = options(args, {"--auto", "--json"}, set())
    if len(pos) > 1:
        die("list takes at most one repo")
    with Backlog() as b:
        items = b.items()
    items = [i for i in items if (not pos or (i["repo"] or ANY) == pos[0]) and ("--auto" not in opt or i["auto"])]
    found = [i for i in items if i["state"] == "open"]
    taken = [i for i in items if i["state"] == "taken"]
    if "--json" in opt:
        print(json.dumps([public(i) for i in found + taken], indent=2, ensure_ascii=False))
        return
    for i in found:
        kind = "" if i["type"] == "feature" else "[%s] " % i["type"]
        print("%s  (%s) %s%s%s" % (i["ref"], i["repo"] or ANY, kind, "[now] " if i["now"] else "[auto] " if i["auto"] else "", i["text"]))
    print("%d open" % len(found))
    for i in taken:
        job = job_for(i["ref"])
        print("taken: %s (%s) %s, %s" % (i["ref"], i["repo"] or ANY, i["text"],
                                          "job %s was created but not linked" % job if job else "no job"))


def through_the_door(ref):
    """Whether a request belongs to a connection that stands. One whose key was withdrawn is the user's to take up or not."""
    import connections
    return connections.leave(ref)


def cmd_take(args):
    pos, opt = options(args, set(), {"--ref", "--repo"})
    ref, repo = opt.get("--ref"), opt.get("--repo")
    if pos or (ref and repo):
        die("take needs --ref <ref>, or --repo <repo>, or nothing")
    with Backlog() as b:
        if ref:
            item = b.find(ref)
            if not item:
                die("no request has the ref " + ref, 3)
            if through_the_door(ref):
                die("%s came from another program and runs in a locked session: start it on the backlog page" % ref)
            if item["state"] == "taken":
                job = job_for(ref)
                die("%s is already taken; %s" % (ref, "job %s was created from it, so run: backlog.py link %s %s"
                    % (job, ref, job) if job else "if no session is starting it, run: backlog.py release " + ref))
            if item["state"] == "done":
                die("%s is already done: %s" % (ref, b.lines[item["n"]].strip()))
        else:
            item = next((i for i in b.items() if i["state"] == "open" and (not repo or (i["repo"] or ANY) == repo) and not through_the_door(i["ref"])), None)
            if not item:
                die("nothing open" + (" for " + repo if repo else ""), 3)
        mark(b, item, "~", ref=True)
        spend(b, item)
        b.save()
    item["state"] = "taken"
    print(json.dumps(public(item), indent=2, ensure_ascii=False))


def change(ref, state, suffix=""):
    with Backlog() as b:
        item = b.find(ref, "taken")
        if not item:
            die("no request has the ref " + ref)
        if item["state"] != "taken":
            die("%s is %s, not taken" % (ref, item["state"]))
        mark(b, item, state, ref=True, suffix=suffix)
        b.save()
        print(b.lines[item["n"]].strip())


def cmd_link(args):
    if len(args) != 2 or not re.match(r"^\d{3,}$", args[1]):
        die("link needs a ref and a job id")
    change(args[0], "x", " → " + args[1])


def cmd_release(args):
    if len(args) != 1:
        die("release needs a ref")
    job = job_for(args[0])
    if job:
        die("job %s was created from %s, so run: backlog.py link %s %s" % (job, args[0], args[0], job))
    change(args[0], " ")


def cmd_close(args):
    why = " ".join(re.sub(r"[{}]", "", " ".join(args[1:])).split())
    if len(args) != 2 or not why:
        die("close needs a ref and one reason (quote it)")
    change(args[0], "x", " → closed: " + why)


def cmd_abandon(args):
    if len(args) != 1 or not re.match(r"^\d{3,}$", args[0]):
        die("abandon needs a job id")
    with Backlog() as b:
        item = next((i for i in b.items() if i["state"] == "done"
                     and b.lines[i["n"]].rstrip().endswith("→ " + args[0])), None)
        suffix = " (abandoned)"
        if not item:  # the session ended before the job was linked
            item = next((i for i in b.items() if i["state"] == "taken" and job_for(i["ref"]) == args[0]), None)
            suffix = " → " + args[0] + suffix
        if not item:
            die("no request is linked to job " + args[0])
        mark(b, item, "x", suffix=suffix)
        b.save()
        print(b.lines[item["n"]].strip())


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__.strip())
        return
    cmd = {"add": cmd_add, "list": cmd_list, "take": cmd_take, "link": cmd_link, "release": cmd_release,
           "close": cmd_close, "abandon": cmd_abandon}.get(argv[1])
    if not cmd:
        die("unknown command " + repr(argv[1]))
    cmd(argv[2:])


if __name__ == "__main__":
    main(sys.argv)
