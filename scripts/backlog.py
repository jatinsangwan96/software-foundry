#!/usr/bin/env python3
"""Read and change foundry's backlog.md safely (references/intake/backlog.md).

  backlog.py add <repo> <text> [--type hotfix|review] [--auto] [--ref REF]
                                 append a request; prints its ref and line. With a --ref already
                                 in the file, changes nothing and prints the line that has it
  backlog.py list [<repo>] [--auto] [--json]
                                 the open requests, each with its ref; takes nothing
  backlog.py take [<ref>|<repo>] claim one request, [ ] -> [~]: the one with that ref, else the
                                 first open one of that repo, else the first open one overall.
                                 Prints it as JSON; exit code 3 when nothing is open
  backlog.py link <ref> <id>     a job was created for it: [~] -> [x], and "→ <id>" is appended
  backlog.py release <ref>       no job was created: [~] -> [ ]
  backlog.py abandon <id>        that job was abandoned: "(abandoned)" is appended to its line

A <text> of "-" is read from standard input: use it for words someone else wrote, so they never
reach a shell command line.

A line is `- [ ] (<repo>) [hotfix|review] [auto] <text> {<ref>}`. A line written by hand needs no
ref: list shows one worked out from its text, and take writes it into the line.
Every change happens under one lock and replaces the file whole. Lines that are not requests
(headings, notes) and lines not being changed are kept byte for byte.
"""
import fcntl
import hashlib
import json
import os
import re
import secrets
import sys
import tempfile

LINE = re.compile(r"^- \[([ xX~])\] \(([^()\n]+)\) (.*?)(\r?\n?)$", re.S)
MARK = re.compile(r"^\[(hotfix|review|auto)\]\s*")
REF = re.compile(r"\s*\{([a-z][a-z0-9-]{2,63})\}(?=\s*(?:→.*)?$)")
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
        return [i for i in (parse(n, line) for n, line in enumerate(self.lines)) if i]

    def find(self, ref):
        """The request with this ref. An open one wins when two hand-written lines are identical."""
        hits = [i for i in self.items() if i["ref"] == ref]
        return next((i for i in hits if i["state"] == "open"), hits[0] if hits else None)


def split(text):
    # Only \n ends a line: str.splitlines would also cut at characters that can sit inside a request.
    return re.findall(r"[^\n]*\n|[^\n]+$", text)


def parse(n, line):
    m = LINE.match(line)
    if not m:
        return None
    state, repo, rest, _ = m.groups()
    item = {"ref": None, "repo": repo, "type": "feature", "auto": False, "text": "", "state": STATES[state], "n": n}
    r = REF.search(rest)
    if r:
        item["ref"] = r.group(1)
        rest = rest[: r.start()] + rest[r.end():]
    else:
        item["ref"] = "h" + hashlib.sha1(("(%s) %s" % (repo, rest)).encode()).hexdigest()[:8]
    while True:
        k = MARK.match(rest)
        if not k:
            break
        if k.group(1) == "auto":
            item["auto"] = True
        else:
            item["type"] = k.group(1)
        rest = rest[k.end():]
    item["text"] = rest.strip()
    return item


def public(item):
    return {k: v for k, v in item.items() if k != "n"}


def mark(b, item, state, ref=False, suffix=""):
    """Change one line's checkbox, and write its ref or a suffix at its end."""
    _, repo, rest, end = LINE.match(b.lines[item["n"]]).groups()
    if ref and not REF.search(rest):
        rest = "%s {%s}" % (rest.rstrip(), item["ref"])
    b.lines[item["n"]] = "- [%s] (%s) %s%s" % (state, repo, rest.rstrip() + suffix if suffix else rest, end)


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


