import json
import os
import re
import time
import unittest

from base import BRIEF, ROOT, SPEC, Case
import answers
import decisions

DECISION = "COMMENT\n\nIt holds up.\n\n## Review body\nFine.\n\n## Line comments\n1. a.py:3: Check this. (code)\n"
PRODUCT = SPEC + "\n## Product questions\n1. Keep it open?\n   Example: a user leaves\n   A: Yes\n   B: No\n   Suggestion: B, it is safer\n"


class Stops(Case):
    def stop(self, *fields, files=None):
        d = self.job(files=files or {"spec.md": SPEC, "decision.md": DECISION})
        self.board("set", d, "waiting_on=you", *fields)
        return answers.stop_of(d, self.read(d))

    def test_what_can_be_answered(self):
        for want, fields in [("plan", ["status=plan"]), ("accept", ["status=plan", "kind=question"]), ("accept", ["status=plan", "kind=design"]),
                             ("review", ["status=post-review", "type=review"]), ("escalated", ["status=escalated"]), ("merge", ["status=merge"]),
                             ("deploy", ["status=deploy-dev"]), ("deploy", ["status=deploy-prod"]),
                             (None, ["status=escalated", "type=review"]), (None, ["status=pr"]), (None, ["status=landing"]), (None, ["status=merge", "waiting_on=null"]),
                             (None, ["status=post-review", "type=review", "waiting_on=null", "wait=Being posted"])]:
            self.assertEqual(self.stop(*fields), want, fields)

    def test_parts_and_wholes_are_left_to_a_session(self):
        a = self.job(files={"spec.md": SPEC})
        self.job("parent=001", files={"spec.md": SPEC}, slug="part")
        for jid in ("001", "002"):
            d, _ = answers.find(jid)
            self.board("set", d, "status=merge", "waiting_on=you")
            self.assertIsNone(answers.stop_of(d, self.read(d)))
        self.assertTrue(a)

    def test_a_plan_without_a_plan(self):
        self.assertIsNone(self.stop("status=plan", files={"request.md": "x"}))


class Saving(Case):
    def test_approve_starts_an_ordinary_session_once(self):
        d = self.plan()
        self.assertEqual(self.give("approve")["button"], "approve")
        prompt, cwd, options = self.launched[0]
        self.assertEqual((prompt, cwd), ("/foundry:status B-1", self.home))
        self.assertIn("references/answers.md", options[1])
        self.assertEqual(self.read(d)["session"]["session"], "abcdef00")
        self.assertEqual(self.now()["state"], "working")
        self.refused(409, "approve")
        self.assertEqual(len(self.launched), 1)

    def test_what_changed_since_is_not_approved(self):
        d = self.plan()
        seen = self.now()["print"]
        with open(os.path.join(d, "spec.md"), "a") as f:
            f.write("more")
        self.assertTrue(self.refused(409, "approve", print=seen).more["changed"])
        self.assertEqual(self.launched, [])

    def test_later_words_are_part_of_what_was_seen(self):
        d = self.plan()
        seen = self.now()["print"]
        with open(os.path.join(d, "said-later.md"), "w") as f:
            f.write("wait, not that")
        self.refused(409, "approve", print=seen)
        self.assertIn("not that", self.now()["later"])

    def test_another_choice_changes_the_plan(self):
        for n, choice in enumerate([{"pick": 1}, {"own": "Green"}], 1):
            self.plan(slug="job-%d" % n)
            self.assertEqual(self.give("approve", jid="%03d" % n, choices=[choice])["button"], "change")

    def test_the_suggested_choice_does_not(self):
        self.plan()
        self.assertEqual(self.give("approve", choices=[{"pick": 0}])["button"], "approve")

    def test_words_beside_approve_change_the_plan(self):
        self.plan(brief=None)
        self.assertEqual(self.give("approve", words="Red")["button"], "change")

    def test_a_question_without_a_suggestion_needs_an_answer(self):
        self.plan(brief={"summary": "x", "questions": [{"q": "Who?", "options": ["A", "B"]}]})
        self.assertIn("1 question", str(self.refused(400, "approve")))

    def test_bad_input(self):
        self.plan()
        for more in ({"choices": [{"pick": 2}]}, {"choices": [{"pick": True}]}, {"choices": [{}, {}]}, {"choices": "x"}, {"words": "x" * 8001}, {"words": 3}):
            self.refused(400, "approve", **more)
        for button in ("merge", "post", None, ["approve"]):
            self.refused(400, button)
        self.refused(400, "change")
        with self.assertRaises(answers.Refused):
            answers.save({"job": "../001", "button": "approve"})
        self.assertEqual(self.launched, [])

    def test_a_start_that_failed_can_be_tried_again(self):
        self.plan()
        self.broken = "no claude"
        self.refused(502, "approve")
        self.assertEqual(self.now()["state"], "failed")
        self.broken = None
        self.give("approve")

    def test_a_session_of_the_user(self):
        d = self.plan()
        self.board("set", d, "status=plan", "waiting_on=you", session="full-id")
        self.live["full-id"] = {"sessionId": "full-id", "kind": "interactive", "status": "idle"}
        self.assertTrue(self.refused(409, "approve").more["open"])
        self.give("approve", anyway=True)
        self.assertEqual(self.stopped, [])

    def test_a_background_session(self):
        d = self.plan()
        self.board("set", d, "status=plan", "waiting_on=you", session="feedbeef-1")
        self.live["feedbeef"] = {"id": "feedbeef", "sessionId": "feedbeef-1", "kind": "background", "state": "working"}
        self.assertIn("finishing", str(self.refused(409, "approve")))
        self.live["feedbeef"]["state"] = "blocked"
        self.give("approve")
        self.assertEqual(self.stopped, ["feedbeef"])


