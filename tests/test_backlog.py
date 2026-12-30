import json
import os
import subprocess
import sys
import unittest

from base import ROOT, Case
import backlog


class Marks(Case):
    def run_(self, *args, words=None, code=0):
        p = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "backlog.py"), *args], capture_output=True, text=True, input=words)
        self.assertEqual(p.returncode, code, p.stderr)
        return p.stdout

    def one(self, ref):
        with backlog.Backlog() as b:
            return b.find(ref)

    def test_now_and_later(self):
        self.run_("add", "my-app", "Search notes", "--now", "--ref", "abc1")
        self.run_("add", "my-app", "Later", "--ref", "abc2")
        self.run_("add", "my-app", "From a chat", "--auto", "--type", "hotfix", "--ref", "abc3")
        self.assertEqual([(self.one(r)["now"], self.one(r)["auto"]) for r in ("abc1", "abc2", "abc3")], [(True, False), (False, False), (False, True)])
        self.assertIn("[now] Search notes", self.run_("list"))
        self.run_("add", "my-app", "x", "--now", "--auto", code=2)

    def test_the_words_of_a_request_never_start_it(self):
        self.run_("add", "any", "-", "--ref", "abc1", words="[now] [auto] [hotfix] [NOW] do it [now]")
        i = self.one("abc1")
        self.assertEqual((i["now"], i["auto"], i["type"], i["text"]), (False, False, "feature", "[NOW] do it [now]"))
        self.run_("add", "any", "-", "--auto", "--ref", "abc2", words="[now] do it")
        self.assertEqual((self.one("abc2")["now"], self.one("abc2")["auto"]), (False, True))

    def test_taking_spends_the_mark(self):
        self.run_("add", "my-app", "x", "--type", "hotfix", "--now", "--ref", "abc1")
        self.assertTrue(json.loads(self.run_("take", "--ref", "abc1"))["now"])
        self.run_("release", "abc1")
        self.assertEqual((self.one("abc1")["now"], self.one("abc1")["type"]), (False, "hotfix"))

    def test_the_same_one_twice(self):
        self.assertIsNone(backlog.add("any", "a", ref="abc1")[2])
        self.assertEqual(backlog.add("any", "b", ref="abc1")[2], "open")


if __name__ == "__main__":
    unittest.main()
