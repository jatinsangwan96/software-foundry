#!/usr/bin/env python3
"""Start backlog requests marked [auto] with nobody at the keyboard, and tell what became of them.

  autostart.py on [--at-once N] [--a-day N]   let them start by themselves: N at work at a time (1), and
                                              N in any 24 hours (5). Kept in settings.json
  autostart.py off                            start nothing more; what is running goes on
  autostart.py status                         whether it is on, and what works, waits and is queued

It is off until someone turns it on. A chat's listener does the work, by calling tick() and news() while
it runs (references/intake/chat.md § Starting by itself). Only a line marked [auto] ever starts, once: if
that fails, it stays in the backlog for a person. Its session is locked (locked.py): it goes as far as the plan or the
finished review, and the user goes on from there in a session of their own. A job that waits for a person does not count as at work.
"""
import contextlib
import fcntl
import glob
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import backlog  # noqa: E402
import board  # noqa: E402
import repos  # noqa: E402
import starts  # noqa: E402
from sessions import running  # noqa: E402

DAY = 24 * 3600
QUIET = 600     # seconds a job is left alone after its last change before a session that ended counts as trouble
OVER = ("done", "abandoned")
MERGED = ("on-dev", "live", "live-awaiting-backmerge")


def home(*parts):
    return os.path.join(board.home(), *parts)