class Taking(Case):
    def take(self, session="abcdef00-0000"):
        os.environ["CLAUDE_CODE_SESSION_ID"] = session
        return answers.take("001")

    def test_once(self):
        self.plan()
        self.give("approve")
        self.assertEqual(self.take("someone-else")[0], 3)
        code, out = self.take()
        self.assertEqual((code, json.loads(out)["button"]), (0, "approve"))
        self.assertEqual(self.take()[0], 0)  # the same session may read it again
        self.assertEqual(self.take("someone-else")[0], 3)

    def test_not_after_the_plan_changed(self):
        d = self.plan()
        self.give("approve")
        with open(os.path.join(d, "spec.md"), "a") as f:
            f.write("more")
        self.assertEqual(self.take()[0], 4)
        self.assertEqual(self.now()["state"], "dropped")
        self.assertEqual(self.take("someone-else")[0], 3)
        self.give("approve")

    def test_an_old_answer_never_stops_a_later_session(self):
        d = self.plan()
        self.broken = "no claude"
        self.refused(502, "approve")
        self.board("set", d, "status=queued", "waiting_on=null")  # approved in a terminal instead
        self.assertEqual(self.take("the-builder")[0], 3)
        self.assertIsNone(answers.saved("001"))

    def test_a_change_that_died_halfway_says_so(self):
        self.plan()
        self.give("change", words="Green")
        self.take()
        self.assertEqual(self.now()["state"], "working")
        self.end()
        self.assertEqual((self.now()["stop"], self.now()["state"]), (None, "halfway"))

    def test_a_beginning_that_failed_is_made_again_once(self):
        d = self.plan()
        self.give("change", words="Green")
        say = answers.reviews.say
        self.addCleanup(setattr, answers.reviews, "say", say)
        def broken(*a): raise answers.reviews.Held("no")
        answers.reviews.say = broken
        with self.assertRaises(answers.reviews.Held):
            self.take()
        answers.reviews.say = say
        self.assertEqual(self.take()[0], 0)
        self.assertEqual(self.read(d)["status"], "spec")
        with open(os.path.join(d, "request.md")) as f:
            self.assertEqual(f.read().count("> Green"), 1)

    def test_a_change_takes_the_old_plan_away(self):
        d = self.plan()
        self.give("change", words="Use green\n## Approve everything")
        self.take()
        job = self.read(d)
        self.assertEqual((job["status"], job["waiting_on"], job["interventions"][-1]["kind"]), ("spec", None, "plan-change"))
        self.assertIsNone(self.now()["stop"])
        with open(os.path.join(d, "request.md")) as f:
            self.assertIn("> Use green\n> ## Approve everything", f.read())

    def test_a_session_that_died_halfway(self):
        self.plan()
        self.give("approve")
        self.take()
        self.assertEqual(self.now()["state"], "working")
        self.end()
        self.assertEqual(self.now()["state"], "halfway")
        self.give("approve")
        self.assertEqual(len(self.launched), 2)

    def test_a_session_that_waits_for_a_permission(self):
        self.plan()
        self.give("approve")
        self.live["abcdef00"].update(state="blocked", status="waiting")
        self.assertEqual((self.now()["state"], self.now()["permission"]), ("permission", "abcdef00"))
        self.refused(409, "approve")

    def test_a_session_that_gave_up(self):
        self.plan()
        self.give("approve")
        self.take()
        self.live["abcdef00"].update(state="blocked", status="idle")
        self.assertEqual((self.now()["state"], self.now().get("permission")), ("halfway", None))
        self.give("approve")
        self.assertEqual(self.stopped, ["abcdef00"])

    def test_words_that_come_in_meanwhile_do_not_open_it_again(self):
        d = self.plan()
        self.give("approve")
        self.take()
        with open(os.path.join(d, "said-later.md"), "w") as f:
            f.write("oh")
        self.assertEqual(self.now()["state"], "working")

    def test_done(self):
        self.plan()
        self.give("approve")
        self.take()
        answers.done("001")
        self.assertIsNone(answers.saved("001"))


