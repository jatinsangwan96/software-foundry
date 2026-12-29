#!/usr/bin/env python3
"""Serve foundry's pages (board, backlog, metrics) on this machine, and start jobs for them.

  serve.py start [port]    serve in the background, detached from this session. If an older version
                           of foundry's own server holds the port, it is replaced. Prints the URL
  serve.py stop [port]     stop the server that start began, and nothing else
  serve.py run <port> [--read-only]
                           serve in the foreground; --read-only refuses to start anything, for a
                           preview of the pages

The port is 48484 unless given. The pages, with their css/ and js/, come from the plugin's dashboard/
folder: / is the index, then /board, /backlog and /metrics. From foundry's
home folder only board.json, metrics.json and the files under jobs/ are served.

Starting a job runs `claude --bg "/foundry:next <ref>"` in the repo's main checkout. A request to do
so carries refs and nothing else, and is taken only from foundry's own page: the Host and Origin
must be this server's, and the token must be the one this run gave the page. Another website open
in the browser can therefore not start a job, nor read the board.

A request that a session has taken is never put back from here, because that session may be making
its job right now. Until then a second start is harmless: only one session can take a request.
"""
import fcntl
import glob
import http.server
import json
import mimetypes
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True  # leave no __pycache__ in the plugin
import backlog  # noqa: E402
import board  # noqa: E402
import repos  # noqa: E402

PORT = 48484
PAGES = os.path.join(os.path.dirname(HERE), "dashboard")
MAX_START = 20                     # jobs one click may start
KEEP = 24 * 3600                   # seconds a started request stays on the page
BLIND = 600                        # seconds a session counts as running while its state cannot be read
SETTLE = 30                        # seconds a new session gets before it counts as gone
SOURCES = {"slack": "Slack", "gh": "GitHub Issues"}   # ref prefix -> source; anything else is by hand
# What a Claude session leaves in the environment of the commands it runs. A job is not its child.
SESSION_ENV = re.compile(r"^(CLAUDECODE|CLAUDE_PID|CLAUDE_EFFORT|CLAUDE_CODE_(CHILD|ENTRYPOINT|EXECPATH|MESSAGING|SESSION|STARTER)\w*)$")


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


# ---- sessions: which Claude session was started for which ref ----

class Sessions:
    """~/.claude/foundry/sessions.json, {ref: {session, at, error}}. Only this server writes it."""

    def __init__(self, keep_file=True):
        self.path = os.path.join(backlog.home(), "sessions.json")
        self.lock = threading.Lock()
        self.keep_file = keep_file
        data = repos.read(self.path)
        self.data = {r: s for r, s in data.items() if isinstance(s, dict) and isinstance(s.get("at"), (int, float))}
        self.seen = ({}, 0)

    def get(self):
        with self.lock:
            return {r: dict(s) for r, s in self.data.items()}

    def claim(self, ref):
        """Mark a ref as being started. False when it is already, or its session is still running."""
        live = self.live()
        with self.lock:
            s = self.data.get(ref)
            if s and not s.get("error") and (not s.get("session") or running(s, live)):
                return False
            self.data[ref] = {"session": None, "at": time.time(), "error": None}
            return True

    def put(self, ref, session=None, error=None):
        with self.lock:
            self.data[ref] = {"session": session, "at": time.time(), "error": error}
            old = time.time() - 30 * 24 * 3600
            self.data = {r: s for r, s in self.data.items() if s["at"] > old}
            if not self.keep_file:
                return
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(self.path), prefix=".tmp-", suffix=".json")
            with os.fdopen(fd, "w") as f:
                json.dump({r: s for r, s in self.data.items() if s["session"] or s["error"]}, f, indent=2)
            os.replace(tmp, self.path)

    def live(self):
        """{session id: its entry} for the background sessions Claude Code knows; None if it cannot say."""
        with self.lock:
            if not self.data:
                return {}
            known, at = self.seen
            if time.time() - at < 5:
                return known
        try:
            out = subprocess.run([claude(), "agents", "--json", "--all"], capture_output=True, text=True,
                                 timeout=15, stdin=subprocess.DEVNULL, env=clean_env())
            known = {a["id"]: a for a in json.loads(out.stdout) if isinstance(a, dict) and a.get("id")}
        except (OSError, ValueError, TypeError, subprocess.TimeoutExpired):
            known = None
        with self.lock:
            self.seen = (known, time.time())
        return known


