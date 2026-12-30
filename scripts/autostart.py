#!/usr/bin/env python3
"""Start backlog requests marked [now] or [auto] with nobody at the keyboard, and tell what became of them.

  autostart.py on [--at-once N] [--a-day N]   let them start by themselves: N at work at a time (1), and
                                              N in any 24 hours (5). Kept in settings.json
  autostart.py off                            start nothing more; what is running goes on
  autostart.py answers [on|off]               whether the answer to a question asked in the chat is posted there
                                              without asking. Off unless turned on
  autostart.py pause | resume                 hold everything that would start by itself, [now] too, or go on. What was
                                              approved is still built (places.py)
  autostart.py notes [done <ref>]             what the owner is to be told alone; done: it was read
  autostart.py status                         whether it is on, and what works, waits and is queued

[now] is the user's own word and needs no leave: it starts as an ordinary session. [auto] came from a chat, and starts only
once someone turned that on. The page server calls finish() and tick() every 20 seconds (serve.py); a chat's listener calls
news() and posts it (references/intake/chat.md § Starting by itself). A marked line starts once: if
that fails, it stays in the backlog for a person. The session of an [auto] line is locked (locked.py): it goes as far as the plan or the
finished review, and the user goes on from there in a session of their own. A job that waits for a person, or is being built, does not count as at work: building has places of its own (places.py).
"""
import contextlib
import fcntl
import glob
import hashlib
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
    return limits()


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
    if own and live == {}:  # nothing from a chat was going, so nobody asked
        live = sessions.live(ask=True)
    return own, {r for r, s in own.items() if live is not None and not (r in by_ref and by_ref[r].get("status") in OVER) and at_work(s, by_ref.get(r), jobs, live)}, live


def queued(tried, chat=True):
    """Open lines that start by themselves and were never tried, urgent ones first: [now], and [auto] where chat says so or
    it came through the door, whose key is the leave."""
    with backlog.Backlog() as b:
        items = [i for i in b.items() if i["state"] == "open" and (i["now"] or i["auto"] and (chat or connections.leave(i["ref"]))) and i["ref"] not in tried]
    return sorted(items, key=lambda i: i["type"] != "hotfix")


def thread(ref):
    """What the refs of one thread share: the chat, the channel and the message it began with (intake.py)."""
    return ref.split("-")[:2 if connections.of(ref) else 4]


def today(mine):
    return sum(sum(t > time.time() - DAY for t in (s.get("times") or []) + ([s["at"]] if s.get("session") is not None else [])) for s in mine.values())


def begun(sessions):
    """Everything that started by itself, from a chat or on the user's word: both count for the limit of a day."""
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
    chat = bool(settings())
    wait, rounds = queued(sessions.get(), chat), [r for r in reviews.rounds_due() if chat and connections.of(r) is None or connections.leave(r)]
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
                reviews.begun(ref)  # one try, as for any other; news tells when it failed
                return ref
            # its last session has not ended yet: it keeps its turn, and holds up nobody else
        if not wait:
            return None
    ref, own = wait[0]["ref"], wait[0]["now"] and not wait[0]["auto"]  # a line that has both came from outside
    starts.start([ref], sessions, auto=not own, now=own)
    return ref


def now(sessions):
    """What the pages say about it: None while it is off."""
    allowed = settings()
    if not allowed:
        return None
    mine, _, _, live, busy = look(sessions)
    return {"working": None if live is None else len(busy), "today": today(begun(sessions)), "a_day": allowed["a_day"], "queued": len([i for i in queued(sessions.get()) if not i["now"]])}


def finish(sessions):
    """Post the reviews that locked sessions finished, when they are posted without asking."""
    mine = {r: s for r, s in sessions.get().items() if s.get("auto")}
    told_ = repos.read(home("told.json"))
    for d, job in board.every_job(home()):
        if board.kind(job) == "question" and job.get("status") == "plan" and "answer" in told_.get(job.get("source"), []) and not str(job.get("wait")).startswith("The answer could not"):
            with contextlib.suppress(reviews.Held):  # posted, and could not be closed then
                reviews.say(d, "status=done", "waiting_on=null", "wait=null")
            continue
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
            if settings() or connections.leave(job["source"]):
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


