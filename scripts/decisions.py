#!/usr/bin/env python3
"""Product questions that a review or a bug report raised: kept, and brought back once they are decided.

A change can depend on something no code settles: what users should be able to do. Such a point is easily lost once a
pull request is merged. The approver of a review and the writer of a bug report put it down apart (decision.md or spec.md
§ Product questions). It is kept in the job's product.json. door.py tells whoever asked for the job, which asks the
people and passes on what they decided; the user can decide it too: for a bug on the job's page, for a review with reviews.py decided. Once every question of a review is
settled, its next round starts and the decisions go into the review; for a bug the user hears it, since the job waits for
them. It has no command of its own.

A question is asked once. settled.json, in the folder of each review and bug at work, holds what was decided or asked
lately in the repos that job may read; the agent names what it meets there under "Asked before", and only a reference that is
there now is believed. Such a question is kept with "same": it takes over the decision of the first one, whenever that
comes or changes, and is asked after all when the first one's job is dropped.

product.json: {"questions": [{"id", "round", "text", "at", "asked": {"door", "at"}, "decision", "decided_at", "decided_by",
"in_review", "same": [job id, question id]}], "brought": {"round", "at", "tries"}}. in_review is the round whose review says what was decided. brought is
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

LAG = 60               # settled.json may be this much behind (share() runs in the page server's round)
LATELY = 30 * 86400    # how long a question is not asked again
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


def listed(job_dir, title):
    """The numbered points under a heading of the review's draft, or of the report of a bug."""
    review = repos.read(os.path.join(job_dir, "job.json")).get("type") == "review"
    try:
        with open(os.path.join(job_dir, "decision.md" if review else "spec.md"), encoding="utf-8") as f:
            m = re.search(r"^## %s[^\n]*\n(.*?)(?=^## |\Z)" % title, f.read(), re.M | re.S | re.I)
    except OSError:
        m = None
    parts = re.split(r"^\d+\.\s+", m.group(1), flags=re.M)[1:] if m else []
    return ["\n".join(x.strip() for x in p.strip().split("\n") if x.strip())[:1500] for p in parts if p.strip() and not re.match(r"\W*(none|nothing|no (product )?questions?|n/?a)?\W*$", first(p), re.I)][:5]


def written(job_dir):
    """The questions to ask, each with its example, options and suggestion. One that is said to be asked before, and was not, is asked."""
    return listed(job_dir, "Product questions") + [t for t, q in before(job_dir) if not q]


REF = re.compile(r"[*`]*([A-Za-z]-?0*\d{1,6})\s+Q(\d{1,3})[*`]*\s*:[*`]*\s*(?=\S)")


def before(job_dir):
    """[(the question as it stands here, the one of elsewhere() it is the same as, or None)]"""
    said, known, out = listed(job_dir, "Asked before"), None, []
    for t in said:
        if known is None:
            known = {q["ref"]: q for q in elsewhere(repos.read(os.path.join(job_dir, "job.json")), unsure=True)}
        m = REF.match(t)
        out.append((t[m.end():] if m else t, known.get(ref(m.group(1), m.group(2))) if m else None))
    return out


def ref(code, number):
    m = re.fullmatch(r"([A-Za-z])-?0*(\d+)", code)
    return "%s-%d Q%d" % (m.group(1).upper(), int(m.group(2)), int(number)) if m else ""


def owner(job):
    """Whose repo a job is about, on GitHub: what one owner's people decided is not told in another's repo."""
    return str(job.get("remote") or (connections.origin(job["repo_path"]) if job.get("repo_path") else "")).lower().rpartition("/")[0]


private = {}   # {owner/name: (when it was looked up, what is_private() said)}


