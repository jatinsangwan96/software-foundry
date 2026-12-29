#!/usr/bin/env python3
"""Run a job whose work spans several pull requests (references/parts.md).

  parts.py check <job>          is the plan's parts.json sound? Prints each problem; exit code 1. When
                                it is, says what cannot be tried on this machine
  parts.py create <job>         make a job for each part of the approved plan. Safe to run again: it
                                adds what is new, and says which parts a changed plan touches
  parts.py next <job> [--here]  start a session for every part that can go on, up to the limit. When
                                all parts are built it starts one for the whole check; with --here
                                it only says so, because this session goes on with the job itself
  parts.py send <part>          this part has new work (a round-N file says what): next starts it
  parts.py took <part>          it was rebuilt on the published version of what it had linked
  parts.py stop <job>           stop the sessions of the job and its parts, but never this one
  parts.py state <job> [--json] each part: where it is, and what it may do or waits for
  parts.py checked <job> [<part>]
                                record that the whole check passed on the parts' commits as they are
                                now; with a part, only for that one

<job> and <part> are job folders. parts.json, written by the spec-writer, is a list of
  {"key": "api", "repo": "my-api", "name": "Search endpoint", "needs": [{"part": "kit", "for": "build"}]}
and parts/<key>.md beside it is that part's own spec. "build": it cannot be built or tried without the
other part. "merge": it can, but must not be merged first. The limit is max_parts in
~/.claude/foundry/settings.json, 3 when absent.
"""
import contextlib
import fcntl
import io
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
import board  # noqa: E402
import repos  # noqa: E402
import sessions  # noqa: E402

KEY = re.compile(r"^[a-z][a-z0-9-]{0,23}$")
BUILT = {"built", "pr", "merge", "deploy-dev", "on-dev", "deploy-prod", "live", "live-awaiting-backmerge", "done"}
AT_WORK = {"queued", "build", "verify", "review", "approve"}
GOING = {"parts", "whole-check", "landing"}  # the job itself; in any other status its parts wait
HEADER = ("Version", "Branch", "UI changes", "Summary")


def die(msg, code=2):
    sys.stderr.write("parts.py: " + msg + "\n")
    sys.exit(code)


def load(job_dir):
    job_dir = os.path.abspath(os.path.expanduser(job_dir))
    return job_dir, board.read_json(os.path.join(job_dir, "job.json"))


def put(job_dir, **fields):
    """Change a job through the board script, the one writer of job.json."""
    with contextlib.redirect_stdout(io.StringIO()):
        board.cmd_set([job_dir] + ["%s=%s" % (k, json.dumps(v)) for k, v in fields.items()])


def children(parent):
    """[(folder, job)] in the order the plan lists them."""
    by = {j["id"]: (d, j) for d, j in board.every_job(board.home())}
    return [by[i] for i in parent.get("children") or [] if i in by and by[i][1].get("part")]


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return ""


def head(spec, name):
    m = re.search(r"^%s:[ \t]*(.+)$" % re.escape(name), spec.split("\n## ")[0], re.M)
    return m.group(1).strip() if m else ""


def section(text, title):
    m = re.search(r"^## %s[^\n]*\n(.*?)(?=^## |\Z)" % re.escape(title), text, re.M | re.S)
    return m.group(1).strip() if m else ""


# ---- the plan ----

