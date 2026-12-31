#!/usr/bin/env python3
"""Serve foundry's pages (board, backlog, metrics) on this machine, start jobs for them, and keep foundry's work going.

  serve.py start [port]    serve in the background, detached from this session. If an older version
                           of foundry's own server holds the port, it is replaced. Prints the URL
                           On macOS, on the usual port, launchd then keeps it running from login on
  serve.py stop [port]     stop the server that start began, and nothing else; it does not come back at login
  serve.py run <port> [--read-only]
                           serve in the foreground; --read-only refuses to start anything, for a
                           preview of the pages

The port is 48484 unless given. The pages, with their css/ and js/, come from the plugin's dashboard/
folder: / is the index, then /board, /backlog and /metrics. From foundry's
home folder only board.json, metrics.json and the files under jobs/ are served.

Every 20 seconds it makes a round (round_): it posts the reviews that are to be posted without asking, collects and brings
back product questions, starts the next request marked [now] or [auto], and builds what waits for a place. So foundry
works with no chat connected; a program with a key only asks and hears (door.py). What goes wrong is in serve.log.

/api/add takes a new request, to start now or to keep for later, /api/pause holds or goes on with what starts by itself, and
/api/note marks a note to the user as read: each like a start, from foundry's own page only.

A job is answered here too: /api/job says what it waits for, /api/answer takes the user's answer and /api/ask a question
about it (answers.py). Both are taken like a start: from foundry's own page only. A job's mockup is shown at /mockup/<folder>
without scripts and with nothing loaded from elsewhere; its other files are never run.

Starting a job runs `claude --bg "/foundry:next <ref>"` in the repo's main checkout, or in foundry's
home folder when the request names no repo. A request to do so carries refs and nothing else, and is taken only from foundry's own page: the Host and Origin
must be this server's, and the token must be the one this run gave the page. Another website open
in the browser can therefore not start a job, nor read the board.

A request that a session has taken is never put back from here, because that session may be making
its job right now. Until then a second start is harmless: only one session can take a request.
"""
import base64
import fcntl
import glob
import hashlib
import http.server
import json
import mimetypes
import os
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True  # leave no __pycache__ in the plugin
import backlog  # noqa: E402
import board  # noqa: E402
import repos  # noqa: E402
import answers  # noqa: E402
import autostart  # noqa: E402
import connections  # noqa: E402
import decisions  # noqa: E402
import door  # noqa: E402
import follow  # noqa: E402
import launchd  # noqa: E402
import places  # noqa: E402
from sessions import clean_env, everyone, running  # noqa: E402
from starts import Sessions, jobs, start, waiting  # noqa: E402