def is_private(job):
    """Whether a repo is private on GitHub: True or False, None when GitHub does not answer now, "refused" when it does not say."""
    import reviews
    remote = str(job.get("remote") or "").lower()
    at, said = private.get(remote, (0, None))
    if time.time() - at > (300 if said is None else 3600):
        try:
            said = reviews.gh(job, "repos/" + remote).get("private")
        except reviews.Unreachable:
            said = None
        except reviews.Held:
            said = "refused"
        private[remote] = (time.time(), said)
    return said


def reaches(one, job):
    """Whether what was decided in one job may be told in another, whose review goes to GitHub: never out of a private repo into a public one. None: not known now."""
    if str(one.get("remote")).lower() == str(job.get("remote")).lower() or is_private(job) is True or is_private(one) is False:
        return True
    return None if None in (is_private(job), is_private(one)) else False


def elsewhere(job, lately=LATELY, unsure=False):
    """What was decided lately, or was asked and can still be answered, in other jobs that this one may know of. One that came
    through the door knows only of what its own connection asked for and the user did not take over."""
    import door
    name, only, whose, out = connections.of(job.get("source")), connections.allowed(job.get("source")), owner(job), []
    for d, j in board.every_job(board.home()) if whose else ():
        if j["id"] == job.get("id") or not j.get("repo") or not (j.get("type") == "review" or bug(j)) or not os.path.exists(file(d)) or owner(j) != whose:
            continue
        if name is not None and not (door.sees(name, only, j) and door.written_by_it(name, j)):
            continue
        # Nobody answers what no program asked, what a dropped job asked, or what a program without a key asked.
        alive = j.get("status") != "abandoned" and connections.leave(j.get("source"))
        when = lambda q: q.get("found_at") or q.get("decided_at") or 0
        found = [q for q in read(d)["questions"] if not q.get("same") and (q.get("decision") or alive and ((q.get("asked") or {}).get("door") or q.get("first") and can_ask(j)))
                 and (lately is None or (when(q) or q.get("at") or 0) > time.time() - lately)]
        may = reaches(j, job) if found else False
        for q in found if may or may is None and unsure else ():
            out.append({"ref": ref(board.code(j), q["id"]), "repo": j["repo"], "question": q["text"], "decision": q.get("decision"), "decided_at": when(q), "of": [j["id"], q["id"]], "sure": bool(may)})
    return out


def can_ask(job):
    """Whether door.py would still tell a question of this job to whoever asked for it."""
    return reported(job) if bug(job) else job.get("status") not in ("done", "abandoned")


def share():
    """Put settled.json into the folder of each review and bug that is being worked on."""
    for d, job in board.every_job(board.home()):
        if not (job.get("type") == "review" or bug(job)) or job.get("status") in ("done", "abandoned") or job.get("waiting_on"):
            continue
        path, found = os.path.join(d, "settled.json"), elsewhere(job, unsure=True)
        now = {"questions": [{k: q[k] for k in ("ref", "repo", "question", "decision")} for q in found if q["sure"]]}
        if not all(q["sure"] for q in found) and os.path.exists(path):  # GitHub does not answer now; what was shown before still holds
            continue
        if now != repos.read(path) and (now["questions"] or os.path.exists(path)):
            board.write_json(path, now)


def follow():
    """Give each question that was asked before the decision of the first one, also when that is changed later. When this
    job may not know of the first one any more, or nobody can answer it there, it is asked here: once, however many waited."""
    instead = {}
    for d, job, data in every():
        if not any(q.get("same") for q in data["questions"]):
            continue
        seen, lost = {tuple(q["of"]): q for q in elsewhere(job, None, unsure=True)}, []
        with change(d) as data:
            for q in data["questions"]:
                key = tuple(q.get("same") or ())
                one = seen.get(key)
                if key and not one and not q.get("decision"):
                    if instead.get(key) in seen:
                        q["same"] = list(instead[key])
                    else:
                        del q["same"]
                        q["first"] = True
                        if can_ask(job):
                            instead[key] = (job["id"], q["id"])
                        else:
                            lost.append((job, q))
                elif one and one["sure"] and one["decision"] and (not q.get("decision") or q.get("decided_by") == "before") and q.get("decision") != one["decision"]:
                    data.pop("brought", None)
                    q.update(decision=one["decision"], decided_at=time.time(), decided_by="before", in_review=None)
        for job, q in lost:  # this work went on already, so nobody is asked any more
            import autostart
            autostart.note("product-%s-%d-open" % (job["id"], q["id"]), "%s %s waited for an answer that another job had asked for. That job was dropped, and this one has gone on without it:\n%s" % (board.code(job), board.name(job), first(q["text"])))


