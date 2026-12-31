#!/usr/bin/env python3
"""Start backlog requests marked [now] or [auto] with nobody at the keyboard.

  autostart.py limits [--at-once N] [--a-day N]
                                              how much may start by itself: N at work at a time (1), and
                                              N in any 24 hours (5). Kept in settings.json
  autostart.py answers [on|off]               whether the answer to a question that came through the door goes out
                                              without asking. Off unless turned on
  autostart.py pause | resume                 hold everything that would start by itself, [now] too, or go on. What was
                                              approved is still built (places.py)
  autostart.py notes [done <ref>]             what the owner is to be told alone; done: it was read
  autostart.py status                         the limits, and what works, waits and is queued

[now] is the user's own word and needs no leave: it starts as an ordinary session. [auto] came through the door, and starts only
while the key it came with stands. The page server calls finish() and tick() every 20 seconds (serve.py), and door.py tells whoever
asked what becomes of it (references/door.md § What starts by itself). A marked line starts once: if
that fails, it stays in the backlog for a person. The session of an [auto] line is locked (locked.py): it goes as far as the plan or the
finished review, and the user goes on from there in a session of their own. A job that waits for a person, or is being built, does not count as at work: building has places of its own (places.py).
"""
import contextlib
import fcntl
import glob
import json
import os
import re
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import backlog  # noqa: E402
import board  # noqa: E402
import connections  # noqa: E402
import places  # noqa: E402
import repos  # noqa: E402
import reviews  # noqa: E402
import starts  # noqa: E402
from sessions import running  # noqa: E402