def running(s, live):
    age = time.time() - s["at"]
    if age < SETTLE:
        return True
    if live is None:
        return age < BLIND
    a = live.get(s["session"])
    return bool(a) and a.get("state") not in ("done", "failed", "stopped")


def clean_env():
    return {k: v for k, v in os.environ.items() if not SESSION_ENV.match(k)}


def claude():
    return shutil.which("claude") or os.path.expanduser("~/.local/bin/claude")


# ---- what the backlog page shows ----

def jobs():
    """Every job.json, keyed by the backlog ref it came from."""
    found, root = {}, os.path.join(backlog.home(), "jobs")
    for name in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        job = repos.read(os.path.join(root, name, "job.json"))
        if job.get("source"):
            found[job["source"]] = job
    return found


def view(sessions):
    with backlog.Backlog() as b:
        items = b.items()
    started, by_ref, live, out = sessions.get(), jobs(), sessions.live(), []
    for i in items:
        s, job = started.get(i["ref"]), by_ref.get(i["ref"])
        recent = s and time.time() - s["at"] < KEEP
        closed = i["after"].startswith(" → closed: ")
        if i["state"] == "done" and not (recent and (job or closed)):
            continue
        row = {k: i[k] for k in ("ref", "repo", "type", "text")}
        prefix = i["ref"].split("-")[0]
        row["source"] = SOURCES.get(prefix, "By hand") if "-" in i["ref"] else "By hand"
        row["status"], row["job"], row["session"], row["error"] = "open", None, None, None
        known = s and s.get("session") and (live is None or s["session"] in live)
        if known:
            row["session"] = s["session"]
        if job:
            row.update(status="job", job=board.code(job))
        elif closed:
            row.update(status="closed", error=i["after"][len(" → closed: "):])
        elif s and not s.get("error") and (not s.get("session") or running(s, live)):
            a = live[s["session"]] if known and live else {}
            row["status"] = "waiting" if a.get("status") == "waiting" or a.get("state") == "blocked" else "starting"
        elif i["state"] == "taken":
            row["status"] = "taken"
        elif s and s.get("error"):
            row.update(status="failed", error=s["error"])
        elif s and recent:
            row.update(status="failed", error="Claude Code could not say what became of its session." if live is None
                       else "Its session ended before a job was created.")
        out.append(row)
    return out


def attach(sessions):
    """{job id: session id}, for the jobs whose session can still be opened."""
    live = sessions.live() or {}
    by_ref = jobs()
    return {by_ref[r]["id"]: s["session"] for r, s in sessions.get().items()
            if r in by_ref and s.get("session") in live}


# ---- starting ----

def start(refs, sessions):
    with backlog.Backlog() as b:
        items = {}
        for i in b.items():
            if i["ref"] not in items or i["state"] == "open":
                items[i["ref"]] = i
    known, by_ref = repos.paths(), jobs()

    def one(ref):
        item = items.get(ref)
        if not item:
            return "It is no longer in the backlog."
        if ref in by_ref or item["state"] == "done":
            return "It already has a job."
        if item["state"] == "taken":
            return "A session has already taken it."
        if not sessions.claim(ref):
            return "It is already starting."
        error, session = None, None
        try:
            error, session = launch(ref, item, known)
        except Exception as e:  # a ref must never stay claimed
            error = "It could not be started: %s" % e
        sessions.put(ref, session, error)
        return error

    with ThreadPoolExecutor(5) as pool:
        return dict(zip(refs, pool.map(one, refs)))