def fresh(job_dir, n=None):
    """Those of them that no review named before. One that was noted for round n itself counts as fresh: the try that
    noted it was cut off, and the next one must write the same review."""
    known = {plain(q["text"]) for q in read(job_dir)["questions"] if n is None or q.get("round") != n}
    return [t for t in written(job_dir) if plain(t) not in known]


def repeated(job_dir, n=None):
    """[(text, question of elsewhere())]: those of them that were asked before in another job, in the same way. A decision
    that came after the text was begun, or that GitHub does not let us tell now, counts as still open: follow() brings it."""
    at, asks = drafted(job_dir) - LAG, {plain(t) for t in listed(job_dir, "Product questions")}
    known = {plain(q["text"]) for q in read(job_dir)["questions"] if n is None or q.get("round") != n}
    return [(t, dict(q, decision=q["decision"] if q["sure"] and q["decided_at"] <= at else None)) for t, q in before(job_dir) if q and plain(t) not in known | asks]


def drafted(job_dir):
    """When the draft of a review or the report of a bug was begun: it does not go by anything later."""
    job = repos.read(os.path.join(job_dir, "job.json"))
    try:
        if job.get("type") == "review":
            return min(os.path.getmtime(os.path.join(job_dir, "decision.md")), job.get("judged") or float("inf"))
        return min(os.path.getmtime(os.path.join(job_dir, "spec.md")), job.get("specced") or float("inf"))
    except OSError:
        return 0


def taken(job_dir, n):
    """What was decided and no review before round n says. Only what was decided before the verdict was begun: it does
    not judge by anything later, so that is for the round after it."""
    at = drafted(job_dir)
    return [q for q in read(job_dir)["questions"] if q.get("decision") and q.get("in_review") in (None, n) and (q.get("decided_at") or 0) <= at]


def note_down(job_dir, n, questions, said=(), again=()):
    """The review of round n is posted: keep its questions, and which decisions it says. again: those of repeated(), which it says too."""
    with change(job_dir) as data:
        for q in data["questions"]:
            if any(q["id"] == x["id"] and q.get("decision") == x["decision"] for x in said):
                q["in_review"] = n
        known = {plain(q["text"]) for q in data["questions"]}
        for t in questions:
            if plain(t) not in known:
                data["questions"].append({"id": len(data["questions"]) + 1, "round": n, "text": t, "at": time.time()})
        for t, q in again:
            if plain(t) not in known:
                data["questions"].append(dict({"id": len(data["questions"]) + 1, "round": n, "text": t, "at": time.time(), "same": q["of"]},
                                              **({"decision": q["decision"], "decided_at": time.time(), "decided_by": "before", "in_review": n} if q["decision"] else {})))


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
        new, again = (fresh(d), repeated(d)) if reported(job) else ([], [])
        if new or again:
            note_down(d, job.get("round") or 1, new, again=again)
    follow()
    share()


def decide(job_dir, number, text, by="owner"):
    """What was decided: told through the door, on a bug's page, on the pull request, or in a meeting."""
    job = repos.read(os.path.join(job_dir, "job.json"))
    if bug(job):  # perhaps nobody has read the report yet
        note_down(job_dir, job.get("round") or 1, fresh(job_dir), again=repeated(job_dir))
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
                q.update(decision=" ".join(text.split())[:400], decided_at=0, found_at=time.time(), in_review=None)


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
