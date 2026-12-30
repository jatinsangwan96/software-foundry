import json
import os
import time
import unittest

from base import Case
import autostart
import locked


class Round(Case):
    def test_a_stop_reached_again_is_told_again(self):
        d = self.plan()
        first = autostart.stop(self.read(d))
        self.assertEqual(first, "you:001:plan:0")  # the key of versions before this one, so nothing is told twice
        self.board("set", d, "status=spec", "waiting_on=null")
        self.board("set", d, "status=plan", "waiting_on=you")
        self.assertNotEqual(autostart.stop(self.read(d)), first)

    def test_the_newest_session_counts(self):
        job, entry = {"session": {"session": "a", "at": 10}}, {"session": "b", "at": 20}
        self.assertEqual(autostart.held(job, job, entry)["session"], "b")
        entry["at"] = 5
        self.assertEqual(autostart.held(job, job, entry)["session"], "a")
        self.assertEqual(autostart.held(job, {}, {"session": "b", "at": 20})["session"], "a")
        self.assertEqual(autostart.held({}, {}, None), None)

    def test_the_owner_hears_of_a_plan_that_came_back(self):
        d = self.job("kind=bug", "source=x-1", files={"spec.md": "x"})
        self.board("set", d, "status=plan", "waiting_on=you", "wait=Approve the plan")
        with open(os.path.join(self.home, "sessions.json"), "w") as f:
            json.dump({"x-1": {"session": "s1", "at": time.time() - 900, "error": None, "auto": True}}, f)
        import starts
        told = lambda: [k for _, k, who, _ in autostart.news(starts.Sessions(), {}) if who == "owner"]
        self.assertEqual(told(), ["you:001:plan:0"])
        with open(os.path.join(self.home, "told.json"), "w") as f:
            json.dump({"x-1": told()}, f)
        self.assertEqual(told(), [])
        self.board("set", d, "status=spec", "waiting_on=null")
        self.board("set", d, "status=plan", "waiting_on=you", "wait=Approve the changed plan")
        self.assertEqual(told(), ["you:001:plan:0:again2"])

    def test_a_locked_session_never_sees_answers(self):
        fs, at = locked.settings("x-1")["sandbox"]["filesystem"], os.path.join(self.home, "answers")
        self.assertIn(at, fs["denyRead"])
        self.assertIn(at, fs["denyWrite"])


if __name__ == "__main__":
    unittest.main()
