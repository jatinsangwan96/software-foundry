#!/usr/bin/env python3
"""Product questions that a review or a bug report raised: kept, and brought back once they are decided.

A change can depend on something no code settles: what users should be able to do. Such a point is easily lost once a
pull request is merged. The approver of a review and the writer of a bug report put it down apart (decision.md or spec.md
§ Product questions). It is kept in the job's product.json. door.py tells whoever asked for the job, which asks the
people and passes on what they decided; the user can decide it too: for a bug on the job's page, for a review with reviews.py decided. Once every question of a review is
settled, its next round starts and the decisions go into the review; for a bug the user hears it, since the job waits for
them. It has no command of its own.

product.json: {"questions": [{"id", "round", "text", "at", "asked": {"door", "at"}, "decision", "decided_at", "decided_by",
"in_review"}], "brought": {"round", "at", "tries"}}. in_review is the round whose review says what was decided. brought is
when the next round was asked for, after which one. Files of before 0.25.0 also hold what the Slack listener noted.
Several threads and commands change the file: only through change().
"""
import contextlib
import fcntl
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
import board  # noqa: E402
import connections  # noqa: E402
import repos  # noqa: E402

TRIES, AGAIN = 2, 1800  # how often a next round is asked for, and after how many seconds again when none began


def file(job_dir):
    return os.path.join(job_dir, "product.json")


def read(job_dir):
    return {"questions": [], "answers": [], **repos.read(file(job_dir))}


