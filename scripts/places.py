#!/usr/bin/env python3
"""Who may build now. This machine has a few building places, and a large job takes two of them.

  places.py take <job> [--now]  before every round of building, and whenever a session picks a job up in
                                build, verify, review or approve: may it go on here? It may (exit code 0;
                                a queued job gets back the status it goes on from), or the job waits (3,
                                status queued), or another open session has it (4, nothing changed).
                                --now skips the wait, on the user's word
  places.py who <job>           whether this session may change the job (0), or another open one has it (4)
  places.py drop <job>          take it out of the queue, before it is abandoned
  places.py next                start the waiting jobs there is room for, each in a session of its own
  places.py state               who builds, and who waits for what

<job> is a job folder. A job or part holds its places from its first round until it leaves build, verify,
review and approve, and only while its session is open and does not wait for the user. Reviews, plans and mockups need none. Waiting jobs
start in order, the urgent ones first, and nobody overtakes: a large job would otherwise wait for ever.
A waiting job starts when a session runs next, and by itself while the page server or a listener runs.

~/.claude/foundry/settings.json may hold {"building": {"places": 4, "large": 6, "load": 3}}: how many places,
from which size (1 to 10) a job takes two, and how busy this machine may be, in waiting processes for each
core, before nothing new starts to build (0: never mind).
"""
import contextlib
import fcntl
import io
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
import board  # noqa: E402
import repos  # noqa: E402
import sessions  # noqa: E402

AT_WORK = ("build", "verify", "review", "approve")
LEFT = 2 * 3600  # seconds after which a job that did not move, in a session that does nothing, counts as left lying
UNKNOWN = "Starts when Claude Code says what is running"
TRIES = 5        # starts that may fail, further and further apart, before a job is left to the user
NICE = 5         # builds in the background give way to what the user does


def put(job_dir, **fields):
    """Change a job through the board script, the one writer of job.json."""
    with contextlib.redirect_stdout(io.StringIO()):
        board.cmd_set([job_dir] + ["%s=%s" % (k, json.dumps(v)) for k, v in fields.items()])