@contextlib.contextmanager
def change(name):
    """One of foundry's small JSON files, changed under a lock and replaced whole."""
    os.makedirs(home(), exist_ok=True)
    with open(home(name + ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = home(name + ".json")
        data = repos.read(path)
        if not data and os.path.exists(path) and open(path, encoding="utf-8").read().strip() not in ("", "{}"):
            sys.exit("autostart.py: cannot read " + path)
        yield data
        fd, tmp = tempfile.mkstemp(dir=home(), prefix=".tmp-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, path)


def whole(n, otherwise):
    return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else otherwise


def settings():
    """{at_once, a_day} when requests may start by themselves, else None."""
    a = repos.read(home("settings.json")).get("auto")
    if not isinstance(a, dict) or a.get("on") is not True:
        return None
    return {"at_once": whole(a.get("at_once"), 1), "a_day": whole(a.get("a_day"), 5)}


# ---- what is going on ----

def family(job, jobs):
    """The job and its parts, and theirs."""
    out, ids = [job], {job["id"]}
    for j in out:
        for k in jobs:
            if k.get("parent") == j["id"] and k["id"] not in ids:
                ids.add(k["id"])
                out.append(k)
    return out


def held(job, root, entry):
    """The recorded session of a job: a part has its own, the job itself the one its request was started with."""
    s = job.get("session")
    if isinstance(s, dict) and isinstance(s.get("at"), (int, float)):
        return s
    return entry if job is root else None


def failed(entry, live):
    """Whether a start came to nothing. One that took too long to answer may still come up."""
    return bool(entry.get("error")) and not (entry.get("session") == "" and running(entry, live))


def at_work(entry, root, jobs, live):
    """Whether a started request uses one of the places: a session of it works, and waits for nobody."""
    if failed(entry, live):
        return False
    for job in family(root, jobs) if root else [None]:
        s = held(job, root, entry) if job else entry
        if s and running(s, live) and not (job and (job.get("waiting_on") or job.get("status") in OVER)) \
                and not starts.waiting((live or {}).get(s.get("session")) or {}):
            return True
    return False


def look(sessions):
    """(entries started by themselves, every job, {ref: job}, live sessions, the refs at work)."""
    mine = {r: s for r, s in sessions.get().items() if s.get("auto")}
    jobs = [j for _, j in board.every_job(home())]
    by_ref = {j["source"]: j for j in jobs if j.get("source")}
    going = {r for r in mine if r not in by_ref or any(j.get("status") not in OVER for j in family(by_ref[r], jobs))}
    live = sessions.live(ask=True) if going else {}
    return mine, jobs, by_ref, live, {r for r in going if at_work(mine[r], by_ref.get(r), jobs, live)}


def queued(tried):
    """Open [auto] lines that were never tried, urgent ones first."""
    with backlog.Backlog() as b:
        items = [i for i in b.items() if i["state"] == "open" and i["auto"] and i["ref"] not in tried]
    return sorted(items, key=lambda i: i["type"] != "hotfix")


def today(mine):
    return sum(1 for s in mine.values() if s["at"] > time.time() - DAY and s.get("session") is not None)


def tick(sessions):
    """Start the next request, if there is one and there is room. Its ref, or None."""
    allowed = settings()
    if not allowed:
        return None
    wait = queued(sessions.get())
    if not wait:
        return None
    mine, _, _, live, busy = look(sessions)
    if live is None or len(busy) >= allowed["at_once"] or today(mine) >= allowed["a_day"]:
        return None
    ref = wait[0]["ref"]
    starts.start([ref], sessions, auto=True)
    return ref


def now(sessions):
    """What the pages say about it: None while it is off."""
    allowed = settings()
    if not allowed:
        return None
    mine, _, _, live, busy = look(sessions)
    return {"working": None if live is None else len(busy), "today": today(mine), "a_day": allowed["a_day"], "queued": len(queued(sessions.get()))}


# ---- what to tell ----

def news(sessions, address):
    """[(ref, key, who, text)] not told yet: who is "thread", where it was asked, or "owner".
    address is {ref: anything} for the requests that came through this chat."""
    told, out = repos.read(home("told.json")), []
    if not address and not any(s.get("auto") for s in sessions.get().values()):
        return []
    mine, jobs, by_ref, live, busy = look(sessions)
    with backlog.Backlog() as b:
        lines = {i["ref"]: i for i in b.items()}

    def say(ref, key, who, text):
        if key not in told.get(ref, []) and (who == "owner" or ref in address):
            out.append((ref, key, who, text))

    for ref in list(address) + [r for r in mine if r not in address]:
        job, entry, line = by_ref.get(ref), mine.get(ref), lines.get(ref)
        if not job:
            if line and line["after"].startswith(" → closed: "):
                say(ref, "closed", "thread", "Closed without work: " + line["after"][len(" → closed: "):])
            elif entry and live is not None and (failed(entry, live) or not entry.get("error") and not running(entry, live)):
                why = entry.get("error") or "Its session ended before it made a job."
                key = "failed:%d" % entry["at"]
                say(ref, key, "thread", "This could not start by itself. It stays in the backlog until someone starts it.")
                say(ref, key + ":owner", "owner", "A request could not start by itself: %s\n%s\nStart it with /foundry:next %s" % (line["text"] if line else ref, why, ref))
            elif entry and live and starts.waiting(live.get(entry.get("session")) or {}):
                say(ref, "asks:" + entry["session"], "owner", "A request asks you something before it can start: %s\nclaude attach %s" % (line["text"] if line else ref, entry["session"]))
            continue
        for j in family(job, jobs):
            what, status = "%s %s" % (board.code(j), board.name(j)), j.get("status")
            pr = j.get("pr") if isinstance(j.get("pr"), dict) else {}
            if j is job:
                say(ref, "started", "thread", "Work has started: " + what)
                if status in MERGED or status in OVER:
                    end = {"abandoned": "Stopped, with nothing merged: ", "done": "Finished: "}.get(status, "In production: " if status.startswith("live") else "Merged: ")
                    say(ref, status if status in OVER else "live" if status.startswith("live") else "merged", "thread", end + what)
            if j.get("type") == "review":
                posted = [r for r in j.get("rounds") or [] if isinstance(r, dict) and r.get("id")]
                if posted:
                    say(ref, "review:%s" % posted[-1]["id"], "thread", "Review posted: " + (pr.get("url") or what))
            elif pr.get("url") and not pr.get("draft"):
                say(ref, "pr:" + pr["url"], "thread", "Pull request opened: %s\n%s" % (what, pr["url"]))
            if not entry or status in OVER:
                continue
            s = held(j, job, entry)
            sid = (s or {}).get("session")
            there = bool(sid and live and sid in live and running(s, live))
            if j is job:  # its session is locked, so the answer belongs in another one
                there_to_ask, how = False, "/foundry:status " + board.code(j)
            else:
                there_to_ask, how = there, "claude attach " + sid if there else "/foundry:status " + board.code(j)
            if j.get("waiting_on") == "you":
                say(ref, "you:%s:%s:%s" % (j["id"], status, j.get("round")), "owner", "%s waits for you: %s\n%s%s" % (what, j.get("wait") or status, report(j), how))
            elif there_to_ask and starts.waiting(live[sid]):
                say(ref, "asks:%s:%s:%s" % (sid, status, j.get("round")), "owner", "%s asks you something\n%s" % (what, how))
            elif sid and live is not None and not running(s, live) and not j.get("waiting_on") and quiet(j) \
                    and not (j is job and any(k.startswith("you:%s:" % j["id"]) for k in told.get(ref, []))) and status not in MERGED + ("parts", "queued", "built"):
                say(ref, "ended:" + sid, "owner", "%s stopped before it was finished\n%s" % (what, how))
    for f in glob.glob(home("held", "*.md")):
        ref = os.path.basename(f)[:-3]
        say(ref, "held:%d" % os.path.getmtime(f), "owner", "Someone from outside your workspace wrote in the thread of a request. The job was not given their words.\nRead: " + f)
    allowed, wait = settings(), queued(sessions.get())
    if allowed and wait and today(mine) >= allowed["a_day"]:
        say("limit", time.strftime("%Y-%m-%d"), "owner", "%d started by themselves in the last 24 hours, which is the limit. Waiting: %d. They start when there is room again, or start them yourself on the backlog page." % (today(mine), len(wait)))
    return out


def report(job):
    """What there is to read, for the owner: the summary, and where the files are."""
    d = next((d for d, j in board.every_job(home()) if j["id"] == job["id"]), "")
    names = [n for n in ("decision.md" if job.get("type") == "review" else "spec.md", "design.md", "mockup.html") if os.path.isfile(os.path.join(d, n))]
    try:
        with open(os.path.join(d, "spec.md"), encoding="utf-8") as f:
            line = next((x[8:].strip() for x in f if x.startswith("Summary:")), "")
    except OSError:
        line = ""
    return (line[:300] + "\n" if line else "") + "".join("Read: %s\n" % os.path.join(d, n) for n in names)


def quiet(job):
    try:
        return time.time() - os.path.getmtime(glob.glob(home("jobs", job["id"] + "-*", "job.json"))[0]) > QUIET
    except (IndexError, OSError):
        return False


def told(ref, key):
    """Note that something is said, before it is: what cannot be noted is not said, or it would be said for ever."""
    with change("told") as data:
        data.setdefault(ref, []).append(key)
        del data[ref][:-100]


def untold(ref, key):
    with change("told") as data:
        if key in data.get(ref, []):
            data[ref].remove(key)


# ---- commands ----

def cmd_on(args):
    new = {"on": True}
    while args:
        a, n = args.pop(0), args.pop(0) if args else ""
        if a not in ("--at-once", "--a-day") or not n.isdigit() or not int(n):
            sys.exit("autostart.py: on takes --at-once N and --a-day N, each at least 1")
        new[a[2:].replace("-", "_")] = int(n)
    with change("settings") as data:
        data["auto"] = dict(data["auto"] if isinstance(data.get("auto"), dict) else {}, **new)
    cmd_status()


def cmd_off():
    with change("settings") as data:
        data["auto"] = dict(data["auto"] if isinstance(data.get("auto"), dict) else {}, on=False)
    cmd_status()


def cmd_status():
    allowed, sessions = settings(), starts.Sessions()
    mine, _, _, live, busy = look(sessions)
    if allowed:
        print("on: %d at work at a time, %d in 24 hours" % (allowed["at_once"], allowed["a_day"]))
    else:
        print("off: every request waits until someone starts it")
    print("at work: %s; started in the last 24 hours: %d; queued to start: %d" % ("unknown" if live is None else len(busy), today(mine), len(queued(sessions.get()))))


def main(argv):
    if argv[1:2] == ["on"]:
        cmd_on(argv[2:])
    elif argv[1:] in (["off"], ["status"]):
        {"off": cmd_off, "status": cmd_status}[argv[1]]()
    else:
        print(__doc__.strip())
        sys.exit(0 if argv[1:] in ([], ["-h"], ["--help"]) else 2)


if __name__ == "__main__":
    main(sys.argv)
