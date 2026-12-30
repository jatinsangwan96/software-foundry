#!/usr/bin/env python3
"""Post the finished review of a review job, and begin its next round (references/review-jobs.md).

  reviews.py posting [on|off]    whether a finished review is posted without asking. Off unless turned on
  reviews.py post <job folder> [--as COMMENT|REQUEST_CHANGES|APPROVE] [--leave 1,3]
                                 post it now: the review body and the line comments of decision.md, and
                                 nothing else in that file. --as and --leave carry the user's own choice

Without --as, a review is a comment or an approval, never a request for changes, which would block the
author until someone lifts it. An approval becomes a comment when the pull request's own checks are not
green, and on a draft, a fork or the poster's own pull request. A line comment outside the diff moves into the
body. Nothing is posted when the author has pushed since, or when the text holds what looks like a secret.
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import board  # noqa: E402
import repos  # noqa: E402

SECRET = re.compile(r"gh[opsur]_\w{20,}|github_pat_\w{20,}|xox[abeprs]-[\w-]{10,}|xapp-[\w-]{10,}|AKIA[0-9A-Z]{16}|sk-[\w-]{20,}|AIza[\w-]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY|"
                    r"\beyJ[\w-]{10,}\.eyJ[\w-]{10,}|\w+://[^\s/:@]+:[^\s/@]+@|(?:PRIVATE_KEY|SECRET|TOKEN|PASSWORD)\w*\s*[=:]\s*[\"']?[\w+/=-]{16,}")
COMMENT = re.compile(r"^\d+\.\s+`?([^\s`:]+(?: [^\s`:]+)*)`?:(\d+)(?:-(\d+))?:\s*(.*)$")


class Held(Exception):
    """Why a review was not posted, for the user."""


class Moved(Held):
    """The author pushed since the review was made."""


def posting():
    r = repos.read(os.path.join(board.home(), "settings.json")).get("reviews")
    return isinstance(r, dict) and r.get("post") is True


def gh(job, *args, body=None):
    """What GitHub answers, as JSON, with the account the repo's settings name."""
    env = dict(os.environ, GH_PROMPT_DISABLED="1", NO_COLOR="1")
    who = repos.read(os.path.join(os.path.expanduser(job.get("repo_path") or ""), ".claude", "foundry", "config.json")).get("account")
    try:
        if isinstance(who, str) and who:
            t = subprocess.run(["gh", "auth", "token", "-u", who], capture_output=True, text=True, timeout=20)
            if t.returncode:
                raise Held("the GitHub account %s is not signed in" % who)
            env["GH_TOKEN"] = t.stdout.strip()
        p = subprocess.run(["gh", "api", *args] + (["--input", "-"] if body is not None else []), input=json.dumps(body) if body is not None else None,
                           stdin=None if body is not None else subprocess.DEVNULL, capture_output=True, text=True, timeout=60, env=env)
    except (OSError, subprocess.TimeoutExpired):
        raise Held("GitHub could not be reached")
    try:
        out = json.loads(p.stdout)
    except ValueError:
        out = None
    if p.returncode or out is None:
        said = out.get("message") if isinstance(out, dict) else ""
        raise Held("GitHub refused: " + (said or (p.stderr.strip().splitlines() or ["no answer"])[-1])[:200])
    return out


def pull(job):
    return gh(job, "repos/%s/pulls/%s" % (job["remote"], job["pr"]["number"]))


