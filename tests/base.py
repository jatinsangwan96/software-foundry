"""A foundry home of its own for each test, with a stand-in for Claude: no test touches the user's jobs or starts a session."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.dont_write_bytecode = True
os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
import answers  # noqa: E402
import board  # noqa: E402
import sessions  # noqa: E402

SPEC = "# A fix\n\nType: feature\nVersion: 1.2.3 (PATCH: a fix)\nBranch: fix/1.2.3_x\nSize: 2 (small)\nUnknowns:\n1. Which colour?\nSummary: a button works again\n\n## What is wrong\nIt broke.\n"
BRIEF = {"summary": "A button works again.", "questions": [{"q": "Which colour?", "why": "Both exist.", "options": ["Blue", "Red"], "suggested": 0}]}


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = os.path.realpath(self.tmp.name)
        self.old, os.environ["FOUNDRY_HOME"] = os.environ.get("FOUNDRY_HOME"), self.home
        self.live, self.launched, self.stopped, self.broken = {}, [], [], None
        self.kept = {n: getattr(sessions, n) for n in ("everyone", "launch", "stop")}
        sessions.everyone = lambda: self.live
        sessions.launch = self.launch
        sessions.stop = lambda sid: self.stopped.append(sid) or True

    def tearDown(self):
        for n, f in self.kept.items():
            setattr(sessions, n, f)
        os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        os.environ.pop("FOUNDRY_HOME")
        if self.old:
            os.environ["FOUNDRY_HOME"] = self.old
        self.tmp.cleanup()

    def launch(self, prompt, cwd, options=(), env=None):
        if self.broken:
            return self.broken, None
        sid = "abcdef%02d" % len(self.launched)
        self.launched.append((prompt, cwd, list(options)))
        self.live[sid] = {"id": sid, "sessionId": sid + "-0000", "kind": "background", "state": "working"}
        return None, sid

    def board(self, *args, session=None):
        env = dict(os.environ, **({"CLAUDE_CODE_SESSION_ID": session} if session else {}))
        p = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "board.py"), *args], capture_output=True, text=True, env=env)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def job(self, *fields, files=None, slug="a-fix"):
        d = self.board("new", slug, *fields).split("\n")[0]
        for n, t in (files or {}).items():
            os.makedirs(os.path.dirname(os.path.join(d, n)), exist_ok=True)
            with open(os.path.join(d, n), "w") as f:
                f.write(t if isinstance(t, str) else json.dumps(t))
        return d

    def plan(self, kind="bug", brief=BRIEF, **more):
        d = self.job("kind=" + kind, files=dict({"spec.md": SPEC, "request.md": "Fix it"}, **({"brief-plan.json": brief} if brief else {})), **more)
        self.board("set", d, "status=plan", "waiting_on=you", "wait=Approve the plan")
        return d

    def read(self, d):
        with open(os.path.join(d, "job.json")) as f:
            return json.load(f)

    def now(self, jid="001"):
        return answers.view(jid, self.live)

    def give(self, button, jid="001", **more):
        return answers.save(dict({"job": jid, "button": button, "print": self.now(jid)["print"]}, **more))

    def refused(self, code, *a, **k):
        with self.assertRaises(answers.Refused) as x:
            self.give(*a, **k)
        self.assertEqual(x.exception.code, code, str(x.exception))
        return x.exception

    def end(self):
        for a in self.live.values():
            a["state"] = "done"
        a = answers.saved("001")
        if a:
            board.write_json(answers.file("001"), dict(a, at=time.time() - 60))