def for_chat(job, ref, entry, told):
    """Whether the answer to a question goes to the chat by itself: only one asked since that was turned on, and never
    one that was held back, which is the owner's from then on."""
    a = repos.read(home("settings.json")).get("answers") or {}
    return answering() and board.kind(job) == "question" and job.get("status") == "plan" and (entry.get("at") or 0) >= (a.get("since") or 0) \
        and not {"answer", "unanswered"} & set(told)


def answer(job, ref):
    """(the answer to a question, or None; why it is not posted). It goes where others read it, so not with a key in
    it, nor with anything about the owner that neither the thread nor a repo's name says."""
    import intake
    try:
        with open(os.path.join(folder(job), "spec.md"), encoding="utf-8") as f:
            m = re.search(r"^## Answer[^\n]*\n(.*?)(?=^## (?:Evidence|What follows|For you only)\b|\Z)", f.read(), re.M | re.S)
    except OSError:
        m = None
    text = m.group(1).strip() if m else ""
    if not text:
        return None, "its session wrote no answer"
    if reviews.SECRET.search(text):
        return None, "it holds what looks like a key or a password"
    try:
        with open(home("door" if connections.of(ref) else "inbox", ref + ".md"), encoding="utf-8") as f:
            written = "\n".join(x[2:] for x in f if x.startswith("> "))  # what people wrote, not what was noted beside it
    except OSError:
        written = ""
    if intake.private(text, written + "\n" + "\n".join([str(job.get("remote"))] + list(repos.paths()))):
        return None, "it says something about you that nobody wrote there"
    text = text if len(text) <= 3500 else text[:3500].rsplit("\n", 1)[0] + "\n(The rest is with the person who runs me.)"
    if os.path.exists(os.path.join(folder(job), "said-later.md")):
        text += "\n\nMore was written here while I worked on this, and I have not taken it in. Tag me again if it changes the question."
    return text, ""


def answered(ref, posted):
    """Close the question whose answer was posted, and give the owner a copy; where it could not be, the owner has it."""
    d, job = next(((d, j) for d, j in board.every_job(home()) if j.get("source") == ref), (None, None))
    if d:
        note(ref + "-answer", "%s %s: %s\n%s" % (board.code(job), board.name(job), "I answered this in the chat." if posted else "The answer could not be posted in the chat.", report(job)))
        reviews.say(d, *(["status=done", "waiting_on=null", "wait=null"] if posted else ["wait=The answer could not be posted in the chat"]))


# ---- what to tell ----

def stop(j):
    """The key of a stop. One that is reached again, such as a plan that was rewritten, is another."""
    n = board.times(j)
    return "you:%s:%s:%s" % (j["id"], j.get("status"), j.get("round")) + (":again%d" % n if n > 1 else "")


def on_page(j):
    """Where the user can answer it with a click, when the page can take the answer."""
    import answers
    return "Answer it on this Mac: http://127.0.0.1:48484/board#%s\nor with " % j["id"] if answers.stop_of(folder(j), j) else ""