PORT = 48484
PAGES = os.path.join(os.path.dirname(HERE), "dashboard")
MAX_START = 20                     # jobs one click may start
LOOK = 20                          # seconds between two rounds
LABEL = "foundry.serve"            # its name for launchd
WORDS = 4000                       # characters a request may have
PULL = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+\b")
PLAIN = "sandbox; default-src 'none'"
MOCKUP = "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; form-action 'none'; base-uri 'none'"
# Foundry's own pages run foundry's own scripts and nothing else, whatever a job's text may hold.
OWN = ("default-src 'none'; script-src 'self'%s; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' data:; "
       "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
KEEP = 24 * 3600                   # seconds a started request stays on the page
LISTENER = "foundry.listen-slack"   # what versions before 0.25.0 kept running
SOURCES = {"slack": "Slack", "gh": "GitHub Issues"}   # ref prefix -> source; anything else is by hand


def version():
    try:
        with open(os.path.join(os.path.dirname(HERE), ".claude-plugin", "plugin.json")) as f:
            return json.load(f)["version"]
    except (OSError, ValueError, KeyError):
        return "unknown"


VERSION = version()


def front(path):
    """The fields at the top of a skill or agent file."""
    out = {}
    with open(path, encoding="utf-8") as f:
        if f.readline().strip() != "---":
            return out
        for line in f:
            if line.strip() == "---":
                break
            k, colon, v = line.partition(":")
            if colon:
                out[k.strip()] = v.strip().strip('"')
    return out


def plugin():
    """The commands and agents this version has, read from their own files."""
    root = os.path.dirname(HERE)
    skills = [front(f) for f in sorted(glob.glob(os.path.join(root, "skills", "*", "SKILL.md")))]
    agents = [front(f) for f in sorted(glob.glob(os.path.join(root, "agents", "*.md")))]
    return {"version": VERSION,
            "commands": [{"name": s["name"], "description": s.get("description", ""), "hint": s.get("argument-hint", "")} for s in skills if s.get("name")],
            "agents": [{"name": a["name"], "description": a.get("description", ""), "model": a.get("model", "")} for a in agents if a.get("name")]}


# ---- what the backlog page shows ----

def view(sessions):
    with backlog.Backlog() as b:
        items = b.items()
    started, by_ref, live, out = sessions.get(), jobs(), sessions.live(), []
    held = None
    for i in items:
        s, job = started.get(i["ref"]), by_ref.get(i["ref"])
        recent = s and time.time() - s["at"] < KEEP
        closed = i["after"].startswith(" → closed: ")
        if i["state"] == "done" and not (recent and (job or closed)):
            continue
        row = {k: i[k] for k in ("ref", "repo", "type", "text")}
        prefix = i["ref"].split("-")[0]
        row["source"] = SOURCES.get(prefix) or (connections.record(i["ref"]).get("connection") or "by hand").capitalize() if "-" in i["ref"] else "By hand"
        row["status"], row["job"], row["session"], row["error"] = "open", None, None, None
        known = s and s.get("session") and (live is None or s["session"] in live)
        if known and not s.get("auto"):  # a session that started by itself is locked: there is nothing to answer in it
            row["session"] = s["session"]
        if job:
            row.update(status="job", job=board.code(job))
        elif closed:
            row.update(status="closed", error=i["after"][len(" → closed: "):])
        elif s and not s.get("error") and running(s, live):
            a = live[s["session"]] if known and live else {}
            row["status"] = "waiting" if waiting(a) else "starting"
        elif i["state"] == "taken":
            row["status"] = "taken"
        elif s and s.get("error"):
            row.update(status="failed", error=s["error"])
        elif s and recent:
            row.update(status="failed", error="Claude Code could not say what became of its session." if live is None
                       else "Its session ended before a job was created.")
        row["auto"] = (i["now"] or i["auto"] and connections.leave(i["ref"])) and not s and row["status"] == "open"
        if row["auto"]:  # it starts by itself: say what it waits for
            held = autostart.no_room(sessions)[0] if held is None else held
            row["held"] = held
        out.append(row)
    return out


def attach(sessions):
    """{job id: session id}, for the jobs whose session can still be opened."""
    by_ref = jobs()
    of = {by_ref[r]["id"]: s["session"] for r, s in sessions.get().items() if r in by_ref and not s.get("auto")}
    of.update({j["id"]: j["session"]["session"] for _, j in board.every_job(backlog.home())
               if isinstance(j.get("session"), dict) and j["session"].get("session")})  # started by parts.py
    live = sessions.live(bool(of)) or {}
    return {i: s for i, s in of.items() if s in live}


# ---- http ----

def own_policy(page):
    """The policy of one of foundry's pages; the short script at its top is named by its hash."""
    inline = re.findall(rb"<script>(.*?)</script>", page, re.S)
    return OWN % "".join(" 'sha256-%s'" % base64.b64encode(hashlib.sha256(s).digest()).decode() for s in inline)


def opened(name):
    """What a key opens now, and what it was given but does not open: moved, no longer set up, or with another origin."""
    now = sorted(connections.scope(name))
    c = connections.every().get(name) or {}
    return {"name": name, "id": c.get("id"), "repos": now, "closed": sorted(set(c.get("repos") or {}) - set(now))}


def handler(port, read_only, hurry=lambda: None):
    token, sessions = secrets.token_urlsafe(24), Sessions()
    hosts = {"127.0.0.1:%d" % port, "localhost:%d" % port}

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 30

        def log_message(self, *a):
            pass

        def reply(self, code, body, kind="application/json", policy=None):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind + ("; charset=utf-8" if kind.startswith(("text/", "application/json")) else ""))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            if policy:
                self.send_header("Content-Security-Policy", policy)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def do_GET(self):
            if self.headers.get("Host") not in hosts:
                return self.reply(403, {"error": "not this server's address"})
            path = urllib.parse.unquote(self.path.split("?")[0].split("#")[0])
            if "\0" in path:
                return self.reply(404, {"error": "not found"})
            if path == "/api/health":
                return self.reply(200, {"app": "foundry", "version": VERSION, "home": backlog.home(), "read_only": read_only})
            if path == "/api/backlog":
                return self.reply(200, {"items": view(sessions), "auto": autostart.now(sessions), "paused": autostart.paused(), "repos": sorted(n for n, p in repos.paths().items() if repos.ready(p)), "token": token, "max": MAX_START, "read_only": read_only})
            if path == "/api/notes":
                return self.reply(200, {"notes": autostart.notes()[:50], "token": token})
            if path == "/api/sessions":
                return self.reply(200, attach(sessions))
            if path.startswith("/door/"):
                return self.door(path[len("/door/"):], {})
            if path == "/api/job":
                jid = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("id", [""])[0]
                job = answers.view(jid, everyone())
                return self.reply(200, dict(job, token=token, read_only=read_only)) if job else self.reply(404, {"error": "There is no such job."})
            if path.startswith("/mockup/"):
                return self.mockup(path[len("/mockup/"):])
            if path == "/api/watch":
                return self.reply(200, autostart.watching(sessions))
            if path == "/api/plugin":
                return self.reply(200, plugin())
            if path == "/api/keys":
                return self.reply(200, {"keys": [opened(n) for n in sorted(connections.every())], "repos": sorted(n for n, p in repos.paths().items() if repos.ready(p)), "token": token})
            if path == "/api/repos":
                return self.reply(200, [{"name": n, "ready": repos.ready(p)} for n, p in sorted(repos.paths().items())])
            return self.file(path)

        do_HEAD = do_GET

        def door(self, what, given):
            """A request of a program that holds a key. Never from a web page: a browser says where it comes from."""
            m = re.fullmatch(r"Bearer (fk_[\w-]{20,80})", self.headers.get("Authorization", ""))
            name = m and connections.who(m.group(1))
            if self.headers.get("Host") not in hosts or self.headers.get("Origin") is not None or self.headers.get("Sec-Fetch-Site") is not None or not name:
                return self.reply(403, {"error": "This needs a key: /foundry:connect makes one."})
            if read_only:
                return self.reply(403, {"error": "This is a preview, so it takes nothing."})
            try:
                if given is not None:  # a GET
                    after = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("after", ["0"])[0]
                    if what != "events" or not re.fullmatch(r"\d{1,15}", after):
                        raise door.Refused(404, "There is no such thing here.")
                    return self.reply(200, door.events(name, int(after)))
                try:
                    size = int(self.headers.get("Content-Length", 0))
                    given = json.loads(self.rfile.read(size)) if 0 < size <= 70 * 1024 * 1024 else None
                except (ValueError, RecursionError):
                    given = None
                if not isinstance(given, dict):
                    raise door.Refused(400, "The request could not be read.")
                out = door.handle(name, what, given)
                if what in ("add", "start", "again"):
                    hurry()
                self.reply(200, out)
            except door.Refused as x:
                self.reply(x.code, dict(x.more, error=str(x)))
            except (Exception, SystemExit) as x:
                fault("the door could not do %s: %s" % (what if what in door.REQUESTS else "something", type(x).__name__))
                self.reply(500, {"error": "It could not be done."})

        def mockup(self, name):
            d = next((d for d, _ in board.every_job(backlog.home()) if os.path.basename(d) == name), None)
            full = os.path.realpath(os.path.join(d, "mockup.html")) if d else ""
            if not d or not full.startswith(os.path.realpath(d) + os.sep) or not os.path.isfile(full):
                return self.reply(404, {"error": "not found"})
            with open(full, "rb") as f:
                self.reply(200, f.read(), "text/html", policy=MOCKUP)

        def file(self, path):
            name, job_file = path.lstrip("/") or "index", False
            page = name[:-5] if name.endswith(".html") else name  # .html: addresses from before 0.10.0
            if page in ("index", "board", "backlog", "metrics", "view"):
                full = os.path.join(PAGES, page + ".html")
            elif re.fullmatch(r"(css/[a-z]+\.css|js/[a-z]+\.js)", name):
                full = os.path.join(PAGES, name)
            elif name in ("board.json", "metrics.json"):
                full = os.path.join(backlog.home(), name)
            else:
                root = os.path.realpath(os.path.join(backlog.home(), "jobs"))
                full = os.path.realpath(os.path.join(backlog.home(), name))
                if not full.startswith(root + os.sep):
                    return self.reply(404, {"error": "not found"})
                job_file = True
            try:
                with open(full, "rb") as f:
                    data = f.read()
            except (OSError, ValueError):
                return self.reply(404, {"error": "not found"})
            kind = "text/javascript" if name.endswith(".js") and not job_file else mimetypes.guess_type(full)[0] or "text/plain"
            if job_file and kind not in ("application/json", "image/png", "image/jpeg", "image/gif", "image/webp"):
                kind = "text/plain"  # a job's HTML or SVG is shown as source, never run where it could press start
            self.reply(200, data, kind, policy=PLAIN if job_file else own_policy(data) if kind == "text/html" else None)

        def do_POST(self):
            self.close_connection = True
            if self.path.startswith("/door/"):
                return self.door(self.path[len("/door/"):].split("?")[0], None)
            origin = self.headers.get("Origin", "")
            if (self.headers.get("Host") not in hosts or origin not in {"http://" + h for h in hosts}
                    or not secrets.compare_digest(self.headers.get("X-Foundry-Token", "").encode(), token.encode())):
                return self.reply(403, {"error": "Reload the page and try again."})
            if self.path in ("/api/answer", "/api/ask"):
                return self.answer(answers.save if self.path == "/api/answer" else answers.ask)
            if self.path in ("/api/add", "/api/pause", "/api/note", "/api/key"):
                return self.answer({"/api/add": self.add, "/api/pause": self.pause, "/api/note": self.note, "/api/key": self.key}[self.path])
            if self.path != "/api/start":
                return self.reply(404, {"error": "not found"})
            if read_only:
                return self.reply(403, {"error": "This is a preview, so it starts nothing."})
            try:
                size = int(self.headers.get("Content-Length", 0))
                refs = json.loads(self.rfile.read(size))["refs"] if 0 < size <= 65536 else None
                good = isinstance(refs, list) and refs and all(isinstance(r, str) and backlog.REF_ARG.fullmatch(r) for r in refs)
            except (ValueError, KeyError, TypeError):
                good = False
            if not good:
                return self.reply(400, {"error": "expected {\"refs\": [...]}"})
            refs = list(dict.fromkeys(refs))
            if len(refs) > MAX_START:
                return self.reply(400, {"error": "Start at most %d at once." % MAX_START})
            self.reply(200, {"errors": {r: e for r, e in start(refs, sessions).items() if e}})

        def add(self, given):
            words, repo, kind, ref = given.get("text"), given.get("repo"), given.get("type") or "feature", given.get("ref")
            if not isinstance(words, str) or not words.strip():
                raise answers.Refused(400, "Say what you want.")
            if len(words) > WORDS:
                raise answers.Refused(400, "That is too long: at most %d characters." % WORDS)
            if kind not in ("feature", "hotfix", "review") or not isinstance(given.get("now"), bool) or not (isinstance(ref, str) and re.fullmatch(r"p[0-9a-f]{12}", ref)):
                raise answers.Refused(400, "The request could not be read.")
            if repo and repo not in repos.paths():
                raise answers.Refused(400, "Foundry does not know this repo. Run /foundry:init in it.")
            if kind == "review" and not PULL.search(words):
                raise answers.Refused(400, "Give the full address of the pull request.")
            try:
                ref, _, old = backlog.add(repo or backlog.ANY, words.replace("\0", " "), kind, "now" if given["now"] else "", ref)
            except SystemExit:
                raise answers.Refused(400, "Say what you want in words.")
            if old:  # sent twice, or changed after a reply that got lost
                with backlog.Backlog() as b:
                    i = b.find(ref)
                    same = i and (i["text"], i["repo"], i["type"]) == (backlog.words(words.replace("\0", " ")), repo or None, kind)
                if not same or given["now"] and i["state"] == "open" and not i["now"] and ref not in sessions.get():
                    raise answers.Refused(409, "It was added already%s. Press again to add this as another request." % (", as: “%s”" % i["text"][:120] if i and not same else ", to keep for later"), added=True)
            elif given["now"]:
                hurry()
            return {"ref": ref, "now": given["now"]}

        def pause(self, given):
            if not isinstance(given.get("on"), bool):
                raise answers.Refused(400, "expected on: true or false")
            autostart.pause(given["on"])
            if not given["on"]:
                hurry()
            return {"paused": given["on"]}

        def key(self, given):
            """Open more repos to a key, or fewer: only what the user ticked or unticked is sent. Making and withdrawing a key stays with /foundry:connect."""
            name, add, remove = given.get("name"), given.get("add"), given.get("remove")
            if not all(isinstance(x, list) and all(isinstance(r, str) for r in x) for x in (add, remove)) or set(add) & set(remove):
                raise answers.Refused(400, "The choice could not be read.")
            try:
                connections.alter(name if isinstance(name, str) else "", given.get("id"), add, remove)
            except LookupError:
                raise answers.Refused(404, "There is no such key any more.")
            except ValueError as x:
                raise answers.Refused(400, str(x)[:1].upper() + str(x)[1:] + ".")
            return opened(name)

        def note(self, given):
            if not isinstance(given.get("ref"), str) or not autostart.note_read(given["ref"]):
                raise answers.Refused(404, "There is no such note.")
            return {}

        def answer(self, do):
            if read_only:
                return self.reply(403, {"error": "This is a preview, so it changes nothing."})
            try:
                size = int(self.headers.get("Content-Length", 0))
                given = json.loads(self.rfile.read(size)) if 0 < size <= 262144 else None
            except (ValueError, RecursionError):
                given = None
            if not isinstance(given, dict):
                return self.reply(400, {"error": "The answer could not be read."})
            try:
                self.reply(200, do(given))
            except answers.Refused as x:
                self.reply(x.code, dict(x.more, error=str(x)))

    return Handler