def plan(job_dir):
    """(the parts in an order that respects their needs, every problem found)."""
    try:
        parts = json.loads(read(os.path.join(job_dir, "parts.json")) or "null")
    except ValueError as e:
        return [], ["parts.json cannot be parsed: %s" % e]
    if not isinstance(parts, list) or not all(isinstance(p, dict) for p in parts):
        return [], ["parts.json is missing, or is not a list of parts"]
    bad, known = [], repos.paths()
    keys = [p.get("key") for p in parts]
    if len(parts) < 2:
        bad.append("a job with parts has at least two; with one, it is an ordinary job")
    branches = set()
    for p in parts:
        k, repo = p.get("key"), p.get("repo")
        if not isinstance(k, str) or not KEY.match(k):
            bad.append("%r is not a part's key: lower-case letters, digits and dashes, at most 24" % (k,))
            continue
        if keys.count(k) > 1:
            bad.append("%s is there twice" % k)
        if not isinstance(p.get("name"), str) or not p["name"].strip():
            bad.append("%s has no name" % k)
        elif len(p["name"]) > 45:
            bad.append("%s: its name is over 45 characters" % k)
        if repo not in known:
            bad.append("%s: foundry does not know the repo %s. Run /foundry:init in it" % (k, repo))
        elif not repos.ready(known[repo]):
            bad.append("%s: %s is not set up. Run /foundry:init in it" % (k, repo))
        spec = read(os.path.join(job_dir, "parts", k + ".md"))
        if not spec:
            bad.append("%s has no spec at parts/%s.md" % (k, k))
        else:
            gone = [h for h in HEADER if not head(spec, h)] + ([] if section(spec, "Acceptance criteria") else ["Acceptance criteria"])
            if gone:
                bad.append("parts/%s.md lacks %s" % (k, ", ".join(gone)))
            at = (repo, head(spec, "Branch"))
            if at[1] and at in branches:
                bad.append("%s uses the branch %s, which another part of %s has" % (k, at[1], repo))
            branches.add(at)
        needs = p.get("needs") or []
        if not isinstance(needs, list) or not all(isinstance(n, dict) for n in needs):
            bad.append("%s: needs is a list of {part, for}" % k)
            p["needs"] = []
            continue
        for n in needs:
            if n.get("part") not in keys or n.get("part") == k:
                bad.append("%s needs %r, which is not another part" % (k, n.get("part")))
            if n.get("for") not in ("build", "merge"):
                bad.append("%s needs %s for %r; it is build or merge" % (k, n.get("part"), n.get("for")))
    if any(p.get("needs") for p in parts) and not section(read(os.path.join(job_dir, "spec.md")), "Contracts"):
        bad.append("parts need each other, but spec.md has no ## Contracts")
    order, left = [], list(parts)
    while left and not bad:
        free = [p for p in left if all(n["part"] in [o["key"] for o in order] for n in p.get("needs") or [])]
        if not free:
            bad.append("these parts wait for each other in a circle: " + ", ".join(p["key"] for p in left))
            break
        order += free
        left = [p for p in left if p not in free]
    return order, bad


def cmd_check(args):
    job_dir, _ = load(args[0])
    order, bad = plan(job_dir)
    if bad:
        print("\n".join(bad))
        sys.exit(1)
    print("%d parts: %s" % (len(order), ", ".join("%s (%s)" % (p["key"], p["repo"]) for p in order)))
    known = repos.paths()
    for repo in dict.fromkeys(p["repo"] for p in order):
        c = repos.read(os.path.join(known[repo], ".claude", "foundry", "config.json"))
        local = c.get("local") or {}
        if not (local.get("run") or local.get("output") or (c.get("preview") or {}).get("command")):
            print("%s cannot run on this machine (no local or preview in its config): what needs it is tried on dev only" % repo)
        elif local.get("about"):
            print("%s: %s" % (repo, local["about"]))