def news(sessions, address):
    """[(ref, key, who, text)] not told yet: who is "thread", where it was asked, or "owner".
    address is {ref: anything} for the requests that came through this chat."""
    told, out = repos.read(home("told.json")), []
    if not address and not any(s.get("auto") for s in sessions.get().values()) and not os.path.exists(home("notes.json")):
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
                say(ref, "asks:" + entry["session"], "owner", "I could not begin a request by myself%s: %s\nWhy, in its last words: claude attach %s\nTo start it yourself: /foundry:next %s" % (
                    ", so it is back in the backlog" if line and line["state"] == "open" else "", line["text"] if line else ref, entry["session"], ref))
            continue
        for j in family(job, jobs):
            what, status = "%s %s" % (board.code(j), board.name(j)), j.get("status")
            pr = j.get("pr") if isinstance(j.get("pr"), dict) else {}
            if j is job:
                if board.kind(j) == "question" and "answer" in told.get(ref, []) and status == "done":  # the answer said it all
                    continue
                say(ref, "started", "thread", "Work has started: " + what)
                if status in MERGED or status in OVER:
                    end = {"abandoned": "Stopped, with nothing merged: ", "done": "Finished: "}.get(status, "In production: " if status.startswith("live") else "Merged: ")
                    say(ref, status if status in OVER else "live" if status.startswith("live") else "merged", "thread", end + what)
            if j.get("type") == "review":
                posted = [r for r in j.get("rounds") or [] if isinstance(r, dict) and r.get("id")]
                if posted:
                    key, n = "review:%s" % posted[-1]["id"], posted[-1].get("n") or 1
                    say(ref, key, "thread", verdict(j, n) + (pr.get("url") or what))
                    if entry:
                        say(ref, key + ":owner", "owner", "%s: the review is posted\n%s%s" % (what, for_you(j), pr.get("url") or ""))
                if j is job and (j.get("round") or 1) > 1:
                    say(ref, "round:%s" % j["round"], "thread", "Round %s has started: %s" % (j["round"], what))
            elif pr.get("url") and not pr.get("draft"):
                say(ref, "pr:" + pr["url"], "thread", "Pull request opened: %s\n%s" % (what, pr["url"]))
            if not entry or status in OVER:
                continue
            if j is job and ref in address and live is not None and for_chat(j, ref, entry, told.get(ref, [])):
                if not ended(entry, live):  # it may still be writing
                    continue
                text, why = answer(j, ref)
                if text:
                    say(ref, "answer", "thread", text)
                    continue
                say(ref, "unanswered", "owner", "%s: I did not post the answer, because %s." % (what, why))
            s = held(j, job, entry)
            sid = (s or {}).get("session")
            there = bool(sid and live and sid in live and running(s, live))
            if s is entry:  # its session is locked, so the answer belongs in another one
                there_to_ask, how = False, "/foundry:status " + board.code(j)
            else:
                there_to_ask, how = there, "claude attach " + sid if there else "/foundry:status " + board.code(j)
            if j is job and failed(entry, live) and entry.get("error"):
                say(ref, "failed:%d" % entry["at"], "owner", "The next round of %s could not start by itself: %s\n%s" % (what, entry["error"], how))
            if j is job and entry.get("round") and entry["round"] > (j.get("round") or 1) and status == "posted" and not entry.get("error") and live is not None and not running(entry, live):
                say(ref, "noround:%d" % entry["at"], "thread", "Round %d ended before it began. Ask me again later." % entry["round"])
                say(ref, "noround:%d:owner" % entry["at"], "owner", "Round %d of %s ended before it began\n%s" % (entry["round"], what, how))
            if j.get("waiting_on") == "you":
                say(ref, stop(j), "owner", "%s waits for you: %s\n%s%s" % (what, j.get("wait") or status, report(j), on_page(j) + how))
            elif there_to_ask and starts.waiting(live[sid]):
                say(ref, "asks:%s:%s:%s" % (sid, status, j.get("round")), "owner", "%s asks you something\n%s" % (what, how))
            elif sid and live is not None and not running(s, live) and not j.get("waiting_on") and quiet(j) \
                    and not (s is entry and any(k.startswith("you:%s:" % j["id"]) and ":%s" % j.get("round") in k for k in told.get(ref, []))) and status not in MERGED + ("parts", "queued", "built"):
                say(ref, "ended:" + sid, "owner", "%s stopped before it was finished\n%s" % (what, how))
    seen = repos.read(home("notes-seen.json"))
    for ref, text in repos.read(home("notes.json")).items():
        if (seen.get(ref) or {}).get("read"):  # on the page
            continue
        say(ref, "note:" + hashlib.sha256(text.encode()).hexdigest()[:12], "owner", text)
    for f in glob.glob(home("held", "*.md")):
        ref = os.path.basename(f)[:-3]
        say(ref, "held:%d" % os.path.getmtime(f), "owner", "Someone from outside your workspace wrote in the thread of a request. The job was not given their words.\nRead: " + f)
    allowed, wait = settings(), [i for i in queued(sessions.get()) if not i["now"]]
    if allowed and wait and today(begun(sessions)) >= allowed["a_day"]:
        say("limit", time.strftime("%Y-%m-%d"), "owner", "%d started by themselves in the last 24 hours, which is the limit. Waiting: %d. They start when there is room again, or start them yourself on the backlog page." % (today(begun(sessions)), len(wait)))
    return out