DAY = 24 * 3600
TOGETHER = 4    # how many requests of one thread are at work at a time: one message can ask for dozens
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
        if not data and os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                if f.read().strip() not in ("", "{}"):
                    sys.exit("autostart.py: cannot read " + path)
        yield data
        fd, tmp = tempfile.mkstemp(dir=home(), prefix=".tmp-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, path)


def whole(n, otherwise):
    return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else otherwise


def limits():
    """{at_once, a_day}, for whatever starts by itself."""
    a = repos.read(home("settings.json")).get("auto")
    a = a if isinstance(a, dict) else {}
    return {"at_once": whole(a.get("at_once"), 1), "a_day": whole(a.get("a_day"), 5)}


def paused():
    a = repos.read(home("settings.json")).get("auto")
    return isinstance(a, dict) and a.get("paused") is True


def pause(on):
    with change("settings") as data:
        data["auto"] = dict(data["auto"] if isinstance(data.get("auto"), dict) else {}, paused=bool(on))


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
    s, first = job.get("session"), entry if job is root else None
    if isinstance(s, dict) and isinstance(s.get("at"), (int, float)):
        return first if first and (first.get("at") or 0) > s["at"] else s  # a later round has a session of its own
    return first


def failed(entry, live):
    """Whether a start came to nothing. One that took too long to answer may still come up."""
    return bool(entry.get("error")) and not (entry.get("session") == "" and running(entry, live))


def ended(entry, live):
    """Whether a locked session has done what it will do. One that waits for an answer never gets any."""
    return not running(entry, live) or starts.waiting((live or {}).get(entry.get("session")) or {})


def at_work(entry, root, jobs, live):
    """Whether a started request uses one of the places: a session of it works, and waits for nobody."""
    if failed(entry, live):
        return False
    for job in family(root, jobs) if root else [None]:
        if job and "session" in places.place(job):
            continue
        s = held(job, root, entry) if job else entry
        # A review that waits for its author is at work again while its next round starts.
        waits = job and job.get("waiting_on") and not (job is root and job.get("status") == "posted" and s is entry)
        if s and running(s, live) and not (job and (waits or job.get("status") in OVER)) \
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


def own_word(sessions, jobs, by_ref, live):
    """({ref: entry} started on the user's word, those of them at work, the live sessions)."""
    own = {r: s for r, s in sessions.get().items() if s.get("now")}
    if own and live == {}:  # nothing from the door was going, so nobody asked
        live = sessions.live(ask=True)
    ids = {j["id"]: j for j in jobs}

    def following(r, s):  # a session for a pull request (follow.py): at work while it runs, until it builds in a place
        job = ids.get(r[3:]) or {}
        return running(s, live) and not starts.waiting((live or {}).get(s.get("session")) or {}) and not (job.get("status") not in ("pr", "merge") and "session" in places.place(job))
    return own, {r for r, s in own.items() if live is not None and (following(r, s) if r.startswith("pr-") else not (r in by_ref and by_ref[r].get("status") in OVER) and at_work(s, by_ref.get(r), jobs, live))}, live


def queued(tried):
    """Open lines that start by themselves and were never tried, urgent ones first: [now], and [auto] while its key stands."""
    with backlog.Backlog() as b:
        items = [i for i in b.items() if i["state"] == "open" and (i["now"] or i["auto"] and connections.leave(i["ref"])) and i["ref"] not in tried]
    return sorted(items, key=lambda i: i["type"] != "hotfix")


def thread(ref):
    """What the refs of one thread share: the connection and the thread (door.py). Any other request is alone."""
    return ref.split("-")[:2] if connections.of(ref) else [ref]


def today(mine):
    return sum(sum(t > time.time() - DAY for t in (s.get("times") or []) + ([s["at"]] if s.get("session") is not None else [])) for s in mine.values())


def begun(sessions):
    """Everything that started by itself, from the door or on the user's word: both count for the limit of a day."""
    return {r: s for r, s in sessions.get().items() if s.get("auto") or s.get("now")}


def no_room(sessions):
    """(why nothing more may start by itself now, or ""; {ref: job}; the refs at work)."""
    if paused():
        return "Paused", {}, set()
    allowed = limits()
    if places.too_busy():  # many may be asked for at once
        return "This Mac has too much to do right now", {}, set()
    mine, jobs, by_ref, live, busy = look(sessions)
    _, at, live = own_word(sessions, jobs, by_ref, live)
    busy = busy | at
    if live is None:
        return "Claude Code does not say what is running", by_ref, busy
    if len(busy) >= allowed["at_once"]:
        return "%d at work already, which is the limit" % len(busy), by_ref, busy
    if today(begun(sessions)) >= allowed["a_day"]:
        return "%d started in the last 24 hours, which is the limit" % allowed["a_day"], by_ref, busy
    return "", by_ref, busy


def tick(sessions):
    """Start the next request, if there is one and there is room. Its ref, or None."""
    for ref in reviews.rounds_due():
        if connections.of(ref) is None:  # asked for in the chat of a version before 0.25.0
            note("round-" + ref, "Another look at a review was asked for before foundry was updated, and it does not start by itself any more: /foundry:status %s" % next((board.code(j) for _, j in board.every_job(home()) if j.get("source") == ref), ""))
            reviews.begun(ref)
    wait, rounds = queued(sessions.get()), [r for r in reviews.rounds_due() if connections.leave(r)]
    if not wait and not rounds:
        return None
    why, by_ref, busy = no_room(sessions)
    if why:
        return None
    wait = [i for i in wait if sum(thread(r) == thread(i["ref"]) for r in busy) < TOGETHER]
    if not wait and not rounds:
        return None
    if rounds and not (wait and wait[0]["type"] == "hotfix"):  # someone waits for it, and it is short
        for ref in rounds:
            job = by_ref.get(ref) or {}
            if job.get("status") != "posted" or starts.again(ref, board.code(job), sessions, (job.get("round") or 1) + 1) != starts.STARTING:
                reviews.begun(ref)  # one try, as for any other
                return ref
            # its last session has not ended yet: it keeps its turn, and holds up nobody else
        if not wait:
            return None
    ref, own = wait[0]["ref"], wait[0]["now"] and not wait[0]["auto"]  # a line that has both came from outside
    starts.start([ref], sessions, auto=not own, now=own)
    return ref


def now(sessions):
    """What the pages say about it: None while no program holds a key."""
    if not connections.every():
        return None
    allowed = limits()
    mine, _, _, live, busy = look(sessions)
    return {"working": None if live is None else len(busy), "today": today(begun(sessions)), "a_day": allowed["a_day"], "queued": len([i for i in queued(sessions.get()) if not i["now"]])}


def finish(sessions):
    """Post the reviews that locked sessions finished, when they are posted without asking."""
    mine = {r: s for r, s in sessions.get().items() if s.get("auto")}
    for d, job in board.every_job(home()):
        if not to_post(job, mine):
            continue
        if not reviews.posting():  # turned off meanwhile
            reviews.say(d, "waiting_on=you", "wait=Post the review on #%s" % (job.get("pr") or {}).get("number"))
            continue
        live = sessions.live(ask=True)
        if live is None or not ended(mine[job["source"]], live):  # it may still be writing
            continue
        try:
            reviews.post(d)
        except reviews.Unreachable:  # tried again the next time
            continue
        except reviews.Moved as x:
            if connections.leave(job["source"]):
                reviews.overtaken(d)
                reviews.say(d, "status=posted", "waiting_on=other", "wait=New commits came in while it was reviewed")
                reviews.due(job["source"])
            else:
                reviews.say(d, "waiting_on=you", "wait=Not posted: %s" % x)
        except Exception as x:  # whatever it is, the other reviews go on
            reviews.say(d, "waiting_on=you", "wait=Not posted: %s" % (x if isinstance(x, reviews.Held) else type(x).__name__))


def to_post(job, mine):
    """Only what its session left to be posted: a draft that waits for the user stays with the user."""
    return job.get("type") == "review" and job.get("status") == "post-review" and job.get("source") in mine and not job.get("waiting_on") and job.get("wait") == reviews.BEING


def watching(sessions):
    """{job id: session} of the locked sessions at work now, which can be watched but not answered."""
    mine, _, by_ref, live, _ = look(sessions)
    return {by_ref[r]["id"]: s["session"] for r, s in mine.items() if r in by_ref and s.get("session") and s["session"] in (live or {}) and running(s, live)}


# ---- answers ----

def answering():
    a = repos.read(home("settings.json")).get("answers")
    return isinstance(a, dict) and a.get("post") is True


def answer(job):
    """The answer a session wrote to a question, or "". door.py looks at what may be told of it."""
    try:
        with open(os.path.join(folder(job), "spec.md"), encoding="utf-8") as f:
            m = re.search(r"^## Answer[^\n]*\n(.*?)(?=^## (?:Evidence|What follows|For you only)\b|\Z)", f.read(), re.M | re.S)
    except OSError:
        m = None
    text = m.group(1).strip() if m else ""
    text = text if len(text) <= 3500 else text[:3500].rsplit("\n", 1)[0] + "\n(The rest is with the person who runs me.)"
    if text and os.path.exists(os.path.join(folder(job), "said-later.md")):
        text += "\n\nMore was written here while I worked on this, and I have not taken it in. Tag me again if it changes the question."
    return text


# ---- stops, and notes to the user ----

def stop(j):
    """The key of a stop. One that is reached again, such as a plan that was rewritten, is another."""
    n = board.times(j)
    return "you:%s:%s:%s" % (j["id"], j.get("status"), j.get("round")) + (":again%d" % n if n > 1 else "")


def folder(job):
    return next((d for d, j in board.every_job(home()) if j["id"] == job["id"]), "")


def quiet(job):
    try:
        return time.time() - os.path.getmtime(glob.glob(home("jobs", job["id"] + "-*", "job.json"))[0]) > QUIET
    except (IndexError, OSError):
        return False


def note(ref, text):
    """Something for the user alone: on the home page until it is read."""
    with change("notes") as data:
        data[ref] = text
    with change("notes-seen") as data:
        data[ref] = {"at": time.time(), "read": False}


def notes():
    """[{ref, text, at}], the newest first. Those from before they had a time are not shown."""
    kept, seen = repos.read(home("notes.json")), repos.read(home("notes-seen.json"))
    return sorted(({"ref": r, "text": str(kept[r]), "at": s["at"]} for r, s in seen.items() if r in kept and isinstance(s, dict) and not s.get("read")
                   and isinstance(s.get("at"), (int, float))), key=lambda n: -n["at"])


def note_read(ref):
    """Whether there was such a note. It is kept, so that it is never shown anew."""
    with change("notes-seen") as data:
        if not isinstance(data.get(ref), dict):
            return False
        data[ref]["read"] = True
        return True


# ---- commands ----

def cmd_limits(args):
    new = {}
    while args:
        a, n = args.pop(0), args.pop(0) if args else ""
        if a not in ("--at-once", "--a-day") or not n.isdigit() or not int(n):
            sys.exit("autostart.py: limits takes --at-once N and --a-day N, each at least 1")
        new[a[2:].replace("-", "_")] = int(n)
    if new:
        with change("settings") as data:
            data["auto"] = dict(data["auto"] if isinstance(data.get("auto"), dict) else {}, **new)
    cmd_status()


def cmd_answers(args):
    if args:
        with change("settings") as data:
            was = data["answers"] if isinstance(data.get("answers"), dict) else {}
            data["answers"] = {"post": args[0] == "on", "since": was.get("since") if was.get("post") and args[0] == "on" else time.time()}
    print("on: answers go out without asking" if answering() else "off: an answer goes to the user alone")


def cmd_status():
    allowed, sessions = limits(), starts.Sessions()
    mine, _, _, live, busy = look(sessions)
    if paused():
        print("paused: nothing starts by itself, until resume")
    print("limits: %d at work at a time, %d in 24 hours" % (allowed["at_once"], allowed["a_day"]))
    print("at work: %s; started in the last 24 hours: %d; queued to start: %d" % ("unknown" if live is None else len(busy), today(begun(sessions)), len(queued(sessions.get()))))


def main(argv):
    if argv[1:2] == ["limits"]:
        cmd_limits(argv[2:])
    elif argv[1:2] == ["answers"] and argv[2:] in ([], ["on"], ["off"]):
        cmd_answers(argv[2:])
    elif argv[1:] in (["pause"], ["resume"]):
        pause(argv[1] == "pause")
        cmd_status()
    elif argv[1:] == ["notes"]:
        print("\n\n".join("%s  %s\n%s" % (n["ref"], time.strftime("%Y-%m-%d %H:%M", time.localtime(n["at"])), n["text"]) for n in notes()) or "nothing")
    elif argv[1:3] == ["notes", "done"] and len(argv) == 4:
        print("read" if note_read(argv[3]) else "there is no such note")
    elif argv[1:] == ["status"]:
        cmd_status()
    else:
        print(__doc__.strip())
        sys.exit(0 if argv[1:] in ([], ["-h"], ["--help"]) else 2)


if __name__ == "__main__":
    main(sys.argv)