def run(port, read_only=False):
    class Server(http.server.ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = True

    soon = threading.Event()
    server = Server(("127.0.0.1", port), handler(port, read_only, soon.set))
    if not read_only:
        with open(pid_file(port), "w") as f:  # launchd starts it too, and stop must find it
            f.write(str(os.getpid()))
        autostart.note_read("version-" + VERSION)
        threading.Thread(target=rounds, args=(soon,), daemon=True).start()
    server.serve_forever()


def rounds(soon):
    sessions = Sessions()
    while True:
        soon.wait(LOOK)
        soon.clear()
        try:
            round_(sessions)
        except (Exception, SystemExit) as x:  # the pages would look well while nothing starts any more
            fault("a round failed: %s" % type(x).__name__)


def round_(sessions):
    """Everything foundry does by itself, once. What goes wrong in one step never keeps the others from happening."""
    os.makedirs(backlog.home(), exist_ok=True)
    with open(os.path.join(backlog.home(), "round.lock"), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:  # another server is at it
            return False
        for what, do in (("post a review", lambda: autostart.finish(sessions)), ("read the product questions of a bug", decisions.collect), ("bring back what was decided", decisions.bring),
                         ("follow the pull requests", lambda: follow.look(sessions)), ("start a request", lambda: autostart.tick(sessions)), ("start a waiting build", places.fill), ("tell the door what is new", lambda: door.tell(sessions)), ("look for a newer version", newer)):
            try:
                do()
            except (Exception, SystemExit) as x:
                fault("could not %s: %s" % (what, type(x).__name__))
        return True


def number(name):
    return tuple(int(x) for x in name.split(".")) if re.fullmatch(r"\d+\.\d+\.\d+", name) else ()


def newer():
    """Say it once when a newer foundry is installed beside this one: its own folder is removed some days after an update."""
    root = os.path.dirname(HERE)
    if os.path.basename(root) != VERSION:  # a clone, not an installed version
        return
    others = [n for n in os.listdir(os.path.dirname(root)) if number(n) > number(VERSION) and os.path.isfile(os.path.join(os.path.dirname(root), n, "scripts", "serve.py"))]
    latest = max(others, key=number, default=None)
    if latest and "version-" + latest not in repos.read(os.path.join(backlog.home(), "notes-seen.json")):
        autostart.note("version-" + latest, "Foundry %s is installed, and its pages still run %s. Run /foundry:board in Claude Code to change over." % (latest, VERSION))


last_fault = {}


def fault(text):
    """One line in serve.log, without anyone's words, and the same one at most once an hour."""
    if time.time() - last_fault.get(text, 0) > 3600:
        last_fault[text] = time.time()
        try:
            sys.stderr.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), text))
            sys.stderr.flush()
        except (OSError, ValueError):  # a full disk must not end the rounds
            pass


