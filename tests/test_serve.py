import http.client
import http.server
import json
import os
import threading
import unittest

from base import Case
import serve


class Page(Case):
    def setUp(self):
        super().setUp()
        self.patched, serve.everyone = serve.everyone, lambda: self.live
        self.open()

    def open(self, read_only=False):
        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler)
        self.port = s.server_address[1]
        s.RequestHandlerClass = serve.handler(self.port, read_only)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)

    def tearDown(self):
        serve.everyone = self.patched
        super().tearDown()

    def ask(self, method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(method, path, json.dumps(body) if body is not None else None, {k.replace("_", "-"): v for k, v in headers.items()})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, r.headers, data

    def job_now(self):
        return json.loads(self.ask("GET", "/api/job?id=001")[2])

    def send(self, path="/api/answer", token=None, origin=None, **more):
        v = self.job_now()
        body = dict({"job": "001", "button": "approve", "print": v["print"]}, **more)
        code, _, data = self.ask("POST", path, body, Origin=origin or "http://127.0.0.1:%d" % self.port, X_Foundry_Token=v["token"] if token is None else token)
        return code, json.loads(data)

    def test_only_from_its_own_page(self):
        self.plan()
        for path in ("/api/answer", "/api/ask"):
            self.assertEqual(self.send(path, token="x")[0], 403)
            self.assertEqual(self.send(path, origin="http://evil.example")[0], 403)
        self.assertEqual(self.launched, [])

    def test_an_answer(self):
        self.plan()
        self.assertEqual(self.send(), (200, {"button": "approve", "session": "abcdef00"}))
        self.assertEqual(self.send()[0], 409)

    def test_a_stale_one_says_so(self):
        self.plan()
        code, said = self.send(print="old")
        self.assertEqual((code, said["changed"]), (409, True))

    def add(self, path="/api/add", **given):
        given = given if path != "/api/add" else dict({"text": "Search notes", "repo": None, "type": "feature", "now": False, "ref": "p0123456789ab"}, **given)
        return self.send(path, **given)

    def test_a_new_request(self):
        import autostart, backlog
        self.plan()  # for its token
        self.assertEqual(self.add(now=True)[0], 200)
        self.assertEqual(self.add(now=True)[0], 200)  # a double click
        code, said = self.add(now=True, text="better words")  # changed after a reply that got lost
        self.assertEqual((code, said["added"]), (409, True))
        with backlog.Backlog() as b:
            self.assertEqual([(i["ref"], i["text"], i["now"], i["repo"]) for i in b.items()], [("p0123456789ab", "Search notes", True, None)])
        for bad in ({"text": " "}, {"text": "x" * 4001}, {"text": None}, {"now": "yes"}, {"type": "auto"}, {"repo": "nope"}, {"ref": "slack-1-2"}, {"type": "review"}, {"text": "[now]"}):
            self.assertEqual(self.add(**dict({"ref": "p0123456789ac"}, **bad))[0], 400, bad)
        self.assertEqual(self.add(type="review", text="https://github.com/o/r/pull/3", ref="p0123456789ad")[0], 200)
        self.assertEqual(self.add(ref="p0123456789ae", text="Wait")[0], 200)
        self.assertEqual(self.add(ref="p0123456789ae", text="Wait", now=True)[0], 409)
        self.assertEqual((self.add("/api/pause", on=True)[0], autostart.paused()), (200, True))
        self.assertEqual(self.add("/api/pause", on=1)[0], 400)
        autostart.note("n1", "x")
        self.assertEqual((self.add("/api/note", ref="n1")[0], self.add("/api/note", ref="n2")[0]), (200, 404))
        for path in ("/api/add", "/api/pause", "/api/note"):
            self.assertEqual(self.send(path, token="x")[0], 403)

    def test_a_preview_takes_none(self):
        self.plan()
        self.open(read_only=True)
        self.assertEqual(self.send()[0], 403)

    def test_no_such_job(self):
        self.assertEqual(self.ask("GET", "/api/job?id=../001")[0], 404)
        self.assertEqual(self.ask("GET", "/api/job")[0], 404)

    def test_the_mockup_runs_nothing(self):
        d = self.job(files={"mockup.html": "<script>1</script>"})
        name = os.path.basename(d)
        code, headers, data = self.ask("GET", "/mockup/" + name)
        policy = headers["Content-Security-Policy"]
        self.assertEqual((code, data), (200, b"<script>1</script>"))
        self.assertTrue(headers["Content-Type"].startswith("text/html"))
        self.assertIn("sandbox;", policy)
        self.assertIn("default-src 'none'", policy)
        self.assertNotIn("allow-", policy)
        self.assertNotIn("script-src", policy)
        self.assertTrue(self.ask("GET", "/jobs/%s/mockup.html" % name)[1]["Content-Type"].startswith("text/plain"))

    def test_a_mockup_that_points_elsewhere(self):
        d = self.job()
        with open(os.path.join(self.home, "secret"), "w") as f:
            f.write("x")
        os.symlink(os.path.join(self.home, "secret"), os.path.join(d, "mockup.html"))
        for path in (os.path.basename(d), "../../secret", "", "001-a-fix/../../secret"):
            self.assertEqual(self.ask("GET", "/mockup/" + path)[0], 404)


if __name__ == "__main__":
    unittest.main()