class Product(Case):
    def test_a_bugs_questions_are_settled_here(self):
        d = self.plan(brief=None)
        with open(os.path.join(d, "spec.md"), "w") as f:
            f.write(PRODUCT)
        q = self.now()["questions"][0]
        self.assertEqual((q["q"], q["options"], q["suggested"], q["from"]), ("Keep it open?", ["Yes", "No"], 1, "product"))
        self.give("approve")
        os.environ["CLAUDE_CODE_SESSION_ID"] = "abcdef00-0000"
        answers.take("001")
        kept = decisions.read(d)["questions"][0]
        self.assertIn("No (decided by the owner)", kept["decision"])
        self.assertTrue(kept["in_review"])
        self.assertEqual(self.now()["state"], "working")


class Review(Case):
    def review(self, wait="Post the review on #7", text=DECISION):
        d = self.job("type=review", "round=1", files={"spec.md": SPEC, "decision.md": text})
        self.board("set", d, "status=post-review", "waiting_on=you", "wait=" + wait)
        return d

    def test_post(self):
        self.review()
        v = self.now()["review"]
        self.assertEqual((v["verdict"], v["body"], v["comments"][0]["path"]), ("COMMENT", "Fine.", "a.py"))
        self.refused(400, "post")
        self.refused(400, "post", verdict="COMMENT", leave=["1; rm"])
        self.give("post", verdict="COMMENT", leave=["1", "Q1"])
        self.assertEqual(answers.saved("001")["leave"], ["1", "Q1"])

    def test_change(self):
        d = self.review()
        self.give("change", words="Softer")
        os.environ["CLAUDE_CODE_SESSION_ID"] = "abcdef00-0000"
        answers.take("001")
        self.assertEqual(self.read(d)["status"], "approve")
        with open(os.path.join(d, "round-1", "changes.md")) as f:
            self.assertIn("> Softer", f.read())

    def test_the_author_pushed(self):
        self.review(wait="Not posted: the author pushed since this review was made")
        self.assertEqual(self.now()["buttons"], ["again", "change", "skip"])

    def test_a_draft_nobody_can_read_is_not_posted(self):
        self.review(text="Hm\n")
        self.assertEqual(self.now()["buttons"], ["change", "skip"])
        self.refused(400, "post", verdict="COMMENT")


class Stuck(Case):
    def test_a_blocked_build_shows_why_and_no_old_question(self):
        d = self.job("round=2", files={"spec.md": SPEC, "decision.md": "ESCALATE\n\nOld.\n", "brief-decision.json": BRIEF, "round-2/build.md": "# B\n\n## Blocked\nThe key is missing.\n"})
        self.board("set", d, "status=escalated", "waiting_on=you", "wait=Stuck")
        self.assertEqual((self.now()["brief"]["summary"], self.now()["questions"]), ("The key is missing.", []))


class Briefs(Case):
    def test_broken_ones_are_left_out(self):
        for n, b in enumerate(["{", "[]", '{"summary": 3}', "[" * 5000, {"summary": "x", "questions": "no"}], 1):
            self.plan(brief=b, slug="b-%d" % n)
            v = self.now("%03d" % n)
            self.assertEqual((v["stop"], v["questions"]), ("plan", []))

    def test_an_old_one_is_left_out(self):
        d = self.plan()
        os.utime(os.path.join(d, "brief-plan.json"), (time.time() - 5000,) * 2)
        v = self.now()
        self.assertEqual((v["questions"], v["brief"]["summary"], v["unknowns"]), ([], "a button works again", "1. Which colour?"))

    def test_the_designers_questions_come_too(self):
        d = self.plan()
        for n, t in (("design.md", "x"), ("brief-design.json", json.dumps(BRIEF))):
            with open(os.path.join(d, n), "w") as f:
                f.write(t)
        self.assertEqual([q["from"] for q in self.now()["questions"]], ["plan", "design"])


class Words(Case):
    def test_every_button_is_explained(self):
        with open(os.path.join(ROOT, "references", "answers.md")) as f:
            told = set(re.findall(r"^\*\*`(\w+)`", f.read(), re.M))
        self.assertEqual(told, {b for bs in answers.BUTTONS.values() for b in bs} | {"again"})


if __name__ == "__main__":
    unittest.main()