# ---- start and stop ----

def health(port):
    """What answers on the port: foundry's health, {} for anything else, None for nothing."""
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # a proxy cannot reach this machine
    try:
        with direct.open("http://127.0.0.1:%d/api/health" % port, timeout=2) as r:
            data = json.loads(r.read())
            return data if isinstance(data, dict) and data.get("app") == "foundry" else {}
    except urllib.error.URLError as e:
        return None if isinstance(getattr(e, "reason", None), ConnectionRefusedError) else {}
    except (OSError, ValueError):
        return {}


def pid_file(port):
    return os.path.join(backlog.home(), "board.pid" if port == PORT else "board-%d.pid" % port)


def own_pid(port):
    """The saved process id, only while that process is still foundry's server on this port."""
    try:
        with open(pid_file(port)) as f:
            pid = int(f.read())
        cmd = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True).stdout
    except (OSError, ValueError):
        return None
    # http.server is what versions before 0.9.0 ran.
    return pid if re.search(r"(serve\.py run|http\.server) %d\b" % port, cmd) else None


def kept(port):
    """Whether launchd keeps this one: the usual server, never a preview or a test with a home of its own."""
    return launchd.here() and port == PORT and "FOUNDRY_HOME" not in os.environ


def end(port):
    """Stop our own server. Whether there was one."""
    was = own_pid(port)
    if kept(port):
        was = launchd.stop(LABEL) or was
    pid = own_pid(port)
    if pid:
        os.kill(pid, signal.SIGTERM)
    for _ in range(50 if was else 0):
        if health(port) is None:
            break
        time.sleep(0.1)
    if os.path.exists(pid_file(port)):
        os.remove(pid_file(port))
    return was