def launch(ref, item, known):
    path = known.get(item["repo"])
    if not path:
        return "Foundry does not know this repo. Run /foundry:init in it.", None
    if not repos.ready(path):
        return "This repo is not set up. Run /foundry:init in it.", None
    try:
        p = subprocess.run([claude(), "--bg", "/foundry:next " + ref], cwd=path, env=clean_env(),
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        return "The claude command was not found.", None
    except subprocess.TimeoutExpired:
        return "Claude did not answer in 60 seconds. It may still start.", None
    m = re.search(r"backgrounded\W+([0-9a-z]{6,})", p.stdout)
    if p.returncode or not m:
        said = (p.stderr or p.stdout).strip().splitlines()
        return "Claude did not start it: " + (said[-1][:200] if said else "no message"), None
    return None, m.group(1)


# ---- http ----

def handler(port, read_only):
    token, sessions = secrets.token_urlsafe(24), Sessions(keep_file=not read_only)
    hosts = {"127.0.0.1:%d" % port, "localhost:%d" % port}

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 30

        def log_message(self, *a):
            pass

        def reply(self, code, body, kind="application/json", sandbox=False):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind + ("; charset=utf-8" if kind.startswith(("text/", "application/json")) else ""))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            if sandbox:
                self.send_header("Content-Security-Policy", "sandbox; default-src 'none'")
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
                return self.reply(200, {"items": view(sessions), "token": token, "max": MAX_START})
            if path == "/api/sessions":
                return self.reply(200, attach(sessions))
            if path == "/api/plugin":
                return self.reply(200, plugin())
            if path == "/api/repos":
                return self.reply(200, [{"name": n, "ready": repos.ready(p)} for n, p in sorted(repos.paths().items())])
            return self.file(path)

        do_HEAD = do_GET

        def file(self, path):
            name, job_file = path.lstrip("/") or "index", False
            page = name[:-5] if name.endswith(".html") else name  # .html: addresses from before 0.10.0
            if page in ("index", "board", "backlog", "metrics"):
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
            self.reply(200, data, kind, sandbox=job_file)

        def do_POST(self):
            self.close_connection = True
            origin = self.headers.get("Origin", "")
            if (self.headers.get("Host") not in hosts or origin not in {"http://" + h for h in hosts}
                    or not secrets.compare_digest(self.headers.get("X-Foundry-Token", "").encode(), token.encode())):
                return self.reply(403, {"error": "Reload the page and try again."})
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

    return Handler


def run(port, read_only=False):
    class Server(http.server.ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = True

    Server(("127.0.0.1", port), handler(port, read_only)).serve_forever()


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


def end(port):
    pid = own_pid(port)
    if pid:
        os.kill(pid, signal.SIGTERM)
        for _ in range(50):
            if health(port) is None:
                break
            time.sleep(0.1)
    if os.path.exists(pid_file(port)):
        os.remove(pid_file(port))
    return pid


def one_at_a_time(command):
    """Two sessions may start or stop the server at once; the second waits and sees the first's result."""
    def locked(port):
        os.makedirs(backlog.home(), exist_ok=True)
        with open(os.path.join(backlog.home(), "serve.lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            command(port)
    return locked


@one_at_a_time
def cmd_start(port):
    url = "http://127.0.0.1:%d/" % port
    now = health(port)
    if now and now.get("version") == VERSION and now.get("home") == backlog.home() and not now.get("read_only"):
        print(url)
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
    p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "run", str(port)], cwd=backlog.home(), env=clean_env(),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    with open(pid_file(port), "w") as f:
        f.write(str(p.pid))
    for _ in range(50):
        if (health(port) or {}).get("version") == VERSION:
            print(url)
            return
        if p.poll() is not None:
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
