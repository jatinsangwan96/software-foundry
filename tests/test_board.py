import unittest

from base import Case


class History(Case):
    def test_every_change_of_status_is_kept(self):
        d = self.job()
        self.board("set", d, "status=plan", "waiting_on=you")
        self.board("set", d, "wait=Approve the plan")
        self.assertEqual([h["status"] for h in self.read(d)["history"]], ["intake", "plan"])

    def test_a_job_from_before_gets_one(self):
        import json, os
        d = self.job()
        j = self.read(d)
        del j["history"], j["asked_by"]
        with open(os.path.join(d, "job.json"), "w") as f:
            json.dump(j, f)
        self.board("set", d, "status=spec")
        self.assertEqual([h["status"] for h in self.read(d)["history"]], ["spec"])

    def test_who_brought_it_to_its_stop(self):
        d = self.job()
        self.board("set", d, "status=plan", "waiting_on=you", session="abc")
        self.assertEqual(self.read(d)["asked_by"]["session"], "abc")
        self.board("set", d, "wait=x", session="other")
        self.assertEqual(self.read(d)["asked_by"]["session"], "abc")
        self.board("set", d, "status=build", "waiting_on=null")
        self.assertIsNone(self.read(d)["asked_by"])


if __name__ == "__main__":
    unittest.main()