def folder(job):
    return next((d for d, j in board.every_job(home()) if j["id"] == job["id"]), "")


def verdict(job, n):
    r = repos.read(os.path.join(folder(job), "round-%s" % n, "review-post.json"))
    k = len(r.get("comments") or [])
    return {"APPROVE": "Approved: ", "REQUEST_CHANGES": "Changes asked for: "}.get(r.get("event"), "Review posted%s: " % (", with %d line comment%s" % (k, "" if k == 1 else "s") if k else ""))


def for_you(job):
    """What the review says to the owner alone, such as a finding that is not the author's to read."""
    try:
        return reviews.draft(folder(job))[1][:2500] + "\n"
    except reviews.Held:
        return ""


def report(job):
    """What there is to read, for the owner: the summary, and where the files are."""
    d = folder(job)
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


def note(ref, text):
    """Something for the owner alone: on the home page until it is read, and said in the chat the next time there is news."""
    with change("notes") as data:
        data[ref] = text
    with change("notes-seen") as data:  # apart from the words, which a listener of an older version reads too
        data[ref] = {"at": time.time(), "read": False}


def notes():
    """[{ref, text, at}], the newest first. Those from before they had a time were said in the chat and are not shown."""
    kept, seen = repos.read(home("notes.json")), repos.read(home("notes-seen.json"))
    return sorted(({"ref": r, "text": str(kept[r]), "at": s["at"]} for r, s in seen.items() if r in kept and isinstance(s, dict) and not s.get("read")
                   and isinstance(s.get("at"), (int, float))), key=lambda n: -n["at"])


def note_read(ref):
    """Whether there was such a note. It is kept, so that the chat never says it anew."""
    with change("notes-seen") as data:
        if not isinstance(data.get(ref), dict):
            return False
        data[ref]["read"] = True
        return True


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


def cmd_answers(args):
    if args:
        with change("settings") as data:
            was = data["answers"] if isinstance(data.get("answers"), dict) else {}
            data["answers"] = {"post": args[0] == "on", "since": was.get("since") if was.get("post") and args[0] == "on" else time.time()}
    print("on: answers are posted in the chat without asking" if answering() else "off: an answer goes to the owner alone")


def cmd_status():
    allowed, sessions = settings(), starts.Sessions()
    mine, _, _, live, busy = look(sessions)
    if paused():
        print("paused: nothing starts by itself, until resume")
    if allowed:
        print("on: %d at work at a time, %d in 24 hours" % (allowed["at_once"], allowed["a_day"]))
    else:
        print("off: only what the user marks [now] starts by itself")
    print("at work: %s; started in the last 24 hours: %d; queued to start: %d" % ("unknown" if live is None else len(busy), today(begun(sessions)), len(queued(sessions.get(), bool(allowed)))))


def main(argv):
    if argv[1:2] == ["on"]:
        cmd_on(argv[2:])
    elif argv[1:2] == ["answers"] and argv[2:] in ([], ["on"], ["off"]):
        cmd_answers(argv[2:])
    elif argv[1:] in (["pause"], ["resume"]):
        pause(argv[1] == "pause")
        cmd_status()
    elif argv[1:] == ["notes"]:
        print("\n\n".join("%s  %s\n%s" % (n["ref"], time.strftime("%Y-%m-%d %H:%M", time.localtime(n["at"])), n["text"]) for n in notes()) or "nothing")
    elif argv[1:3] == ["notes", "done"] and len(argv) == 4:
        print("read" if note_read(argv[3]) else "there is no such note")
    elif argv[1:] in (["off"], ["status"]):
        {"off": cmd_off, "status": cmd_status}[argv[1]]()
    else:
        print(__doc__.strip())
        sys.exit(0 if argv[1:] in ([], ["-h"], ["--help"]) else 2)


if __name__ == "__main__":
    main(sys.argv)