@contextlib.contextmanager
def change(job_dir):
    """The file, read, changed and written back while nobody else may. Never around a call that takes long."""
    with open(os.path.join(board.home(), "decisions.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = read(job_dir)
        before = repr(data)
        yield data
        if repr(data) != before:
            board.write_json(file(job_dir), data)


def first(text):
    return text.strip().split("\n")[0].strip()


def plain(text):
    return re.sub(r"\W+", " ", first(text)).strip().lower()


def written(job_dir):
    """The questions in the review's draft, or in the report of a bug, each with its example, options and suggestion."""
    review = repos.read(os.path.join(job_dir, "job.json")).get("type") == "review"
    try:
        with open(os.path.join(job_dir, "decision.md" if review else "spec.md"), encoding="utf-8") as f:
            m = re.search(r"^## Product questions[^\n]*\n(.*?)(?=^## |\Z)", f.read(), re.M | re.S | re.I)
    except OSError:
        m = None
    parts = re.split(r"^\d+\.\s+", m.group(1), flags=re.M)[1:] if m else []
    return ["\n".join(x.strip() for x in p.strip().split("\n") if x.strip())[:1500] for p in parts if p.strip() and not re.match(r"\W*(none|nothing|no (product )?questions?|n/?a)?\W*$", first(p), re.I)][:5]


def fresh(job_dir, n=None):
    """Those of them that no review named before. One that was noted for round n itself counts as fresh: the try that
    noted it was cut off, and the next one must write the same review."""
    known = {plain(q["text"]) for q in read(job_dir)["questions"] if n is None or q.get("round") != n}
    return [t for t in written(job_dir) if plain(t) not in known]


def taken(job_dir, n):
    """What was decided and no review before round n says. Only what was decided before the verdict was begun: it does
    not judge by anything later, so that is for the round after it."""
    try:
        drafted = min(os.path.getmtime(os.path.join(job_dir, "decision.md")), repos.read(os.path.join(job_dir, "job.json")).get("judged") or float("inf"))
    except OSError:
        return []
    return [q for q in read(job_dir)["questions"] if q.get("decision") and q.get("in_review") in (None, n) and (q.get("decided_at") or 0) <= drafted]


def note_down(job_dir, n, questions, said=()):
    """The review of round n is posted: keep its questions, and which decisions it says."""
    with change(job_dir) as data:
        for q in data["questions"]:
            if any(q["id"] == x["id"] and q.get("decision") == x["decision"] for x in said):
                q["in_review"] = n
        known = {plain(q["text"]) for q in data["questions"]}
        for t in questions:
            if plain(t) not in known:
                data["questions"].append({"id": len(data["questions"]) + 1, "round": n, "text": t, "at": time.time()})


def bug(job):
    return board.kind(job) == "bug" and not job.get("parent")


def every():
    """(folder, job, product.json) of each job that raised a question."""
    for d, job in board.every_job(board.home()):
        if (job.get("type") == "review" or bug(job)) and job.get("status") != "abandoned" and os.path.exists(file(d)):
            yield d, job, read(d)


def reported(job):
    """Whether the report of a bug is finished, and waits for the owner."""
    return bug(job) and job.get("status") == "plan" and job.get("waiting_on") == "you"


def collect(_=None):
    """Keep the questions of bug reports that are finished; those of a review are kept when it is posted."""
    for d, job in board.every_job(board.home()):
        new = fresh(d) if reported(job) else []
        if new:
            note_down(d, job.get("round") or 1, new)


def decide(job_dir, number, text, by="owner"):
    """What was decided: told through the door, on a bug's page, on the pull request, or in a meeting."""
    job = repos.read(os.path.join(job_dir, "job.json"))
    if bug(job):  # perhaps nobody has read the report yet
        note_down(job_dir, job.get("round") or 1, fresh(job_dir))
    with change(job_dir) as data:
        data.pop("brought", None)
        q = next((q for q in data["questions"] if q["id"] == number), None)
        if not q:
            sys.exit("reviews.py: this job has no product question %d" % number)
        q.update(decision=" ".join(text.split())[:400], decided_at=time.time(), in_review=None, decided_by=by)


def found(job_dir):
    """Note the answers the approver found on the pull request itself (decision.md § Answered on the pull request)."""
    with open(os.path.join(job_dir, "decision.md"), encoding="utf-8") as f:
        m = re.search(r"^## Answered on the pull request[^\n]*\n(.*?)(?=^## |\Z)", f.read(), re.M | re.S | re.I)
    with change(job_dir) as data:
        for number, text in re.findall(r"^(\d+)[.:]\s+(\S.*)$", m.group(1), re.M) if m else []:
            q = next((q for q in data["questions"] if q["id"] == int(number) and not q.get("decision")), None)
            if q:  # the verdict goes by it already
                q.update(decision=" ".join(text.split())[:400], decided_at=0, in_review=None)


def ready(job_dir):
    """Whether something was decided that no review says yet, and nothing is open any more."""
    qs = read(job_dir)["questions"]
    return any(q.get("decision") and not q.get("in_review") for q in qs) and all(q.get("decision") for q in qs)


def bring(_=None):
    """Bring what was decided to its pull request, by asking for the next round once. For one that is merged or closed
    there is no next round, and a bug waits for the owner anyway: then the owner is told. It goes by what is written
    down, so nothing is lost when a try fails."""
    import autostart
    import reviews
    for d, job, data in every():
        new = [q for q in data["questions"] if q.get("decision") and not q.get("in_review")]
        over, n = job.get("status") == "done", job.get("round") or 1
        if new and bug(job) and (over or ready(d)):
            autostart.note("product-%s-%s" % (job["id"], "-".join(str(q["id"]) for q in new)), "Decided about %s %s:\n%s\n%s" % (
                board.code(job), board.name(job), "\n".join("• " + q["decision"] for q in new), "Go on with it: /foundry:status " + board.code(job) if reported(job) else "The job has gone on already, so please check that it does this."))
            note_down(d, n, [], new)
            continue
        if bug(job):
            continue
        if not new or not over and (job.get("status") != "posted" or not ready(d)):
            continue
        last = data.get("brought") if isinstance(data.get("brought"), dict) and data["brought"].get("round") == n else {}
        if not over and last and (last["tries"] > TRIES or time.time() - last["at"] < AGAIN):  # asked for already; it may still begin
            continue
        try:
            over = over or reviews.pull(job).get("state") != "open"
        except reviews.Held:  # not now; the next look tries again
            continue
        if over:
            autostart.note("product-%s-%s" % (job["id"], "-".join(str(q["id"]) for q in new)), "The product people decided something about %s %s after its pull request was merged or closed, so no review says it. If the code should change, it needs a new request.\n%s\n%s" % (
                board.code(job), board.name(job), "\n".join("• " + q["decision"] for q in new), (job.get("pr") or {}).get("url") or ""))
            note_down(d, n, [], new)
            continue
        if not connections.leave(job.get("source")) or last.get("tries") == TRIES:  # nothing starts by itself, or it did not work out
            autostart.note("product-%s-%s-by-hand" % (job["id"], n), "The product questions of %s %s are decided. Bring it to the pull request with /foundry:status %s\n%s" % (
                board.code(job), board.name(job), board.code(job), "\n".join("• " + q["decision"] for q in new)))
            with change(d) as data:
                data["brought"] = {"round": n, "at": time.time(), "tries": TRIES + 1}
            continue
        if job["source"] not in reviews.rounds_due():
            reviews.due(job["source"])
        with change(d) as data:
            data["brought"] = {"round": n, "at": time.time(), "tries": 1 + (last.get("tries") or 0)}