def cmd_add(args):
    pos, opt = options(args, {"--auto"}, {"--type", "--ref"})
    if len(pos) != 2:
        die("add needs a repo and one text (quote it, or pass - to read it from standard input)")
    repo, text = pos
    if not re.match(r"^[^()\s][^()\n]*$", repo):
        die("not a repo name: " + repr(repo))
    if text == "-":
        text = sys.stdin.read()
    text = " ".join(text.split())
    # The words of a request must not set its type, or start it.
    while MARK.match(text):
        text = MARK.sub("", text, count=1)
    if not text:
        die("the request is empty")
    kind = opt.get("--type", "feature")
    if kind not in ("feature", "hotfix", "review"):
        die("--type is hotfix or review (leave it out for a feature)")
    ref = opt.get("--ref") or "b" + secrets.token_hex(4)
    if not REF_ARG.match(ref):
        die("a ref is lower-case letters, digits and dashes, starting with a letter: " + repr(ref))
    with Backlog() as b:
        old = b.find(ref)
        if old:
            print("%s already there (%s): %s" % (ref, old["state"], b.lines[old["n"]].strip()))
            return
        marks = ("" if kind == "feature" else "[%s] " % kind) + ("[auto] " if "--auto" in opt else "")
        line = "- [ ] (%s) %s%s {%s}\n" % (repo, marks, text, ref)
        if b.lines and not b.lines[-1].endswith("\n"):
            b.lines[-1] += "\n"
        b.lines.append(line)
        b.save()
    print("%s added: %s" % (ref, line.strip()))


def cmd_list(args):
    pos, opt = options(args, {"--auto", "--json"}, set())
    if len(pos) > 1:
        die("list takes at most one repo")
    with Backlog() as b:
        items = b.items()
    items = [i for i in items if (not pos or i["repo"] == pos[0]) and ("--auto" not in opt or i["auto"])]
    found = [i for i in items if i["state"] == "open"]
    if "--json" in opt:
        print(json.dumps([public(i) for i in found], indent=2, ensure_ascii=False))
        return
    for i in found:
        kind = "" if i["type"] == "feature" else "[%s] " % i["type"]
        print("%s  (%s) %s%s%s" % (i["ref"], i["repo"], kind, "[auto] " if i["auto"] else "", i["text"]))
    taken = [i["ref"] for i in items if i["state"] == "taken"]
    print("%d open" % len(found) + (", %d taken with no job yet: %s" % (len(taken), ", ".join(taken)) if taken else ""))


def cmd_take(args):
    pos, _ = options(args, set(), set())
    if len(pos) > 1:
        die("take needs one ref or repo, or nothing")
    with Backlog() as b:
        item = b.find(pos[0]) if pos else None
        if item and item["state"] == "taken":
            die("%s is already taken; if no job came of it, run: backlog.py release %s" % (pos[0], pos[0]))
        if item and item["state"] == "done":
            die("%s is already done: %s" % (pos[0], b.lines[item["n"]].strip()))
        if not item:
            item = next((i for i in b.items() if i["state"] == "open" and (not pos or i["repo"] == pos[0])), None)
        if not item:
            die("nothing open" + (" for " + pos[0] if pos else ""), 3)
        mark(b, item, "~", ref=True)
        b.save()
    item["state"] = "taken"
    print(json.dumps(public(item), indent=2, ensure_ascii=False))


def change(ref, wanted, state, suffix=""):
    with Backlog() as b:
        item = b.find(ref)
        if not item:
            die("no request has the ref " + ref)
        if item["state"] != wanted:
            die("%s is %s, not %s" % (ref, item["state"], wanted))
        mark(b, item, state, suffix=suffix)
        b.save()
        print(b.lines[item["n"]].strip())


def cmd_link(args):
    if len(args) != 2 or not re.match(r"^\d{3,}$", args[1]):
        die("link needs a ref and a job id")
    change(args[0], "taken", "x", " → " + args[1])


def cmd_release(args):
    if len(args) != 1:
        die("release needs a ref")
    change(args[0], "taken", " ")


def cmd_abandon(args):
    if len(args) != 1 or not re.match(r"^\d{3,}$", args[0]):
        die("abandon needs a job id")
    with Backlog() as b:
        item = next((i for i in b.items() if i["state"] == "done"
                     and b.lines[i["n"]].rstrip().endswith("→ " + args[0])), None)
        if not item:
            die("no request is linked to job " + args[0])
        mark(b, item, "x", suffix=" (abandoned)")
        b.save()
        print(b.lines[item["n"]].strip())


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__.strip())
        return
    cmd = {"add": cmd_add, "list": cmd_list, "take": cmd_take, "link": cmd_link, "release": cmd_release,
           "abandon": cmd_abandon}.get(argv[1])
    if not cmd:
        die("unknown command " + repr(argv[1]))
    cmd(argv[2:])


if __name__ == "__main__":
    main(sys.argv)
