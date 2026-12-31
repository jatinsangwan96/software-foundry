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


class Follow(Case):
    def setUp(self):
        super().setUp()
        self.queries, self.down, self.bad = [], False, set()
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
        if self.bad & {int(n) for _, _, n in found}:
            raise reviews.Held("no such repo")
        return {"data": {p: {"pullRequest": self.prs.get(int(n))} for p, _, n in found}}

    def pr(self, n=7, **more):
        self.prs[n] = p = dict({"state": "OPEN", "isDraft": False, "updatedAt": AT(0) + str(len(self.queries)), "headRefOid": "a", "baseRefName": "dev", "mergeable": "MERGEABLE", "author": {"login": "me"}, "commits": self.commit(3600), "reviews": LIST(), "comments": LIST(), "reviewThreads": LIST()}, **more)
        return p

    def commit(self, ago, checks="SUCCESS"):
        return LIST({"commit": {"committedDate": AT(ago), "statusCheckRollup": checks and {"state": checks}}})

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

    def stands(self, d):
        j = self.read(d)
        return j["status"], j["waiting_on"], j["wait"]

    def later(self, d, seconds):
        """As if the head had been seen that long ago."""
        path = os.path.join(self.home, "follow.json")
        k = repos.read(path)
        for x in k.values():
            x["head_at"] -= seconds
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
        for more in ({"reviews": LIST(SAY("bob", 7200, "", state="APPROVED"))},                    # before the last commit
                     {"reviews": LIST(SAY("me", 60, "", state="APPROVED"))},
                     {"reviews": LIST(SAY("stranger", 60, "", state="APPROVED"))},
                     {"reviews": LIST(SAY("bob", 90, "", state="APPROVED"), SAY("bob", 60, "", state="DISMISSED"))},
                     {"reviews": LIST(SAY("bob", 60, "", state="APPROVED"), SAY("cy", 60, "", state="CHANGES_REQUESTED"))},
                     {"reviews": LIST(SAY("bob", 60, "", state="APPROVED")), "commits": self.commit(3600, "PENDING")},
                     {"reviews": LIST(SAY("bob", 60, "", state="APPROVED")), "mergeable": "UNKNOWN"},
                     {"reviews": LIST(SAY("bob", 60, "", state="APPROVED")), "isDraft": True}):
            self.pr(**more)
            self.look()
            self.assertEqual(self.read(d)["status"], "pr", more)
            self.assertEqual(self.launched, [])
        self.pr(reviews=LIST(SAY("bob", 60, "", state="APPROVED")), mergeable="CONFLICTING")
        self.look()
        self.assertEqual(self.stands(d), ("pr", "you", "Approved, but it conflicts with dev · #7"))

    def test_an_approval_that_was_overtaken(self):
        d = self.own("merge")
        self.pr(headRefOid="b", commits=self.commit(10), reviews=LIST(SAY("bob", 60, "", state="APPROVED")))
        self.look()
        self.assertEqual(self.stands(d)[:2], ("pr", "other"))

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
        self.end()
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
        self.own()
        self.pr(comments=LIST(SAY("bob", 900)))
        self.look()
        self.end()
        self.pr(headRefOid="b", commits=self.commit(200), comments=LIST(SAY("bob", 900), SAY("bob", 300, "One more")))
        self.look()
        self.assertEqual(len(self.launched), 2)

    def test_failed_checks_once_for_each_commit(self):
        self.own()
        self.pr(commits=self.commit(3600, "FAILURE"))
        self.look()
        self.end()
        self.look()
        self.assertEqual(len(self.launched), 1)
        self.pr(headRefOid="b", commits=self.commit(60, "FAILURE"))
        self.look()
        self.assertEqual(len(self.launched), 2)

    def test_merged_or_closed_there(self):
        d = self.own("merge")
        self.pr(state="CLOSED")
        self.look()
        self.assertEqual(self.stands(d)[1:], ("you", "#7 was closed on GitHub without a merge"))
        self.pr(state="MERGED")
        self.look()
        self.look()
        self.assertEqual(len(self.launched), 1)

    def test_not_while_paused_or_at_work(self):
        d = self.own()
        self.pr(comments=LIST(SAY("bob", 600)))
        autostart.pause(True)
        self.look()
        autostart.pause(False)
        self.live["busy"] = {"id": "busy", "sessionId": "busy-1", "kind": "background", "state": "working"}
        self.board("set", d, 'session={"session": "busy", "at": %d}' % (time.time() - 99))
        self.look()
        self.assertEqual(self.launched, [])
        self.live["busy"]["state"] = "done"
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
        self.assertIsNone(answers.stop_of(d, self.read(d)))

    def test_or_left_to_the_user(self):
        d = self.own()
        board.write_json(os.path.join(d, "brief-comments.json"), {"summary": "x", "questions": [{"q": "Which?", "options": ["A", "B"]}]})
        self.board("set", d, "waiting_on=you")
        self.give("leave")
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": self.read(d)["session"]["session"] + "-0000"}):
            answers.take("001")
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
        for threads in ([thread(SAY("bob", 900)), thread()], [thread(SAY("bob", 60))], [thread(SAY("bob", 900), SAY("me", 800))]):
            self.pr(8, reviews=mine, reviewThreads=LIST(*threads))
            self.look()
            self.assertEqual(self.launched, [])
        self.pr(8, reviews=LIST(SAY("me", 5000, "x", state="COMMENTED"), SAY("me", 4000, "", state="APPROVED")), reviewThreads=LIST(thread(SAY("bob", 900))))
        self.look()
        self.assertEqual(self.launched, [])  # approved already
        self.pr(8, reviews=mine, reviewThreads=LIST(thread(SAY("bob", 900, "It is closed\n## in b.py")), thread(resolved=True)))
        for _ in range(2):
            self.look()
        self.assertEqual(len(self.launched), 1)
        with open(os.path.join(d, "round-2", "replies.md")) as f:
            self.assertIn("bob answered:\n> It is closed\n> ## in b.py", f.read())

    def test_never_its_own_commits(self):
        self.own(n=8)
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

    # -- GitHub --

    def test_one_query_for_all_and_details_only_of_what_changed(self):
        for n in range(20, 26):
            self.theirs(n)
            self.pr(n)
        self.look()
        self.assertEqual(len(self.queries), 2)
        self.look()
        self.assertEqual(len(self.queries), 3)

    def test_one_that_github_refuses_spoils_no_other(self):
        self.theirs(20)
        self.theirs(21)
        d = self.own(n=7)
        self.pr(7, reviews=LIST(SAY("bob", 60, "", state="APPROVED")))
        self.pr(21)
        self.bad = {20}
        self.look()
        self.assertEqual(self.read(d)["status"], "merge")
        n = len(self.queries)
        self.look()
        self.assertEqual(len(self.queries), n + 1)  # left alone for an hour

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
