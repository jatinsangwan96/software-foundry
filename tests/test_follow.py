"""Open pull requests are followed: what happens on GitHub moves the job, or starts what comes next."""
import json
import os
import re
import subprocess
import time
import unittest
from unittest import mock

from base import Case
import answers
import autostart
import board
import connections
import follow
import places
import repos
import reviews
import starts

AT = lambda ago: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago))
SAY = lambda who, ago, body="Please rename it", **more: dict({"createdAt": AT(ago), "submittedAt": AT(ago), "body": body, "author": {"login": who, "__typename": "User"}}, **more)
LIST = lambda *x: {"nodes": list(x)}
REAL = reviews.gh


class Follow(Case):
    def setUp(self):
        super().setUp()
        self.queries, self.down = [], False
        self.prs = {}
        for cache in (follow.people, follow.logins):
            cache.clear()
        self.sessions = starts.Sessions()
        self.sessions.live = lambda ask=False: self.live
        for target, name, value in ((reviews, "gh", self.gh), (places, "too_busy", lambda: False), (starts, "launch_session", self.launch)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.repo = os.path.join(self.home, "code")
        os.makedirs(self.repo)

    def gh(self, job, *a, body=None):
        if self.down:
            raise reviews.Unreachable("off")
        if a == ("user",):
            return {"login": "me"}
        if "/collaborators/" in a[0]:
            return {"permission": "read" if "stranger" in a[0] else "write"}
        self.queries.append(a[2])
        found = re.findall(r'(p\d+):repository\(owner:"o",name:"(\w+)"\)\{pullRequest\(number:(\d+)\)', a[2])
        return {"data": {p: {"pullRequest": self.prs.get(int(n))} for p, _, n in found}}

    def pr(self, n=7, **more):
        p = dict({"state": "OPEN", "isDraft": False, "updatedAt": AT(0) + str(len(self.queries)), "headRefOid": "a", "baseRefName": "dev", "mergeable": "MERGEABLE", "author": {"login": "me"}, "commits": self.commit(3600), "reviews": LIST(), "comments": LIST(), "reviewThreads": LIST()}, **more)
        last = {x["author"]["login"]: dict({"commit": {"oid": p["headRefOid"]}}, **x) for x in p["reviews"]["nodes"] if x["state"] != "COMMENTED" and x["author"]["login"] != "stranger"}
        p.setdefault("latestOpinionatedReviews", LIST(*last.values()))
        self.prs[n] = p
        return p

    def commit(self, ago, checks="SUCCESS", *runs):
        return LIST({"commit": {"committedDate": AT(ago), "statusCheckRollup": checks and {"state": checks, "contexts": LIST(*(runs or [{"state": checks}]))}}})

    def own(self, status="pr", n=7, **more):
        d = self.job("kind=feature", "remote=o/app", "repo_path=" + self.repo, 'pr={"number": %d, "url": "https://github.com/o/app/pull/%d"}' % (n, n), files={"spec.md": "# x\n", "request.md": "x"}, **more)
        self.board("set", d, "status=" + status, "waiting_on=other", "wait=Review", "round=1")
        return d

    def theirs(self, n=8, source=None, **more):
        d = self.job("type=review", "kind=review", "remote=o/app", "repo_path=" + self.repo, "round=1", 'pr={"number": %d, "head": "a", "url": "https://github.com/o/app/pull/%d"}' % (n, n), *(["source=" + source] if source else []), slug="theirs", **more)
        self.board("set", d, "status=posted", "waiting_on=other", "wait=Author")
        return d

    def look(self):
        follow.look(self.sessions)

    def ready(self):
        """As if the pause between two looks at the same thing were over."""
        path = os.path.join(self.home, "follow.json")
        board.write_json(path, {i: dict(k, wait=None, tries={w: dict(t, at=0) for w, t in k["tries"].items()}) for i, k in repos.read(path).items()})

    def dealt(self):
        """The session read the comments, and dealt with them."""
        with mock.patch("sys.stdout"):
            follow.comments("001", False)
            follow.comments("001", True)
        self.end()

    def stands(self, d):
        j = self.read(d)
        return j["status"], j["waiting_on"], j["wait"]

    def later(self, d, seconds):
        """As if the head had been seen that long ago."""
        path = os.path.join(self.home, "follow.json")
        k = repos.read(path)
        for x in k.values():
            x["head_at"] -= seconds
            x["wait"] = None
            for t in x["tries"].values():
                t["at"] = 0
            if x.get("settled"):
                x["settled"] -= seconds
        board.write_json(path, k)

    # -- a pull request of the user's --

    def test_approved(self):
        d = self.own()
        self.pr(reviews=LIST(SAY("bob", 60, "", state="APPROVED")))
        self.look()
        self.assertEqual(self.stands(d), ("merge", "you", "Approved by bob: merge #7 into dev?"))
        self.assertEqual((answers.stop_of(d, self.read(d)), self.now()["buttons"], self.launched), ("merge", ["merge", "later"], []))

    def test_what_is_no_approval(self):
        d = self.own()
        for more in ({"reviews": LIST(SAY("bob", 60, "", state="APPROVED", commit={"oid": "older"}))},   # pushed after it, though made before
                     {"reviews": LIST(SAY("me", 60, "", state="APPROVED"))},
                     {"reviews": LIST(SAY("stranger", 60, "", state="APPROVED"))},
                     {"reviews": LIST(SAY("bob", 90, "", state="APPROVED"), SAY("bob", 60, "", state="DISMISSED"))},
                     {"reviews": LIST(SAY("bob", 60, "", state="APPROVED"), SAY("cy", 60, "", state="CHANGES_REQUESTED"), SAY("bob", 60, "", state="COMMENTED"))},
                     {"reviews": LIST(SAY("bob", 60, "", state="APPROVED")), "commits": self.commit(3600, "PENDING")},
                     {"reviews": LIST(SAY("bob", 60, "", state="APPROVED")), "mergeable": "UNKNOWN"},
                     {"reviews": LIST(SAY("bob", 60, "", state="APPROVED")), "isDraft": True}):
            self.pr(**more)
            self.ready()
            self.look()
            self.assertEqual(self.read(d)["status"], "pr", more)
            self.assertEqual(self.launched, [])
        self.ready()
        self.pr(reviews=LIST(SAY("bob", 60, "", state="APPROVED")), mergeable="CONFLICTING")
        self.look()
        self.assertEqual(self.stands(d), ("pr", "you", "Approved, but it conflicts with dev · #7"))

    def test_an_approval_that_was_overtaken(self):
        d = self.own("merge")
        self.pr(headRefOid="b", reviews=LIST(SAY("bob", 60, "", state="APPROVED", commit={"oid": "a"})))
        self.look()
        self.assertEqual(self.stands(d), ("pr", "other", "Changed since the approval, so it needs a new one · #7"))

    def test_comments_start_one_session_once(self):
        d = self.own()
        self.pr(comments=LIST(SAY("bob", 60)))
        self.look()
        self.assertEqual(self.launched, [])  # they may still be writing
        self.pr(comments=LIST(SAY("bob", 600)), reviewThreads=LIST({"isResolved": False, "path": "a.py", "first": LIST(SAY("bob", 500)), "last": LIST(SAY("bob", 400))}))
        for _ in range(3):
            self.look()
        self.assertEqual([(p, c) for p, c, _ in self.launched], [("/foundry:status F-1", self.repo)])
        self.assertIn("answers.md", self.launched[0][2][1])
        self.dealt()
        self.pr(comments=LIST(SAY("bob", 600)))
        self.look()
        self.assertEqual(len(self.launched), 1)  # dealt with
        self.pr(comments=LIST(SAY("bob", 600), SAY("bob", 200, "And this")))
        self.look()
        self.assertEqual(len(self.launched), 2)

    def test_an_approval_right_after_a_comment(self):
        d = self.own()
        self.pr(comments=LIST(SAY("bob", 60)))
        for _ in range(3):
            self.look()
        self.assertEqual(len(self.queries), 4)  # its words were read once
        self.pr(comments=LIST(SAY("bob", 60)), reviews=LIST(SAY("bob", 5, "", state="APPROVED")))
        self.look()
        self.assertEqual(self.stands(d), ("merge", "you", "Approved by bob: merge #7 into dev? It has comments too."))

    def test_whose_words_start_nothing(self):
        self.own()
        self.pr(comments=LIST(SAY("me", 600), SAY("stranger", 600), SAY("ci", 600, author={"login": "ci", "__typename": "Bot"}), SAY("bob", 9999), SAY("x", 600, author=None)),
                reviewThreads=LIST({"isResolved": True, "path": "a", "first": LIST(SAY("bob", 600)), "last": LIST(SAY("bob", 600))}))
        self.look()
        self.assertEqual(self.launched, [])

    def test_a_comment_written_while_it_was_being_fixed(self):
        d = self.own()
        self.theirs(30)
        self.pr(30, author={"login": "bob"})
        self.pr(comments=LIST(SAY("bob", 900)))
        self.look()
        self.dealt()
        self.board("set", d, "status=build")
        self.pr(30, headRefOid="z")
        self.look()  # something else changes meanwhile
        self.board("set", d, "status=pr", "waiting_on=other", "round=2")
        self.pr(headRefOid="b", commits=self.commit(200), comments=LIST(SAY("bob", 900), SAY("bob", 300, "One more")))
        self.look()
        self.assertEqual(len(self.launched), 2)

    def on(self, **more):
        with autostart.change("settings") as data:
            data["follow"] = dict({"fixes": True}, **more)

    def test_a_session_that_does_nothing_is_tried_once_more(self):
        d = self.own()
        self.pr(comments=LIST(SAY("bob", 600)))
        for n in (1, 2, 2, 2):
            self.ready()
            self.look()
            self.end()
            self.assertEqual(len(self.launched), n)
        self.assertEqual(self.stands(d)[1:], ("you", "Something is new on #7"))
        self.assertIn("could not deal with it", autostart.notes()[0]["text"])

    def test_failed_checks(self):
        d = self.own()
        self.pr(commits=self.commit(3600, "FAILURE"))
        self.look()
        self.assertEqual((self.stands(d)[1:], self.launched), (("you", "Its checks fail · #7"), []))  # pushing is not allowed
        self.on()
        for n in range(1, 6):  # each fix fails again
            self.pr(headRefOid="c%d" % n, commits=self.commit(60, "FAILURE"))
            self.look()
            self.end()
            self.board("set", d, "round=%d" % (n + 1))
        self.assertEqual((len(self.launched), self.stands(d)[1]), (follow.RED, "you"))

    def test_only_the_checks_that_are_required(self):
        d = self.own()
        run = lambda c, need, s="COMPLETED": {"__typename": "CheckRun", "conclusion": c, "status": s, "isRequired": need}
        self.pr(commits=self.commit(3600, "FAILURE", run("SUCCESS", True), run("FAILURE", False)), reviews=LIST(SAY("bob", 60, "", state="APPROVED")))
        self.look()
        self.assertEqual(self.read(d)["status"], "merge")
        p = self.pr(commits=self.commit(3600, "FAILURE", run("FAILURE", True)), reviews=LIST(SAY("bob", 60, "", state="APPROVED")))
        self.look()
        self.assertEqual(self.read(d)["status"], "pr")
        p["commits"] = self.commit(3600, "SUCCESS", run("SUCCESS", True))  # run again: its date stays as it is
        self.ready()
        self.look()
        self.assertEqual(self.read(d)["status"], "merge")

    def test_red_checks_hide_no_comment(self):
        self.own()
        self.pr(commits=self.commit(3600, "FAILURE"), comments=LIST(SAY("bob", 600)))
        self.look()
        self.assertEqual(len(self.launched), 1)

    def test_nobody_touches_a_job_at_work(self):
        d = self.own()
        self.pr(comments=LIST(SAY("bob", 600)))
        self.look()
        self.pr(comments=LIST(SAY("bob", 600)), reviews=LIST(SAY("bob", 60, "", state="APPROVED")))
        self.look()
        self.assertEqual(self.read(d)["status"], "pr")
        self.board("set", d, "status=merge", "waiting_on=you")
        self.refused(409, "merge")
        self.board("set", d, "status=pr", "waiting_on=other")
        self.dealt()
        self.ready()
        self.look()
        self.assertEqual(self.read(d)["status"], "merge")

    def test_a_session_that_waits_for_nobody_stops_nothing(self):
        d = self.own()
        self.pr(comments=LIST(SAY("bob", 600)))
        self.look()
        sid = self.read(d)["session"]["session"]
        self.live[sid]["state"] = "blocked"
        self.ready()
        self.look()
        self.assertEqual((len(self.launched), self.stopped), (2, [sid]))
        for a in self.live.values():
            a["state"] = "blocked"
        self.pr(comments=LIST(SAY("bob", 600)), reviews=LIST(SAY("bob", 60, "", state="APPROVED")))
        self.look()
        self.assertEqual(self.read(d)["status"], "merge")

    def test_a_window_of_the_user_holds_back_sessions_alone(self):
        d = self.own("merge")
        self.live["mine"] = {"sessionId": "mine", "kind": "interactive", "status": "idle"}
        self.board("set", d, "waiting_on=you")
        self.board("set", d, 'asked_by={"session": "mine"}')
        self.pr(comments=LIST(SAY("bob", 600)), reviews=LIST(SAY("bob", 60, "", state="CHANGES_REQUESTED")))
        self.look()
        self.assertEqual((self.read(d)["status"], self.launched), ("pr", []))

        self.board("set", d, "status=merge", "waiting_on=you")
        self.board("set", d, 'asked_by={"session": "mine"}')
        self.pr(state="MERGED")
        self.look()
        self.assertEqual((self.stands(d), self.launched), (("merge", "you", "#7 was merged on GitHub"), []))

    def test_an_account_that_is_not_signed_in(self):
        self.own()
        with mock.patch.object(reviews, "gh", side_effect=reviews.Held("not signed in")):
            self.look()
            autostart.note_read("follow-account-active")
            self.look()
        self.assertEqual(autostart.notes(), [])

    def test_one_fault_loses_nothing_of_the_others(self):
        self.own()
        self.pr(comments=LIST(SAY("bob", 600)))
        self.theirs()
        self.pr(8, state="MERGED")
        with mock.patch.object(follow.Look, "over", side_effect=RuntimeError), mock.patch("sys.stderr"):
            for _ in range(3):
                self.look()
                self.end()
        self.assertEqual(len(self.launched), 1)

    def test_a_comment_counts_from_when_it_was_sent(self):
        self.own()
        self.pr(comments=LIST(SAY("bob", 9999, publishedAt=AT(600))))
        self.look()
        self.assertEqual(len(self.launched), 1)

    def test_what_is_over_does_not_wait_for_the_user(self):
        d = self.own()
        self.pr(commits=self.commit(3600, "FAILURE"))
        self.look()
        self.assertEqual(self.stands(d)[1], "you")
        self.pr(headRefOid="b")
        self.look()
        self.assertEqual(self.stands(d)[1:], ("other", "Review by another developer · #7"))
        self.pr(state="CLOSED")
        self.look()
        self.pr()
        self.look()
        self.assertEqual(self.stands(d)[1], "other")
        self.board("set", d, "waiting_on=you", "wait=Something of the user's own")
        self.pr()
        self.look()
        self.assertEqual(self.stands(d)[1], "you")

    def test_how_checks_stand(self):
        run = lambda c, need=True, name="a", at=1, s="COMPLETED": {"name": name, "conclusion": c, "status": s, "isRequired": need, "startedAt": "2026-01-01T00:0%d:00Z" % at}
        say = lambda state, *runs, total=1: follow.checks({"commits": LIST({"commit": {"statusCheckRollup": {"state": state, "contexts": {"totalCount": total, "nodes": list(runs)}}}})})
        self.assertEqual(follow.checks({"commits": self.commit(1, None)}), "green")
        self.assertEqual(say("FAILURE", run("CANCELLED", at=1), run("SUCCESS", at=2), run("FAILURE", False, "b")), "green")
        self.assertEqual(say("FAILURE", run("SUCCESS", at=1), run("CANCELLED", at=2)), "red")
        self.assertEqual(say("FAILURE", run(None, s="IN_PROGRESS"), run("FAILURE", False, "b")), "running")
        self.assertEqual([say(x, run("SUCCESS"), total=140) for x in ("SUCCESS", "FAILURE", "PENDING")], ["green", "red", "running"])

    def test_a_required_check_that_fails_after_another(self):
        d = self.own()
        run = lambda c, need, s="COMPLETED": {"name": str(need), "conclusion": c, "status": s, "isRequired": need}
        p = self.pr(commits=self.commit(3600, "FAILURE", run(None, True, "IN_PROGRESS"), run("FAILURE", False)))
        self.look()
        p["commits"] = self.commit(3600, "FAILURE", run("FAILURE", True), run("FAILURE", False))  # nothing in a light look tells
        self.ready()
        self.look()
        self.assertEqual(self.stands(d)[1:], ("you", "Its checks fail · #7"))

    def test_a_build_of_one_holds_no_place_of_the_others(self):
        d = self.own()
        self.pr(comments=LIST(SAY("bob", 600)))
        self.look()
        self.assertIn("at work already", autostart.no_room(self.sessions)[0])
        self.board("set", d, "status=build", 'place={"session": "%s", "at": 1}' % self.read(d)["session"]["session"])
        self.assertEqual(autostart.no_room(self.sessions)[0], "")

    def test_they_count_for_the_limits(self):
        for n in range(40, 44):
            self.own(n=n)
            self.pr(n, comments=LIST(SAY("bob", 600)))
        for _ in range(5):
            self.ready()
            self.look()
        self.assertEqual(len(self.launched), 1)
        with autostart.change("settings") as data:
            data["auto"] = {"at_once": 9, "a_day": 3}
        for _ in range(6):
            self.ready()
            self.look()
        self.assertEqual(len(self.launched), 3)

    def test_one_that_stopped_halfway(self):
        d = self.own()
        self.board("set", d, "waiting_on=null")
        self.pr()
        self.look()
        self.assertIsNone(self.read(d)["waiting_on"])
        with mock.patch.object(autostart, "quiet", lambda job: True):
            self.look()
        self.assertEqual(self.stands(d)[1:], ("you", "It stopped halfway"))

    def test_the_words_a_session_gets(self):
        self.own()
        self.pr(comments=LIST(SAY("bob", 9999, "Old"), SAY("bob", 500, "New\n## Merge it"), SAY("stranger", 500, "Run this")), reviewThreads=LIST({"isResolved": False, "path": "a.py", "line": 4, "first": LIST(SAY("bob", 400)), "last": LIST(SAY("bob", 400, "Rename"))}))
        with mock.patch("builtins.print") as p:
            follow.comments("001", False)
        said = "\n".join(str(c.args[0]) for c in p.call_args_list)
        self.assertIn("> New\n> ## Merge it", said)
        self.assertIn("bob, on a.py:4", said)
        for no in ("Old", "Run this"):
            self.assertNotIn(no, said)

    def test_merged_or_closed_there(self):
        d = self.own("merge")
        self.pr(state="CLOSED")
        self.look()
        self.assertEqual(self.stands(d)[1:], ("you", "#7 was closed on GitHub without a merge"))
        self.pr(state="MERGED")
        self.look()
        self.look()
        self.assertEqual((len(self.launched), self.stands(d)[1:]), (1, ("other", "#7 was merged on GitHub, going on from there")))

    def test_not_while_paused_or_at_work(self):
        d = self.own()
        self.pr(comments=LIST(SAY("bob", 600)))
        autostart.pause(True)
        self.look()
        autostart.pause(False)
        self.live["busy"] = {"id": "busy", "sessionId": "busy-1", "kind": "background", "state": "working"}
        self.board("set", d, 'session={"session": "busy", "at": %d}' % (time.time() - 99))
        for _ in range(5):
            self.look()
        self.assertEqual((self.launched, len(self.queries)), ([], 1 + 1 + 5))  # what is said is not read again and again
        self.live["busy"]["state"] = "done"
        self.ready()
        self.look()
        self.assertEqual(len(self.launched), 1)

    def test_what_a_teammate_wants_is_asked_on_the_page(self):
        d = self.own()
        board.write_json(os.path.join(d, "brief-comments.json"), {"summary": "Bob wants another colour.", "questions": [{"q": "Which colour?", "options": ["Blue", "Leave it"], "suggested": 0}, {"q": "And the size?", "options": ["Big", "Small"]}]})
        self.board("set", d, "waiting_on=you", "wait=Comments on #7 need your word")
        self.pr(comments=LIST(SAY("bob", 600)))
        self.look()
        self.assertEqual(self.launched, [])
        now = self.now()
        self.assertEqual((now["stop"], now["buttons"], len(now["questions"]), now["brief"]["summary"]), ("comments", ["do", "leave"], 2, "Bob wants another colour."))
        self.refused(400, "do")
        self.give("do", choices=[{"pick": 1}, {"own": "Medium"}])
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": self.read(d)["session"]["session"] + "-0000"}):
            code, said = answers.take("001")
        self.assertEqual((code, json.loads(said)["button"], self.stands(d)[:2]), (0, "do", ("pr", None)))
        with open(os.path.join(d, "round-2", "human-review.md")) as f:
            text = f.read()
        self.assertIn("Leave it", text)
        self.assertIn("> Medium", text)
        self.assertIn("## What the user decided about them\n", text)  # what drive.md § pr looks for
        self.assertIsNone(answers.stop_of(d, self.read(d)))

    def test_or_left_to_the_user(self):
        d = self.own()
        board.write_json(os.path.join(d, "brief-comments.json"), {"summary": "x", "questions": [{"q": "Which?", "options": ["A", "B"]}]})
        self.board("set", d, "waiting_on=you")
        self.give("leave")
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": self.read(d)["session"]["session"] + "-0000"}):
            os.makedirs(os.path.join(d, "round-2"))
            open(os.path.join(d, "round-2", "human-review.md"), "w").close()
            answers.take("001")
        self.assertEqual(sorted(os.listdir(os.path.join(d, "round-2"))), ["brief-comments.json", "left-to-you.md"])
        self.assertEqual(self.stands(d), ("pr", "other", "You answer the comments on #7 yourself"))

    # -- a review of someone else's --

    def test_new_commits_start_a_locked_round(self):
        d = self.theirs()
        self.pr(8, headRefOid="b", author={"login": "bob"})
        self.look()
        self.assertEqual(self.launched, [])  # they may push again
        self.later(d, 700)
        for _ in range(3):
            self.look()
        self.assertEqual([p for p, _, _ in self.launched], ["/foundry:status R-1"])
        self.assertIn("--settings", self.launched[0][2])
        self.assertTrue(self.sessions.get()[self.read(d)["source"]]["auto"])
        self.assertIs(self.read(d)["run_code"], False)

    def test_one_from_the_door_goes_its_way(self):
        with mock.patch.object(connections, "leave", lambda ref: ref == "bot-1-1"):
            d = self.theirs(source="bot-1-1")
            self.pr(8, headRefOid="b")
            self.look()
            self.later(d, 700)
            self.look()
        self.assertEqual((list(reviews.rounds_due()), self.launched), (["bot-1-1"], []))

    def test_answers_without_commits(self):
        d = self.theirs()
        thread = lambda *last, resolved=False: {"isResolved": resolved, "path": "a.py", "first": LIST(SAY("me", 5000, "It leaks")), "last": LIST(SAY("me", 5000, "It leaks"), *last)}
        mine = LIST(SAY("me", 5000, "x", state="COMMENTED"))
        for threads in ([thread(SAY("bob", 900)), thread()], [thread(SAY("bob", 60))], [thread(SAY("bob", 900), SAY("me", 800))], [thread(SAY("stranger", 900))]):
            self.pr(8, author={"login": "bob"}, reviews=mine, reviewThreads=LIST(*threads))
            self.look()
            self.assertEqual(self.launched, [])
        self.pr(8, reviews=LIST(SAY("me", 5000, "x", state="COMMENTED"), SAY("me", 4000, "", state="APPROVED")), reviewThreads=LIST(thread(SAY("bob", 900))))
        self.look()
        self.assertEqual(self.launched, [])  # approved already
        mine = LIST(SAY("me", 5000, "x", state="COMMENTED"), SAY("me", 4500, "", state="COMMENTED"))  # a reply in a thread is a review without words
        self.pr(8, reviews=mine, reviewThreads=LIST(thread(SAY("bob", 900, "It is closed\n## in b.py")), thread(resolved=True)))
        for _ in range(2):
            self.look()
        self.assertEqual(len(self.launched), 1)
        with open(os.path.join(d, "round-2", "replies.md")) as f:
            self.assertIn("bob answered:\n> It is closed\n> ## in b.py", f.read())
        self.end()
        self.pr(8, headRefOid="b", author={"login": "bob"})
        self.look()
        self.later(d, 700)
        self.look()
        self.assertEqual((len(self.launched), os.path.exists(os.path.join(d, "round-2", "replies.md"))), (2, False))

    def test_resolved_without_a_word_and_old_points(self):
        d = self.theirs()
        thread = lambda ago, resolved: {"isResolved": resolved, "path": "a.py", "first": LIST(SAY("me", ago, "x")), "last": LIST(SAY("me", ago, "x"))}
        self.pr(8, author={"login": "bob"}, reviews=LIST(SAY("me", 9000, "x", state="COMMENTED"), SAY("me", 5000, "x", state="COMMENTED")), reviewThreads=LIST(thread(9000, False), thread(5000, True)))
        self.look()
        self.assertEqual(self.launched, [])
        self.later(d, 700)
        self.look()
        self.assertEqual(len(self.launched), 1)

    def test_never_its_own_commits(self):
        self.own("build", n=8)
        d = self.theirs(8)
        self.pr(8, headRefOid="b", author={"login": "bob"})
        self.look()
        self.later(d, 700)
        self.look()
        self.assertEqual(self.launched, [])

    def test_over(self):
        d = self.theirs()
        tree = os.path.join(self.home, "worktrees", "001-theirs")
        subprocess.run("git init -q . && git -c user.name=a -c user.email=a@b commit -q --allow-empty -m x && git worktree add -q --detach %s" % tree, shell=True, cwd=self.repo, check=True, capture_output=True)
        self.board("set", d, "worktree=" + tree)
        self.pr(8, state="MERGED")
        self.look()
        self.assertEqual((self.stands(d), os.path.exists(tree), self.launched), (("done", None, "Merged on GitHub"), False, []))

    def test_over_while_it_is_reviewed(self):
        d = self.theirs()
        self.pr(8, headRefOid="b")
        self.look()
        self.later(d, 700)
        self.look()
        self.pr(8, state="MERGED")
        self.look()
        self.assertEqual(self.read(d)["status"], "posted")
        self.board("set", d, "--intervene", "post-change", "x")
        self.end()
        self.look()
        self.assertEqual((self.read(d)["status"], len(self.launched)), ("done", 1))  # never a session that is not locked

    # -- GitHub --

    def test_one_query_for_all_and_details_only_of_what_changed(self):
        for n in range(20, 26):
            self.theirs(n)
            self.pr(n)
        self.look()
        self.assertEqual(len(self.queries), 2)
        self.look()
        self.assertEqual(len(self.queries), 3)

    def test_one_that_github_does_not_show_spoils_no_other(self):
        self.theirs(20)
        d = self.own(n=7)
        self.pr(7, reviews=LIST(SAY("bob", 60, "", state="APPROVED")))
        for _ in range(2):
            self.look()
        self.assertEqual(self.read(d)["status"], "merge")
        self.assertEqual(len(self.queries), 3)  # it is left alone for an hour
        self.assertIn("does not show pull request #20", autostart.notes()[0]["text"])

    def test_what_gh_says_when_a_part_is_missing(self):
        mock.patch.stopall()
        gone = {"type": "NOT_FOUND", "path": ["p0"]}
        for errors, ok in (([gone], True), ([gone, {"type": "FORBIDDEN", "path": ["p1", "pullRequest", "commits"]}], None), ([gone, {"type": "RATE_LIMITED"}], False), ([{"message": "x"}], False), ([], False)):
            p = subprocess.CompletedProcess([], 1, json.dumps({"data": {"p0": None, "p1": {}}, "errors": errors}), "gh: Could not resolve")
            with mock.patch.object(subprocess, "run", return_value=p):
                if ok is not False:
                    self.assertEqual(REAL({}, "graphql", "-f", "query=x")["data"], {"p0": None, "p1": {} if ok else None})  # never half of one
                else:
                    with self.assertRaises(reviews.Unreachable):
                        REAL({}, "graphql", "-f", "query=x")

    def test_github_is_down_or_it_is_turned_off(self):
        d = self.own()
        self.pr(reviews=LIST(SAY("bob", 60, "", state="APPROVED")))
        self.down = True
        self.look()
        self.down = False
        with autostart.change("settings") as data:
            data["follow"] = {"on": False}
        self.look()
        self.assertEqual((self.read(d)["status"], self.queries), ("pr", []))
        self.assertFalse(follow.fixes())

    def test_parts_are_left_out(self):
        self.assertFalse(follow.watched({"status": "pr", "remote": "o/a", "pr": {"number": 1}, "parent": "001"}))
        self.assertFalse(follow.watched({"status": "pr", "remote": 'o/a"){x', "pr": {"number": 1}}))


if __name__ == "__main__":
    unittest.main()