@contextlib.contextmanager
def lock():
    os.makedirs(board.home(), exist_ok=True)
    with open(os.path.join(board.home(), "places.lock"), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def setting(name, otherwise):
    b = repos.read(os.path.join(board.home(), "settings.json")).get("building")
    n = b.get(name) if isinstance(b, dict) else None
    return n if isinstance(n, (int, float)) and not isinstance(n, bool) and n >= (0 if name == "load" else 1) else otherwise


def total():
    return int(setting("places", 4))


def need(job):
    size = job.get("size")
    return min(total(), 2 if isinstance(size, int) and size >= setting("large", 6) else 1)


def place(job):
    p = job.get("place")
    return p if isinstance(p, dict) else {}


def session_of(p, known):
    """The open session of a place, as Claude Code lists it, or None."""
    return next((a for a in (known or {}).values() if p.get("session") and str(a.get("sessionId") or a.get("id")).startswith(p["session"])), None)


def still(job):
    try:
        t = datetime.strptime(job.get("updated") or "", "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return time.time() - t.timestamp()
    except ValueError:
        return LEFT + 1


def owned(job, known):
    """Whether an open session has this job, so that no other may go on with it."""
    p = place(job)
    if "session" not in p or job.get("status") not in AT_WORK + ("queued",):
        return False
    if not p["session"] and job["status"] == "queued":  # started, but Claude Code did not say which session it is
        return time.time() - p["at"] < sessions.BLIND
    if known is None or not p["session"]:  # nobody can say, so the job's own last change decides
        return still(job) < LEFT
    a = session_of(p, known)
    if not a:
        return time.time() - p["at"] < sessions.SETTLE
    if a.get("state") in ("done", "failed", "stopped"):
        return False
    return a.get("status") != "idle" or still(job) < LEFT


def holds(job, known):
    """Whether it uses its places. While its session waits for the user's answer, nothing runs."""
    a = session_of(place(job), known) or {}
    return owned(job, known) and a.get("status") != "waiting" and a.get("state") != "blocked"


def waits(job):
    return "since" in place(job) and not place(job).get("failed") and job.get("status") == "queued"


def then(job):
    """The step a job goes on from: it may have lost its session, and its places, half-way."""
    return place(job).get("then") or (job.get("status") if job.get("status") in AT_WORK else "build")


def order(job):
    return job.get("type") != "hotfix", place(job).get("since") or 0, job["id"]


def may_start(job):
    """A part starts only while its job goes on and what it is built against is there."""
    if not job.get("part"):
        return True
    import parts  # it uses this module too
    parent = next((j for _, j in board.every_job(board.home()) if j["id"] == job.get("parent")), None)
    return bool(parent) and any(r["id"] == job["id"] and r["start"] for r in parts.rows(parent))


def too_busy():
    """Whether this machine has more to do than it can carry, now and for some minutes already."""
    most = setting("load", 3)
    if not most:
        return False
    try:
        if min(os.getloadavg()[:2]) > most * (os.cpu_count() or 1):
            return True
    except OSError:
        pass
    if sys.platform != "darwin":
        return False
    try:
        out = subprocess.run(["/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level"], capture_output=True, text=True, timeout=5)
        return out.stdout.strip() == "4"  # 4: memory is critically short
    except (OSError, subprocess.TimeoutExpired):
        return False


def names(jobs):
    said = [board.code(j) for j in jobs]
    return said[0] if len(said) == 1 else ", ".join(said[:-1]) + " or " + said[-1]


def why_not(job, holders, ahead, busy):
    """What a job waits for, or None when it may build."""
    if busy:
        return "Starts when this computer is less busy"
    if ahead:
        return "Starts after " + board.code(ahead)
    if sum(need(j) for j in holders) + need(job) > total():
        return "Starts when %s is built" % names(holders)
    return None


def look():
    """Every job, and those that wait, in order. One whose start failed holds nobody up until it is tried again."""
    jobs = list(board.every_job(board.home()))
    queue = sorted((x for x in jobs if waits(x[1]) and place(x[1]).get("again", 0) <= time.time() and may_start(x[1])), key=lambda x: order(x[1]))
    return jobs, queue


def fresh(job_dir):
    return board.read_json(os.path.join(job_dir, "job.json"))


def want(job_dir, job):
    """Put a job, as it was read before, in the queue. One that was started since stays as it is."""
    with lock():
        now = fresh(job_dir)
        if waits(now) or place(now) != place(job) or now.get("status") != job.get("status"):
            return
        put(job_dir, status="queued", start=None, place={"since": place(now).get("since") or time.time(), "then": then(now)}, waiting_on=None, wait=None)


def drop(job_dir, waiting=False):
    """Take a job out of the queue; with waiting, only when no session was started for it."""
    with lock():
        job = fresh(job_dir)
        if place(job) and (waits(job) or not waiting):
            put(job_dir, place=None)


def parent_code(job, jobs):
    """The code to go on with: a part is started again from its job."""
    return board.code(next((j for _, j in jobs if job.get("part") and j["id"] == job.get("parent")), job))


def launch(job_dir, job, cwd):
    """Open a session that goes on with a job. (error, session id); a job that may be starting has the id ""."""
    error, sid = sessions.launch("/foundry:status " + board.code(job), cwd, () if job.get("parent") else sessions.ASKS_NOTHING)
    if sid is not None:
        put(job_dir, session={"session": sid, "at": time.time()}, start=None)
    return error, sid


def fill():
    """Start every waiting job there is room for: [(folder, whether it started, what to say)]."""
    said = []
    with lock():
        jobs, queue = look()
        begun = [x for x in jobs if x[1].get("status") == "queued" and "session" in place(x[1])]
        if not queue and not begun:
            return said
        known = sessions.everyone()
        if known is None:
            for d, j in queue:  # tried again the next time
                if j.get("wait") != UNKNOWN:
                    put(d, wait=UNKNOWN)
                said.append((d, None, "%s waits. %s" % (board.code(j), UNKNOWN)))
            return said
        for d, j in begun:
            if not owned(j, known):
                put(d, place=None, waiting_on="you", wait="Its session ended before it began: run /foundry:status " + parent_code(j, jobs))
        holders, ahead, busy = [j for _, j in jobs if holds(j, known)], None, bool(queue) and too_busy()
        for d, j in queue:
            wait = why_not(j, holders, ahead, busy)
            if wait:
                ahead = ahead or j
                if j.get("wait") != wait:
                    put(d, wait=wait)
                said.append((d, None, "%s waits. %s" % (board.code(j), wait)))
                continue
            error, sid = launch(d, j, os.path.expanduser(j["repo_path"]))
            if sid is None:
                n = place(j).get("tries", 0) + 1
                p = dict(place(j), tries=n, again=time.time() + 60 * 2 ** (n - 1))
                if n < TRIES:
                    put(d, place=p, wait="Could not be started, and is tried again")
                else:
                    put(d, place=dict(p, failed=True), waiting_on="you", wait="Could not be started: run /foundry:status " + parent_code(j, jobs))
                said.append((d, False, "%s did not start. %s" % (board.code(j), error)))
                break  # the next one would most likely fail the same way; it has its turn at the next look
            put(d, place={"session": sid, "at": time.time(), "then": then(j)}, wait=None, waiting_on=None)
            holders.append(j)
            said.append((d, True, "%s may still be starting. %s" % (board.code(j), error) if error else "%s started: claude attach %s" % (board.code(j), sid)))
    return said


def give_way(p, known):
    """A session that builds in the background, and all it runs, lets the user's own work go first."""
    a = session_of(p, known)
    if a and a.get("kind") == "background" and isinstance(a.get("pid"), int):
        with contextlib.suppress(OSError):
            if os.getpriority(os.PRIO_PROCESS, a["pid"]) < NICE:
                os.setpriority(os.PRIO_PROCESS, a["pid"], NICE)


def elsewhere(p, known):
    a = session_of(p, known) or {}
    return "Another open session has it" + (": claude attach " + a["id"] if a.get("id") else "")


def who(job_dir):
    job, known = fresh(job_dir), sessions.everyone()
    if owned(job, known) and not sessions.mine(place(job)):
        return 4, elsewhere(place(job), known)
    return 0, "No other session has it"


def take(job_dir, now=False):
    """(exit code, what to say): 0 it may build here, 3 it waits, 4 another session has it."""
    with lock():
        job = fresh(job_dir)
        if job.get("type") == "review" or job.get("children"):
            return 2, "%s builds nothing itself, so it needs no place" % board.code(job)
        known, p = sessions.everyone(), place(job)
        here = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
        own = "session" in p and (sessions.mine(p) or not p["session"])  # "": started, but nobody learned its id
        if not own and owned(job, known):
            return 4, elsewhere(p, known)
        # A job keeps its places from round to round; one that left them, or lost its session, asks again.
        if not (own and job.get("status") in AT_WORK + ("queued",)) and not now:
            jobs, queue = look()
            if not waits(job):
                p = {"since": time.time(), "then": then(job)}
            mine = dict(job, place=p)
            before = next((j for _, j in queue if j["id"] != job["id"] and order(j) < order(mine)), None)
            wait = why_not(job, [j for _, j in jobs if j["id"] != job["id"] and holds(j, known)], before, too_busy())
            if wait:
                put(job_dir, status="queued", start=None, place=p, waiting_on=None, wait=wait)
                return 3, "%s waits. %s" % (board.code(job), wait)
        p = {"session": here, "at": time.time()}
        put(job_dir, status=then(job), start=None, place=p, waiting_on=None, wait=None)
        give_way(p, known)
    return 0, "%s may build: it takes %s. Go on from %s, round %s" % (board.code(job), "one place" if need(job) == 1 else "%d places" % need(job), then(job), job.get("round") or 1)


def cmd_state():
    known = sessions.everyone()
    jobs, queue = look()
    holders = [j for _, j in jobs if holds(j, known)]
    print("%d of %d places taken%s" % (sum(need(j) for j in holders), total(), ", and this computer is too busy to start more" if too_busy() else ""))
    for j in holders:
        print("builds: %s %s, size %s" % (board.code(j), board.name(j), j.get("size") or "not given"))
    for _, j in queue:
        print("waits: %s %s, size %s. %s" % (board.code(j), board.name(j), j.get("size") or "not given", j.get("wait") or ""))


def main(argv):
    args = argv[2:]
    if argv[1:2] == ["take"] and len([a for a in args if a != "--now"]) == 1:
        code, said = take(os.path.abspath(os.path.expanduser([a for a in args if a != "--now"][0])), "--now" in args)
        print(said)
        sys.exit(code)
    elif argv[1:2] in (["who"], ["drop"]) and len(args) == 1:
        d = os.path.abspath(os.path.expanduser(args[0]))
        code, said = who(d) if argv[1] == "who" else (drop(d), "out of the queue")
        print(said)
        sys.exit(code or 0)
    elif argv[1:] == ["next"]:
        said = fill()
        print("\n".join(s for _, _, s in said) or "nothing waits to be built")
        sys.exit(1 if any(ok is False for _, ok, _ in said) else 0)
    elif argv[1:] == ["state"]:
        cmd_state()
    else:
        print(__doc__.strip())
        sys.exit(0 if argv[1:] in ([], ["-h"], ["--help"]) else 2)


if __name__ == "__main__":
    main(sys.argv)