def draft(job_dir):
    """(verdict, what is only for the user, the body, [(path, line, text)]) from decision.md."""
    try:
        with open(os.path.join(job_dir, "decision.md"), encoding="utf-8") as f:
            text = f.read()
    except OSError:
        raise Held("there is no decision.md")
    first, _, rest = text.lstrip().partition("\n")
    verdict = first.strip().replace(" ", "_").upper()
    if verdict not in ("COMMENT", "REQUEST_CHANGES", "APPROVE"):
        raise Held("decision.md does not begin with a verdict")
    parts = re.split(r"^## (.+?)\s*$", rest, flags=re.M)
    named = [(parts[i].strip().lower(), parts[i + 1].strip()) for i in range(1, len(parts) - 1, 2)]
    # The body may have headings of its own: it ends where the next part of the file begins.
    ends, body, lines, now = {"line comments", "dropped", "evidence"}, None, "", None
    for name, said in named:
        if name == "review body" or name in ends:
            now = name
            if name == "review body":
                body = said
            elif name == "line comments":
                lines = said
        elif now == "review body":
            body += "\n\n## %s\n\n%s" % (name.capitalize(), said)
    if not body or not body.strip():
        raise Held("decision.md has no review body")
    out = []
    for row in lines.splitlines():
        m = COMMENT.match(row)
        if m:
            out.append([m.group(1), int(m.group(3) or m.group(2)), m.group(4)])
        elif out and row.strip():
            out[-1][2] += "\n" + row.strip()
        elif row.strip() and not re.match(r"\(?(none|no )|-$", row.strip(), re.I):
            raise Held("a line comment could not be read: " + row.strip()[:80])
    credit = re.compile(r"\s*\((?:(?:security|code|ux|ui|compat|data)(?:,\s*|\s+and\s+)?)+\)\s*$")
    return verdict, parts[0].strip(), body.strip(), [(p, n, credit.sub("", t).strip()) for p, n, t in out]