def one_at_a_time(command):
    """Two sessions may start or stop the server at once; the second waits and sees the first's result."""
    def locked(port):
        os.makedirs(backlog.home(), exist_ok=True)
        with open(os.path.join(backlog.home(), "serve.lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            command(port)
    return locked


def advise(env):
    """What may work differently for a server that launchd starts, on the error output."""
    secret = [n for n in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "GH_TOKEN", "GITHUB_TOKEN") if env.get(n)]
    if secret:
        sys.stderr.write("serve.py: %s is set in this terminal only and is not passed on. Sign in with `claude auth login` and `gh auth login`, or what starts by itself may not work.\n" % " and ".join(secret))


def old_listener():
    """How to end the Slack listener of an older version, on the error output, for as long as it is there."""
    if os.path.exists(launchd.file(LISTENER)):
        sys.stderr.write("serve.py: foundry has no Slack listener any more, and the one of an older version still runs. To end it: launchctl bootout %s/%s; rm %s\n" % (launchd.domain(), LISTENER, launchd.file(LISTENER)))


@one_at_a_time
def cmd_start(port):
    url = "http://127.0.0.1:%d/" % port
    now = health(port)
    if now and now.get("version") == VERSION and now.get("home") == backlog.home() and not now.get("read_only"):
        print(url)
        if kept(port):
            old_listener()
        return
    if now is not None:
        end(port)
        if health(port) is not None:
            sys.exit("serve.py: port %d is held by something /foundry:board did not start; it was left alone" % port)
    if os.path.exists(os.path.join(backlog.home(), "board.json")):
        try:
            board.sync()  # entries written by an older version may miss what these pages show
        except (SystemExit, Exception) as e:  # the pages can still show what is there
            sys.stderr.write("serve.py: the board was not refreshed: %s\n" % e)
    os.makedirs(backlog.home(), exist_ok=True)
    logs, p = os.path.join(backlog.home(), "serve.log"), None
    refused = launchd.start(LABEL, [launchd.python(), os.path.abspath(__file__), "run", str(port)], backlog.home(), logs, clean_env()) if kept(port) else "not here"
    if refused:
        if kept(port):
            sys.stderr.write("serve.py: it will not come back at login: %s\n" % refused)
        with open(logs, "a") as log:
            p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "run", str(port)], cwd=backlog.home(), env=clean_env(),
                                 stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        with open(pid_file(port), "w") as f:
            f.write(str(p.pid))
    for _ in range(50):
        if (health(port) or {}).get("version") == VERSION:
            print(url)
            if kept(port):
                advise(clean_env())
                old_listener()
            return
        if p and p.poll() is not None:
            break
        time.sleep(0.1)
    end(port)
    sys.exit("serve.py: it did not start on port %d; to see why, run: %s %s run %d" % (port, sys.executable, os.path.abspath(__file__), port))


@one_at_a_time
def cmd_stop(port):
    stopped = end(port)
    if health(port) is not None:
        sys.exit("serve.py: port %d is held by something /foundry:board did not start; it was left alone" % port)
    print("stopped" if stopped else "it was not running")


def main(argv):
    args = [a for a in argv[2:] if a != "--read-only"]
    if len(argv) < 2 or argv[1] not in ("start", "stop", "run") or len(args) > 1 or not all(a.isdigit() for a in args):
        print(__doc__.strip())
        sys.exit(0 if argv[1:] in (["-h"], ["--help"]) else 2)
    port = int(args[0]) if args else PORT
    if argv[1] == "run":
        run(port, "--read-only" in argv)
    else:
        (cmd_start if argv[1] == "start" else cmd_stop)(port)


if __name__ == "__main__":
    main(sys.argv)
