"""What starts by itself, and how."""
import contextlib
import io
import json
import os
import subprocess
import sys
import time
import unittest
from unittest import mock

from base import ROOT, Case
import autostart
import backlog
import connections
import places
import repos
import reviews
import serve
import starts


class Now(Case):
    def setUp(self):
        super().setUp()
        self.repo = os.path.join(self.home, "my-app")
        os.makedirs(self.repo)
        for target, value in ((places, "too_busy"), ):
            p = mock.patch.object(target, value, lambda: False)
            p.start()
            self.addCleanup(p.stop)
        for target, name, value in ((repos, "ready", lambda p: True), (repos, "paths", lambda: {"my-app": self.repo}), (starts, "launch_session", self.launch)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.sessions = starts.Sessions()
        self.sessions.live = lambda ask=False: self.live

    def add(self, ref, start, repo="my-app", kind="feature"):
        backlog.add(repo, "do " + ref, kind, start, ref)

    def set(self, **auto):
        with open(os.path.join(self.home, "settings.json"), "w") as f:
            json.dump({"auto": auto}, f)

    def test_the_users_word_starts_an_ordinary_session(self):
        self.add("abc1", "now")
        self.assertEqual(autostart.tick(self.sessions), "abc1")
        prompt, cwd, options = self.launched[0]
        self.assertEqual((prompt, cwd), ("/foundry:next abc1", self.repo))
        self.assertNotIn("--settings", options)
        self.assertIn("references/answers.md", options[1])
        self.assertIsNone(autostart.tick(self.sessions))

    def test_a_line_written_by_hand(self):
        with open(os.path.join(self.home, "backlog.md"), "w") as f:
            f.write("- [ ] (my-app) [now] fix the login\n")
        ref = autostart.tick(self.sessions)
        with backlog.Backlog() as b:
            i = b.find(ref)
            self.assertEqual((i["text"], i["now"], i["state"]), ("fix the login", False, "open"))
        self.assertEqual(self.launched[0][0], "/foundry:next " + ref)

    def test_later_never_starts(self):
        self.add("abc1", "")
        self.assertIsNone(autostart.tick(self.sessions))

    def key(self):
        """As if every [auto] line had come through the door, with a key that stands."""
        for n, v in (("leave", True), ("every", {"bot": {}})):
            p = mock.patch.object(connections, n, return_value=v)
            p.start()
            self.addCleanup(p.stop)

    def test_auto_starts_only_with_a_key_and_is_locked(self):
        self.set(on=True)  # what turned the chat on before 0.25.0 is no leave any more
        self.add("abc1", "auto")
        self.assertEqual((autostart.tick(self.sessions), autostart.now(self.sessions)), (None, None))
        self.assertFalse(serve.view(self.sessions)[0]["auto"])
        self.key()
        self.assertEqual((serve.view(self.sessions)[0]["auto"], autostart.now(self.sessions)["queued"]), (True, 1))
        self.assertEqual(autostart.tick(self.sessions), "abc1")
        self.assertIn("--settings", self.launched[0][2])

    def test_a_round_without_a_key_never_starts_by_itself(self):
        reviews.due("slack-c1-1-1")
        self.assertIsNone(autostart.tick(self.sessions))
        self.assertIsNone(autostart.tick(self.sessions))
        self.assertEqual((self.launched, len(autostart.notes()), reviews.rounds_due()), ([], 1, {}))

    def test_the_limits_command(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            autostart.main(["", "limits", "--at-once", "3"])
        self.assertIn("limits: 3 at work at a time, 5 in 24 hours", out.getvalue())
        self.set(paused=True, at_once=3)
        with contextlib.redirect_stdout(io.StringIO()):
            autostart.main(["", "limits", "--a-day", "9"])
        self.assertEqual((autostart.limits(), autostart.paused()), ({"at_once": 3, "a_day": 9}, True))
        for bad in (["--at-once", "0"], ["--a-day"], ["--x", "1"]):
            with self.assertRaises(SystemExit):
                autostart.main(["", "limits"] + bad)

    def test_a_line_with_both_marks_is_locked(self):
        with open(os.path.join(self.home, "backlog.md"), "w") as f:
            f.write("- [ ] (my-app) [now] [auto] x {ref:abc1}\n")
        self.key()
        autostart.tick(self.sessions)
        self.assertIn("--settings", self.launched[0][2])
        with open(os.path.join(self.home, "backlog.md")) as f:
            self.assertNotIn("[now]", f.read())

    def test_pause_holds_both(self):
        self.key()
        self.set(paused=True)
        self.add("abc1", "now")
        self.add("abc2", "auto")
        self.assertIsNone(autostart.tick(self.sessions))
        self.assertEqual(autostart.no_room(self.sessions)[0], "Paused")
        autostart.pause(False)
        self.assertEqual(autostart.tick(self.sessions), "abc1")

    def test_the_limits_count_both(self):
        self.key()
        self.set(at_once=1)
        self.add("abc1", "now")
        self.add("abc2", "auto")
        self.add("abc3", "now")
        self.assertEqual(autostart.tick(self.sessions), "abc1")
        self.assertIsNone(autostart.tick(self.sessions))
        self.assertIn("1 at work", autostart.no_room(self.sessions)[0])
        self.live["abcdef00"]["state"] = "done"
        self.assertEqual(autostart.tick(self.sessions), "abc2")
        self.live["abcdef01"]["state"] = "done"
        self.set(a_day=2)
        self.assertIsNone(autostart.tick(self.sessions))
        self.assertIn("24 hours", autostart.no_room(self.sessions)[0])

    def test_a_start_that_failed_is_not_repeated(self):
        self.broken = "no claude"
        self.add("abc1", "now")
        autostart.tick(self.sessions)
        self.broken = None
        self.assertIsNone(autostart.tick(self.sessions))
        self.assertEqual([(r["status"], r["error"], r["auto"]) for r in serve.view(self.sessions)], [("failed", "no claude", False)])

    def test_the_page_says_what_it_waits_for(self):
        self.set(paused=True)
        self.add("abc1", "now")
        self.add("abc2", "")
        self.assertEqual([(r["auto"], r.get("held")) for r in serve.view(self.sessions)], [(True, "Paused"), (False, None)])

class OldListener(Case):
    def test_how_to_end_it_is_said_as_long_as_it_is_there(self):
        at = os.path.join(self.home, "x.plist")
        with mock.patch.object(serve.launchd, "file", return_value=at), contextlib.redirect_stderr(io.StringIO()) as said:
            serve.old_listener()
            self.assertEqual(said.getvalue(), "")
            open(at, "w").close()
            serve.old_listener()
        self.assertIn("launchctl bootout", said.getvalue())


class Notes(Case):
    def test_until_read(self):
        autostart.note("n1", "Look at this")
        self.assertEqual([n["text"] for n in autostart.notes()], ["Look at this"])
        with open(os.path.join(self.home, "notes.json")) as f:
            self.assertEqual(json.load(f), {"n1": "Look at this"})  # as versions before this one read it
        self.assertTrue(autostart.note_read("n1"))
        self.assertFalse(autostart.note_read("n2"))
        self.assertEqual(autostart.notes(), [])

    def test_old_ones_are_not_shown(self):
        with open(os.path.join(self.home, "notes.json"), "w") as f:
            json.dump({"n1": "from before"}, f)
        self.assertEqual(autostart.notes(), [])


class Rounds(Case):
    def test_one_bad_step_keeps_nothing_from_happening(self):
        done, sessions = [], starts.Sessions()
        def bad(*a): raise RuntimeError("someone's words")
        with mock.patch.object(autostart, "finish", bad), mock.patch.object(serve.decisions, "collect", lambda: sys.exit("x")), mock.patch.object(serve.decisions, "bring", lambda: done.append("bring")), \
                mock.patch.object(autostart, "tick", lambda s: done.append("tick")), mock.patch.object(places, "fill", lambda: done.append("fill")), mock.patch.object(serve, "fault") as fault:
            self.assertTrue(serve.round_(sessions))
        self.assertEqual(done, ["bring", "tick", "fill"])
        self.assertEqual([c.args[0] for c in fault.call_args_list], ["could not post a review: RuntimeError", "could not read the product questions of a bug: SystemExit"])

    def test_a_round_that_fails_whole_is_not_the_last(self):
        seen = []
        class Stop(BaseException): pass
        class Soon:
            def wait(self, _):
                if len(seen) == 2: raise Stop
            def clear(self): pass
        def bad(_):
            seen.append(1)
            raise OSError("too many open files")
        class Full:
            def write(self, _): raise OSError("disk full")
        with mock.patch.object(serve, "round_", bad), mock.patch.object(serve.sys, "stderr", Full()), self.assertRaises(Stop):
            serve.rounds(Soon())
        self.assertEqual(len(seen), 2)

    def test_a_newer_version_is_said_once(self):
        cache = os.path.join(self.home, "cache")
        for v in ("0.9.0", "1.2.0", "1.10.0", "notes"):
            os.makedirs(os.path.join(cache, v, "scripts"))
            open(os.path.join(cache, v, "scripts", "serve.py"), "w").close()
        with mock.patch.object(serve, "HERE", os.path.join(cache, "1.2.0", "scripts")), mock.patch.object(serve, "VERSION", "1.2.0"):
            serve.newer()
            self.assertEqual([n["ref"] for n in autostart.notes()], ["version-1.10.0"])
            autostart.note_read("version-1.10.0")
            serve.newer()
        self.assertEqual(autostart.notes(), [])

    def test_never_two_at_once(self):
        import fcntl
        with open(os.path.join(self.home, "round.lock"), "w") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            self.assertFalse(serve.round_(starts.Sessions()))

    def test_start_and_stop_of_one_with_its_own_home(self):
        """The whole server as a process: it writes its own pid, does its rounds, and launchd is left alone."""
        import socket
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = str(s.getsockname()[1])
        run = lambda *a: subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "serve.py"), *a], capture_output=True, text=True, timeout=30)
        p = run("start", port)
        self.assertEqual(p.stdout.strip(), "http://127.0.0.1:%s/" % port, p.stderr)
        self.assertEqual(run("start", port).returncode, 0)
        self.assertEqual(run("stop", port).stdout.strip(), "stopped")
        self.assertEqual(run("stop", port).stdout.strip(), "it was not running")
        with mock.patch.object(serve.launchd, "here", lambda: True):
            self.assertFalse(serve.kept(serve.PORT))


if __name__ == "__main__":
    unittest.main()