def shown(job, base, head):
    """{path: lines of the new side a comment can stand on} in the diff GitHub shows."""
    tree = os.path.expanduser(job.get("worktree") or "")
    cache = {}

    def lines(path):
        if path not in cache:
            p = subprocess.run(["git", "-c", "core.fsmonitor=false", "-C", tree, "diff", "--no-ext-diff", "--no-textconv", "-U3", "origin/%s...%s" % (base, head), "--", path],
                               capture_output=True, text=True, errors="replace")
            cache[path] = set()
            for a, n in re.findall(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", p.stdout, re.M):
                cache[path].update(range(int(a), int(a) + int(n or 1)))
        return cache[path]
    return lines


def green(job, head):
    """Whether the pull request's own checks ran on this commit and all passed."""
    runs = gh(job, "repos/%s/commits/%s/check-runs?per_page=100" % (job["remote"], head)).get("check_runs") or []
    old = gh(job, "repos/%s/commits/%s/status" % (job["remote"], head))
    ok = all(r.get("status") == "completed" and r.get("conclusion") in ("success", "neutral", "skipped") for r in runs)
    return ok and (old.get("state") == "success" or not old.get("statuses")) and bool(any(r.get("conclusion") == "success" for r in runs) or old.get("statuses"))


def post(job_dir, chosen=None, leave=()):
    """Post the review of the job's current round. (event, number of line comments, address)."""
    job = repos.read(os.path.join(job_dir, "job.json"))
    if job.get("type") != "review" or job.get("status") != "post-review":
        raise Held("this job has no review to post now")
    n, pr = job.get("round") or 1, job["pr"]
    if next((r.get("id") for r in job.get("rounds") or [] if r.get("n") == n), None):
        raise Held("the review of this round is posted already")
    verdict, _, body, comments = draft(job_dir)
    comments = [c for k, c in enumerate(comments, 1) if k not in leave]
    now = pull(job)
    if now.get("state") != "open":
        raise Held("the pull request is " + ("merged" if now.get("merged") else "closed"))
    head = now["head"]["sha"]
    if head != pr.get("head"):
        raise Moved("the author pushed since this review was made")
    me = gh(job, "user")["login"]
    event = chosen or ("APPROVE" if verdict == "APPROVE" else "COMMENT")
    if now["user"]["login"] == me:  # GitHub takes nothing else on one's own
        event = "COMMENT"
    elif event == "APPROVE" and not chosen and (now.get("draft") or (now["head"].get("repo") or {}).get("full_name") != now["base"]["repo"]["full_name"] or not green(job, head)):
        event = "COMMENT"
    stands, here, moved = shown(job, now["base"]["ref"], head), [], []
    for path, line, text in comments:
        (here if line in stands(path) else moved).append((path, line, text))
    if moved:
        body += "\n\n**On lines outside this diff**\n\n" + "\n".join("- `%s:%d`: %s" % c for c in moved)
    if SECRET.search(body + "\n" + "\n".join(t for _, _, t in here)):
        raise Held("its text holds what looks like a key or a password")
    review = {"commit_id": head, "event": event, "body": body, "comments": [{"path": p, "line": k, "side": "RIGHT", "body": t} for p, k, t in here]}
    at = os.path.join(job_dir, "round-%d" % n)
    os.makedirs(at, exist_ok=True)
    with open(os.path.join(at, "review-post.json"), "w", encoding="utf-8") as f:
        json.dump(review, f, indent=2, ensure_ascii=False)
    where = "repos/%s/pulls/%s/reviews" % (job["remote"], pr["number"])
    # Posted, but not noted, by a try that was cut off: then it is there already.
    done = next((r for r in gh(job, where + "?per_page=100") if r["user"]["login"] == me and r.get("commit_id") == head and (r.get("body") or "").strip() == body.strip()), None)
    done = done or gh(job, "--method", "POST", where, body=review)
    say(job_dir, "status=posted", "waiting_on=other", "wait=Author's turn · #%s" % pr["number"], "--chip", str(n), "id=%s" % done["id"])
    return event, len(here), done.get("html_url") or pr["url"]


def say(job_dir, *changes):
    p = subprocess.run([sys.executable, os.path.join(HERE, "board.py"), "set", job_dir, *changes], capture_output=True, text=True)
    if p.returncode:
        raise Held("the job could not be updated: " + p.stderr.strip()[-200:])


# ---- the next round ----

def ask_again(job, by):
    """What to answer when someone asks for another look, and whether a new round is due."""
    now = pull(job)
    if now.get("state") != "open":
        return "That pull request is %s, so there is nothing left to review." % ("merged" if now.get("merged") else "closed"), False
    if now["head"]["sha"] == job["pr"].get("head"):
        return "There are no new commits since my last review. Push the changes, then ask me again here.", False
    due(job["source"], by)
    return "I will look at the new commits: round %d. It starts by itself when there is room, and I will say so here." % ((job.get("round") or 1) + 1), True


def due(ref, by=""):
    import autostart
    with autostart.change("rounds") as data:
        data[ref] = {"by": by}


def rounds_due():
    return repos.read(os.path.join(board.home(), "rounds.json"))


def begun(ref):
    import autostart
    with autostart.change("rounds") as data:
        data.pop(ref, None)


def main(argv):
    if argv[1:2] == ["posting"] and argv[2:] in ([], ["on"], ["off"]):
        if argv[2:]:
            import autostart
            with autostart.change("settings") as data:
                data["reviews"] = dict(data["reviews"] if isinstance(data.get("reviews"), dict) else {}, post=argv[2] == "on")
        print("on: a finished review is posted without asking" if posting() else "off: a finished review waits for the user's yes")
        return
    args, chosen, leave = argv[2:], None, ()
    if argv[1:2] == ["post"] and args:
        folder, args = args[0], args[1:]
        while args:
            a, v = args.pop(0), args.pop(0) if args else ""
            if a == "--as" and v in ("COMMENT", "REQUEST_CHANGES", "APPROVE"):
                chosen = v
            elif a == "--leave" and re.fullmatch(r"\d+(,\d+)*", v):
                leave = {int(x) for x in v.split(",")}
            else:
                sys.exit("reviews.py: not understood: " + a)
        try:
            event, count, url = post(os.path.expanduser(folder), chosen, leave)
        except Held as x:
            sys.exit("reviews.py: not posted: %s" % x)
        print("%s, with %d line comments: %s" % ({"APPROVE": "approved", "COMMENT": "commented", "REQUEST_CHANGES": "asked for changes"}[event], count, url))
        return
    print(__doc__.strip())
    sys.exit(0 if argv[1:] in ([], ["-h"], ["--help"]) else 2)


if __name__ == "__main__":
    main(sys.argv)