def git(path, *args):
    p = subprocess.run(["git", "-C", os.path.expanduser(path), *args], capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else ""


def spec_of(job_dir, part, order):
    """The part's own spec, with what it shares with the others."""
    text = read(os.path.join(job_dir, "parts", part["key"] + ".md")).rstrip()
    whole = read(os.path.join(job_dir, "spec.md"))
    needs = {n["part"]: n["for"] for n in part.get("needs") or []}
    rows = ["- %s, in %s: %s%s" % (p["key"], p["repo"], p["name"], {
        "build": " (this part is built and tried against it)", "merge": " (merged before this part)"}.get(needs.get(p["key"]), ""))
        for p in order if p is not part]
    text += "\n\n## The other parts of this job\n" + "\n".join(rows)
    if section(whole, "Contracts"):
        text += "\n\n## Contracts\nAgreed with the other parts. Build exactly to these; if one is wrong, stop (## Blocked).\n\n" + section(whole, "Contracts")
    return text + "\n"


def cmd_create(args):
    job_dir, job = load(args[0])
    order, bad = plan(job_dir)
    if bad:
        die("the plan is not sound:\n" + "\n".join(bad), 1)
    if job.get("part"):
        die("a part cannot have parts of its own")
    with lock():
        have, known, ids = {j["part"]: (d, j) for d, j in children(job) if j["status"] != "abandoned"}, repos.paths(), {}
        for p in order:
            k = p["key"]
            needs = [{"part": ids[n["part"]], "for": n["for"]} for n in p.get("needs") or []]
            spec = spec_of(job_dir, p, order)
            if k in have:
                d, child = have[k]
                branch = head(spec, "Branch").split()[0]
                if child["status"] != "queued" and child.get("branch") and branch != child["branch"]:
                    print("%s %s keeps its branch %s: its work is there" % (board.code(child), k, child["branch"]))
                    spec = re.sub(r"(?m)^Branch:.*$", lambda m: "Branch: " + child["branch"], spec, count=1)
                if child.get("dropped"):
                    put(d, dropped=None)
                ids[k] = child["id"]
                if child.get("needs") != needs:
                    put(d, needs=needs)
                was = read(os.path.join(d, "spec.md"))
                if was == spec or child.get("landed"):
                    continue
                # which parts it stands beside is worth knowing, but is no work for it
                own = lambda t: re.sub(r"(?ms)^## The other parts of this job\n.*?(?=^## |\Z)", "", t).strip()
                if child["status"] != "queued" and own(was) != own(spec):
                    print("changed after it started: %s %s, %s" % (board.code(child), k, d))
            else:
                path = known[p["repo"]]
                config = repos.read(os.path.join(path, ".claude", "foundry", "config.json"))
                kind = job.get("type") if job.get("type") == "hotfix" else "feature"
                base = (config.get("base") or {}).get(kind) or git(path, "rev-parse", "--abbrev-ref", "origin/HEAD").partition("/")[2] or "main"
                remote = re.search(r"[:/]([^/:]+/[^/]+?)(?:\.git)?/?$", git(path, "remote", "get-url", "origin"))
                fields = {"title": p["name"], "name": p["name"], "kind": board.kind(job), "type": kind, "repo": p["repo"], "repo_path": path,
                          "remote": remote.group(1) if remote else None, "base": base, "part": k, "needs": needs, "tag": job.get("tag") or [],
                          "parent": job["id"], "status": "queued"}
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    board.cmd_new(["%s-%s" % (job["slug"], k)] + ["%s=%s" % (a, json.dumps(b)) for a, b in fields.items()])
                d = out.getvalue().split("\n")[0]
                ids[k] = os.path.basename(d).split("-")[0]
                print("%s %s in %s: %s" % (board.code(load(d)[1]), k, p["repo"], d))
            version = head(spec, "Version").split()[0]
            write(os.path.join(d, "spec.md"), spec)
            write(os.path.join(d, "request.md"), read(os.path.join(job_dir, "request.md")))
            if head(spec, "UI changes").lower().startswith("yes"):
                for f in ("design.md", "mockup.html"):
                    if read(os.path.join(job_dir, f)):
                        write(os.path.join(d, f), read(os.path.join(job_dir, f)))
            put(d, branch=head(spec, "Branch").split()[0], version=None if version == "none" else version)
        for k, (d, child) in have.items():
            if k in ids:
                continue
            if child["status"] == "queued" and not child.get("worktree"):
                put(d, status="abandoned", wait=None)
                print("dropped before it started: %s %s" % (board.code(child), k))
            else:
                put(d, dropped=True, start=None)
                print("no longer in the plan, abandon it: %s %s, %s" % (board.code(child), k, d))
        put(job_dir, status="parts", waiting_on=None, wait=None, repo=None, repo_path=None, remote=None, base=None)


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


# ---- where each part is ----

def linked(child, need):
    """Whether this part uses the other as a package, so it must wait for the published version."""
    path = os.path.expanduser(child.get("repo_path") or "")
    local = repos.read(os.path.join(path, ".claude", "foundry", "config.json")).get("local") or {}
    use = (local.get("uses") or {}).get(need.get("repo")) or {}
    return bool(use.get("link"))


def rows(parent):
    kids = children(parent)
    by = {j["id"]: j for _, j in kids}
    checked, out = parent.get("checked") or {}, []
    for d, j in kids:
        needs = [(by[n["part"]], n["for"]) for n in j.get("needs") or [] if n["part"] in by]
        dropped = [n for n, _ in needs if n["status"] == "abandoned" or n.get("dropped")]
        unbuilt = [n for n, f in needs if f == "build" and n["status"] not in BUILT and n not in dropped]
        unlanded = [n for n, _ in needs if not n.get("landed") and n not in dropped]
        packages = [n for n in unlanded if linked(j, n)]
        take = [n for n, _ in needs if n.get("landed") and linked(j, n) and n["id"] not in (j.get("took") or [])]
        now = git(j["worktree"], "rev-parse", "HEAD") if j.get("worktree") else ""
        r = {"dir": d, "id": j["id"], "code": board.code(j), "part": j["part"], "repo": j["repo"], "name": board.name(j), "status": j["status"],
             "landed": bool(j.get("landed")), "session": j.get("session"), "dropped": bool(j.get("dropped")),
             "start": parent.get("status") in GOING and not dropped and not j.get("dropped") and (j["status"] == "queued" and not unbuilt or bool(j.get("start")) and j["status"] in AT_WORK),
             "pull_request": not dropped and not j.get("dropped") and j["status"] == "built" and not packages and not take,
             "take": j["status"] == "built" and not packages and bool(take),
             "merge": not dropped and j["status"] in ("pr", "merge") and not unlanded,
             "changed": bool(now and checked.get(j["id"]) and checked[j["id"]] != now),
             "waits": ""}
        said = lambda what, ns: "%s %s" % (what, ", ".join(board.name(n) for n in ns))
        if dropped and j["status"] not in ("done", "abandoned"):
            r["waits"] = said("Needs a new plan, without", dropped)
        elif j["status"] == "queued" and unbuilt:
            r["waits"] = said("Starts after", unbuilt)
        elif j["status"] == "built" and packages:
            r["waits"] = said("Waits for the published", packages)
        elif r["take"]:
            r["waits"] = said("Must take the published", take)
        elif j["status"] in ("built", "pr", "merge") and unlanded:
            r["waits"] = said("Merges after", unlanded)
        out.append(r)
    return out


def cmd_state(args):
    more = [a for a in args if a != "--json"]
    _, parent = load(more[0])
    rs = rows(parent)
    if "--json" in args:
        print(json.dumps(rs, indent=2, ensure_ascii=False))
        return
    for r in rs:
        may = [w for w, k in (("can start", "start"), ("can open its pull request", "pull_request"), ("can merge", "merge")) if r[k]]
        if r["dropped"]:
            may.append("no longer in the plan")
        if r["changed"]:
            may.append("changed since the whole check")
        print("%s %s (%s): %s%s" % (r["code"], r["part"], r["repo"], "landed" if r["landed"] else r["status"], "".join(", " + m for m in may) + (". " + r["waits"] if r["waits"] else "")))
    print(whole(parent, rs))


def whole(parent, rs):
    going = [r for r in rs if r["status"] != "abandoned" and not r["dropped"]]
    if not going:
        return "no parts"
    if all(r["landed"] for r in going):
        return "all landed"
    if all(r["status"] in BUILT for r in going):
        return "all built"
    return "%d of %d built" % (sum(r["status"] in BUILT for r in going), len(going))


# ---- sessions ----

@contextlib.contextmanager
def lock():
    os.makedirs(board.home(), exist_ok=True)
    with open(os.path.join(board.home(), "parts.lock"), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def limit():
    n = repos.read(os.path.join(board.home(), "settings.json")).get("max_parts")
    return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else 3


def busy(job, known):
    s = job.get("session")
    return isinstance(s, dict) and sessions.running(s, known)


def go(job_dir, job, cwd):
    error, sid = sessions.launch("/foundry:status " + board.code(job), cwd)
    if error:
        print("%s did not start. %s" % (board.code(job), error))
        if sid is not None:  # it may be starting: do not start a second one over it
            put(job_dir, session={"session": "", "at": time.time()})
        return False
    put(job_dir, session={"session": sid, "at": time.time()}, start=None)
    print("%s started: claude attach %s" % (board.code(job), sid))
    return True


def cmd_next(args):
    here = "--here" in args
    job_dir, _ = load([a for a in args if a != "--here"][0])
    failed = False
    with lock():
        parent = load(job_dir)[1]
        kids, known, rs = {j["id"]: (d, j) for d, j in children(parent)}, sessions.live(), rows(parent)
        # Every job's parts share the limit: it is about what this machine can carry.
        slots = limit() - sum(1 for _, j in board.every_job(board.home()) if j.get("part") and j.get("status") in AT_WORK and busy(j, known))
        for r in rs:
            d, j = kids[r["id"]]
            wait, held = r["waits"] or None, r["start"] and busy(j, known)
            if held and sessions.mine(j["session"]):
                print("%s is this session's own: go on with it here" % r["code"])
                put(d, start=None)
            elif held:
                wait = "Goes on in its open session: claude attach " + j["session"]["session"] if j["session"]["session"] else "Its session may still be starting"
                print("%s: %s" % (r["code"], wait))
            elif r["start"]:
                if slots > 0 and go(d, j, os.path.expanduser(j["repo_path"])):
                    slots -= 1
                    wait = None
                elif slots > 0:
                    failed, wait = True, "Could not be started: run /foundry:status " + board.code(parent)
                else:
                    wait = "Starts when another part is finished"
                    print("%s waits: %d parts are already at work" % (r["code"], limit()))
            if j["status"] in ("queued", "built") and j.get("wait") != wait or (r["start"] and not (held and sessions.mine(j["session"])) and j.get("wait") != wait):
                put(d, wait=wait)
        now = whole(parent, rs)
        print(now)
        if parent["status"] not in GOING:
            print("%s is at %s, so no part was started" % (board.code(parent), parent["status"]))
        if now == "all built" and parent["status"] == "parts" and not here and not busy(parent, known):
            failed = not go(job_dir, parent, board.home()) or failed
    if failed:
        sys.exit(1)


def cmd_send(args):
    d, j = load(args[0])
    if not j.get("part"):
        die("%s is not a part" % board.code(j))
    if j["status"] not in AT_WORK:
        die("%s is %s; set it to build with its new round first" % (board.code(j), j["status"]))
    put(d, start=True, landed=None)
    print("%s will start with the next: parts.py next" % board.code(j))


def cmd_took(args):
    d, j = load(args[0])
    parent = next((x for x in board.every_job(board.home()) if x[1]["id"] == j.get("parent")), None) or die("%s is not a part" % board.code(j))
    by = {x["id"]: x for _, x in children(parent[1])}
    ids = [n["part"] for n in j.get("needs") or [] if n["part"] in by and by[n["part"]].get("landed") and linked(j, by[n["part"]])]
    put(d, took=ids)
    cmd_checked([parent[0], d])


def cmd_stop(args):
    d, job = load(args[0])
    known = sessions.live()
    for _, j in [(d, job)] + children(job):
        s = j.get("session")
        if isinstance(s, dict) and s.get("session") and not sessions.mine(s) and sessions.running(s, known):
            print("%s: %s" % (board.code(j), "session stopped" if sessions.stop(s["session"]) else "could not stop its session; run claude stop " + s["session"]))


def cmd_checked(args):
    job_dir, parent = load(args[0])
    only = load(args[1])[1]["id"] if len(args) > 1 else None
    done = dict(parent.get("checked") or {}) if only else {}
    for _, j in children(parent):
        sha = git(j["worktree"], "rev-parse", "HEAD") if j.get("worktree") else ""
        if sha and only in (None, j["id"]):
            done[j["id"]] = sha
    put(job_dir, checked=done)
    print("recorded for %d parts" % len(done))


def main(argv):
    cmds = {"check": (cmd_check, 1, 1), "create": (cmd_create, 1, 1), "next": (cmd_next, 1, 2), "send": (cmd_send, 1, 1),
            "state": (cmd_state, 1, 2), "checked": (cmd_checked, 1, 2), "took": (cmd_took, 1, 1), "stop": (cmd_stop, 1, 1)}
    cmd, args = cmds.get(argv[1] if len(argv) > 1 else ""), argv[2:]
    if not cmd or not cmd[1] <= len(args) <= cmd[2] or not [a for a in args if not a.startswith("--")]:
        print(__doc__.strip())
        sys.exit(0 if argv[1:] in ([], ["-h"], ["--help"]) else 2)
    cmd[0](args)


if __name__ == "__main__":
    main(sys.argv)
