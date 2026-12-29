#!/usr/bin/env python3
"""Run the parts of a job together on this machine, each from its own worktree (references/parts.md § The local set).

  local.py up <job> [--wait SECONDS]   start what the job needs and print {"parts": {key: url or null},
                                       "missing": {key: why}} as JSON. For a part: itself and every part
                                       it is built against. For a job with parts: all of them. A set that
                                       this job already runs is started afresh
  local.py down <job>                  stop the set this job started
  local.py link <part>                 only link the packages this part is built against, for the builder
  local.py unlink <part>               put the installed packages back
  local.py clean <part>                exit code 1 when a commit of this part depends on a local path
  local.py show                        what is running now

Exit code 5: still starting after nine minutes; run the same command again to go on waiting. The set
starts in a process of its own, so a command that is cut off costs nothing. Exit code 4: another job's
set is running (one at a time on this machine), or a part this one is built against is being changed.
--wait tries again for that long first. Exit code 1: something did not start; the message names its log. Logs are in ~/.claude/foundry/local/, which no page serves.

How each repo runs is in its config, under "local" (config-schema.md § local).
"""
import contextlib
import fcntl
import io
import json
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import board  # noqa: E402
import parts  # noqa: E402
import repos  # noqa: E402
import sessions  # noqa: E402

PORTS = range(4200, 4300)
PATIENCE = 540  # seconds one up waits: a command in a session may take ten minutes


class Failed(Exception):
    pass


class Busy(Exception):
    pass


def root():
    return os.path.join(board.home(), "local")


def state_file():
    return os.path.join(root(), "set.json")


@contextlib.contextmanager
def lock():
    os.makedirs(root(), exist_ok=True)
    with open(os.path.join(root(), "lock"), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def save(state):
    board.write_json(state_file(), state)


# ---- processes ----

def born(pid):
    return " ".join(subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True).stdout.split())


def group_alive(pid):
    try:
        os.killpg(pid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def ours(p):
    """Whether the group is still the one we started: its leader is, or has gone and left children."""
    now = born(p["pid"])
    return now == p["born"] if now else group_alive(p["pid"])


def stop(procs):
    left = [p for p in reversed(procs) if ours(p)]
    for sig, wait in ((signal.SIGTERM, 10), (signal.SIGKILL, 5)):
        for p in left:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(p["pid"], sig)
        end = time.time() + wait
        while left and time.time() < end:
            for p in left:  # one we started in this run stays a zombie until it is waited for
                with contextlib.suppress(ChildProcessError):
                    os.waitpid(p["pid"], os.WNOHANG)
            left = [p for p in left if group_alive(p["pid"])]
            time.sleep(0.1)


def answering(port):
    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        with socket.socket(family, socket.SOCK_STREAM) as s:
            s.settimeout(1)
            try:
                if s.connect_ex((host, port)) == 0:
                    return True
            except OSError:
                pass
    return False


def closed(port):
    """Nothing answers on the port, on either kind of local address, and we could take it."""
    if answering(port):
        return False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def free(taken, wish=None):
    for p in ([wish] if isinstance(wish, int) else []) + list(PORTS):
        if p not in taken and not os.path.islink(os.path.join(board.home(), "ports", str(p))) and closed(p):
            taken.add(p)
            return p
    raise Failed("no free port between %d and %d" % (PORTS[0], PORTS[-1]))


# ---- what a repo's config says ----

def config(job):
    c = repos.read(os.path.join(os.path.expanduser(job.get("repo_path") or ""), ".claude", "foundry", "config.json"))
    local, preview = dict(c.get("local") or {}), c.get("preview") or {}
    if not local.get("run") and not local.get("output") and preview.get("command"):
        local["run"], local["url"] = preview["command"], local.get("url") or preview.get("url")
    return local


def fill(text, values, quote=False):
    def one(m):
        if m.group(1) not in values:
            raise Failed("the config uses {%s}, which means nothing here" % m.group(1))
        v = str(values[m.group(1)])
        return shlex.quote(v) if quote and m.group(1) == "worktree" else v
    return re.sub(r"\{([a-z_]+(?:\.[a-z_]+)?)\}", one, text)


def tree(job):
    path = os.path.expanduser(job.get("worktree") or "")
    return path if path and os.path.isdir(path) else None


def closure(job_dir, job):
    """The parts to run, what is built against first. A landed part is not run: the others use the shared one."""
    if job.get("part"):
        parent = next((j for _, j in board.every_job(board.home()) if j["id"] == job["parent"]), None) or parts.die("its job is gone")
        want, by = {job["id"]}, {j["id"]: (d, j) for d, j in parts.children(parent)}
        while True:
            more = {n["part"] for i in want for n in by[i][1].get("needs") or [] if n["for"] == "build" and n["part"] in by} - want
            if not more:
                break
            want |= more
    else:
        by = {j["id"]: (d, j) for d, j in parts.children(job)}
        want = set(by)
        if not by:
            parts.die("this job has no parts; its preview is enough (preview.md)")
    out, todo = [], [by[i] for i in by if i in want]
    while todo:
        ready = [x for x in todo if not any(n["part"] in [t[1]["id"] for t in todo] for n in x[1].get("needs") or [])] or todo[:1]
        out += ready
        todo = [x for x in todo if x not in ready]
    return [x for x in out if x[1]["id"] == job["id"] or not x[1].get("landed") and x[1]["status"] != "abandoned"]


def settled(me, chosen):
    for _, j in chosen:
        if j["id"] != me["id"] and j["status"] in ("queued", "build", "verify"):
            raise Busy("%s is being changed now" % board.name(j))


# ---- linking ----

def spot(job, package):
    if not re.fullmatch(r"(@[\w.-]+/)?[\w-][\w.-]*", package):
        raise Failed("not a package name: %r" % package)
    here = os.path.join(tree(job), "node_modules", *package.split("/"))
    return here, os.path.join(root(), job["id"], "installed", package.replace("/", "+"))


def link(job, package, target):
    here, kept = spot(job, package)
    if os.path.islink(here) and os.path.realpath(here) == os.path.realpath(target):
        return
    os.makedirs(os.path.dirname(here), exist_ok=True)
    if os.path.lexists(here):
        remove(kept)
        os.makedirs(os.path.dirname(kept), exist_ok=True)
        shutil.move(here, kept)
    os.symlink(target, here)


def remove(path):
    if os.path.islink(path) or os.path.isfile(path):
        os.remove(path)
    elif os.path.isdir(path):
        shutil.rmtree(path)


def unlink(job):
    if not tree(job):
        return []
    done = []
    for use in (config(job).get("uses") or {}).values():
        if not use.get("link"):
            continue
        here, kept = spot(job, use["link"])
        if os.path.islink(here) and os.path.realpath(here).startswith(os.path.realpath(os.path.join(board.home(), "worktrees")) + os.sep):
            os.remove(here)
            if os.path.lexists(kept):
                shutil.move(kept, here)
            done.append(use["link"])
    return done


def shell(job, what, command, env, log):
    with open(log, "ab") as f:
        try:
            p = subprocess.run(["sh", "-c", command], cwd=tree(job), env=env, stdin=subprocess.DEVNULL, stdout=f, stderr=f, timeout=900)
        except subprocess.TimeoutExpired:
            raise Failed("%s: its %s took more than 15 minutes; see %s" % (job["part"], what, log))
    if p.returncode:
        raise Failed("%s: its %s failed; see %s" % (job["part"], what, log))


def built_from(job):
    p = subprocess.run(["git", "-C", tree(job), "rev-parse", "HEAD"], capture_output=True, text=True)
    return p.stdout.strip()


def build(job, local, env):
    shell(job, "build", fill(local["build"], {"worktree": tree(job)}, True), env, log_file(job, "build"))
    with open(os.path.join(root(), job["id"], "built"), "w") as f:
        f.write(built_from(job))


def stale(job, local):
    """Whether what it built is missing, or older than its last commit."""
    try:
        with open(os.path.join(root(), job["id"], "built")) as f:
            return f.read() != built_from(job) or not os.path.isdir(os.path.join(tree(job), local.get("output") or ""))
    except OSError:
        return True


def log_file(job, name):
    d = os.path.join(root(), job["id"])
    os.makedirs(d, mode=0o700, exist_ok=True)
    path = os.path.join(d, name + ".log")
    os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600))
    return path


def environment(local, values):
    env = sessions.clean_env()
    for k in local.get("unset") or []:
        env.pop(k, None)
    env.update({k: fill(str(v), values) for k, v in (local.get("env") or {}).items()})
    return env


def links(job, chosen):
    """{package: its part}, for what this part takes as a package from the others."""
    uses = config(job).get("uses") or {}
    needs = {n["part"] for n in job.get("needs") or []}
    return {uses[j["repo"]]["link"]: j for _, j in chosen if j["id"] in needs and (uses.get(j["repo"]) or {}).get("link") and tree(j)}


def prepare(job, chosen):
    """Link this part's packages; each must have been built first."""
    found = links(job, chosen)
    for package, j in found.items():
        out = config(j).get("output")
        if not out or not os.path.isdir(os.path.join(tree(j), out)):
            raise Failed("%s: nothing is built at %r, its local.output" % (j["part"], out))
        link(job, package, tree(j))
    return {package: os.path.join(tree(j), config(j)["output"]) for package, j in found.items()}


# ---- starting ----

def start(state, job, name, command, cwd, env):
    log = log_file(job, name)
    with open(log, "ab") as f:
        p = subprocess.Popen(["sh", "-c", command], cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=f, stderr=f, start_new_session=True)
    state["procs"].append({"part": job["part"], "name": name, "pid": p.pid, "born": born(p.pid), "log": log})
    save(state)
    return p, log


def until(ok, p, log, what, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if ok():
            return
        if p.poll() is not None and not group_alive(p.pid):
            raise Failed("%s stopped by itself; see %s" % (what, log))
        time.sleep(0.3)
    raise Failed("%s was not ready in %d seconds; see %s" % (what, seconds, log))


def answers(url, strict):
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with direct.open(url, timeout=3):
            return True
    except urllib.error.HTTPError as e:
        return not strict and e.code < 500
    except (OSError, ValueError):
        return False


def fresh(folder, since):
    """The package was built after we asked, and has been quiet for two seconds."""
    try:
        times = [os.lstat(os.path.join(d, n)).st_mtime for d, _, ns in os.walk(folder) for n in ns]
    except FileNotFoundError:  # it is being written right now
        return False
    return bool(times) and max(times) >= since and time.time() - max(times) > 2


def fixed(job):
    """Whether the part's address is written out in its config, so its port must be set aside first."""
    local = config(job)
    return "{port}" not in json.dumps([local.get("run"), local.get("url"), local.get("env")])


def address(job, taken):
    """(its ports, its url), chosen before anything starts, so that two parts can each be given the
    other's address. A package has neither. LookupError when the part cannot run here."""
    if not tree(job):
        raise LookupError("it has no working copy")
    local = config(job)
    if not local.get("run") and not local.get("output"):
        raise LookupError("its repo has no local settings (config-schema.md § local)")
    if local.get("output"):
        return {}, None
    if not local.get("url") and "{port}" not in json.dumps([local["run"], local.get("env")]):
        raise Failed("%s: its local settings give neither a url nor a {port}, so nobody could reach it" % job["part"])
    ports = {}
    if not fixed(job):
        ports["port"] = free(taken, local.get("port"))
    else:
        m = re.search(r":(\d+)", local["url"])
        if m:
            port = int(m.group(1))
            if port in taken or not closed(port):
                raise Failed("%s: its port %d is in use" % (job["part"], port))
            taken.add(port)
            ports["fixed"] = port
    for h in local.get("helpers") or []:
        ports[h["name"] + ".port"] = free(taken)
    return ports, fill(local.get("url") or "http://localhost:{port}", {"worktree": tree(job), **ports})


def still_free(job, what, port):
    if port and not closed(port):
        raise Failed("%s: another program took port %d, meant for its %s, while the set was starting; try again" % (job["part"], port, what))


def run(state, job, chosen, urls, ports):
    """Start one part. Returns the wait for it to be ready."""
    local, url = config(job), urls[job["part"]]
    values = {"worktree": tree(job), "port": "", **ports}
    seconds = local.get("timeout") or 120
    env = environment(local, values)
    os.makedirs(os.path.join(root(), job["id"]), mode=0o700, exist_ok=True)
    linked = prepare(job, chosen)
    if local.get("build"):
        build(job, local, env)
    if local.get("output"):  # a package: others link it
        if local.get("run"):
            since = time.time()
            p, log = start(state, job, "run", fill(local["run"], values, True), tree(job), env)
            until(lambda: fresh(os.path.join(tree(job), local["output"]), since), p, log, job["part"], seconds)
        if not os.path.isdir(os.path.join(tree(job), local["output"])):
            raise Failed("%s: nothing is built at %s, its local.output" % (job["part"], local["output"]))
        return lambda: None
    for h in local.get("helpers") or []:
        own = ports[h["name"] + ".port"]
        still_free(job, h["name"], own)
        folder = os.path.join(root(), job["id"], h["name"])
        os.makedirs(folder, exist_ok=True)
        p, log = start(state, job, h["name"], fill(h["run"], {**values, "port": own}, True), folder, env)
        until(lambda: answering(own), p, log, "%s's %s" % (job["part"], h["name"]), 30)
    for _, j in chosen:
        for k, v in ((local.get("uses") or {}).get(j["repo"]) or {}).get("env", {}).items():
            if urls.get(j["part"]) and j is not job:
                env[k] = fill(str(v), {**values, "url": urls[j["part"]]})
    values["vite_config"] = ""
    if linked and "{vite_config}" in local["run"]:
        own = os.path.join(root(), job["id"], "vite-linked.mjs")
        shutil.copyfile(os.path.join(HERE, "vite-linked.mjs"), own)
        values["vite_config"] = "--config " + shlex.quote(own)
        # Vite plugins leave a node_modules folder alone; anywhere else they compile every library again.
        cache = os.path.join(root(), job["id"], "node_modules", ".vite")
        env["FOUNDRY_LINKED"] = json.dumps({"root": tree(job), "cache": cache, "packages": linked})
    cwd = tree(job)
    if local.get("cwd") == "empty":
        cwd = os.path.join(root(), job["id"], "empty")
        remove(cwd)
        os.makedirs(cwd)
    still_free(job, "own address", ports.get("port") or ports.get("fixed"))
    p, log = start(state, job, "run", fill(local["run"], values, True), cwd, env)
    probe = fill(local["ready"], values) if local.get("ready") else None
    return lambda: until(lambda: answers(probe or url, bool(probe)), p, log, job["part"], seconds)


def up(job_dir, job):
    old = repos.read(state_file())
    if old.get("job") and old["job"] != job["id"]:
        starting = old.get("pid") and born(old["pid"]) == old.get("born")
        if starting or any(ours(p) for p in old.get("procs") or []):
            raise Busy("the local set of %s is running" % old.get("code"))
    chosen = closure(job_dir, job)
    settled(job, chosen)
    stop(old.get("procs") or [])
    state = {"job": job["id"], "code": board.code(job), "pid": os.getpid(), "born": born(os.getpid()), "procs": [], "parts": {}, "missing": {}}
    save(state)
    return state, chosen


def bring_up(args):
    wait = 0
    if "--wait" in args:
        i = args.index("--wait")
        wait, args = int(args[i + 1]), args[:i] + args[i + 2:]
    end = time.time() + wait
    while True:
        job_dir, job = parts.load(args[0])
        try:
            with lock():
                state, chosen = up(job_dir, job)
            break
        except Busy as e:
            if time.time() >= end:
                parts.die(str(e), 4)
            time.sleep(min(5, max(0.2, end - time.time())))
    # The set is ours now: starting it can take minutes, and must not hold the lock.
    taken = set()
    try:
        ports, waits, serving = {}, [], set()
        for _, j in sorted(chosen, key=lambda x: not fixed(x[1])):
            try:
                ports[j["part"]], state["parts"][j["part"]] = address(j, taken)
            except LookupError as e:
                state["missing"][j["part"]] = str(e)
        for _, j in chosen:
            if j["part"] in state["parts"]:
                ready = run(state, j, chosen, state["parts"], ports[j["part"]])
                serving.add(j["part"])
                # One that was given the address of a part not started yet may need it to become ready.
                uses = config(j).get("uses") or {}
                ahead = [x for _, x in chosen if state["parts"].get(x["part"]) and x["part"] not in serving and (uses.get(x["repo"]) or {}).get("env")]
                waits.append(ready) if ahead else ready()
        for ready in waits:
            ready()
        del state["pid"], state["born"]
        save(state)
    except BaseException as e:
        stop(state["procs"])
        save({})
        if isinstance(e, Failed):
            parts.die(str(e), 1)
        raise
    print(json.dumps({"parts": state["parts"], "missing": state["missing"]}, indent=2, ensure_ascii=False))


def note(job, name):
    d = os.path.join(root(), job["id"])
    os.makedirs(d, mode=0o700, exist_ok=True)
    return os.path.join(d, name + ".json")


def working(job):
    w = repos.read(note(job, "up"))
    return w if w.get("pid") and born(w["pid"]) == w.get("born") else None


def cmd_up(args):
    """Have bring_up run in a process of its own, and wait for what it says."""
    _, job = parts.load(args[0])
    result = note(job, "result")
    with lock():
        if not working(job) and not os.path.exists(result):
            p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "_up", *args], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            board.write_json(note(job, "up"), {"pid": p.pid, "born": born(p.pid)})
    end = time.time() + PATIENCE
    while not os.path.exists(result) and working(job) and time.time() < end:
        time.sleep(0.2)
    if working(job) and not os.path.exists(result):
        parts.die("still starting; run this again to go on waiting", 5)
    r = repos.read(result)
    remove(result)
    if not r:
        parts.die("it ended without a word; see the logs in " + os.path.join(root(), job["id"]), 1)
    if r["code"]:
        sys.stderr.write(r["said"])
        sys.exit(r["code"])
    print(r["said"], end="")


def cmd_worker(args):
    _, job = parts.load(args[0])
    said, code = io.StringIO(), 1
    try:
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            bring_up(args)
        code = 0
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 1
    except Exception as e:
        said.write("local.py: %s: %s\n" % (type(e).__name__, e))
    if code != 143:  # stopped by down, which wants no answer
        board.write_json(note(job, "result"), {"code": code, "said": said.getvalue()})


def cmd_down(args):
    _, job = parts.load(args[0])
    with lock():
        w = working(job)
        if w:  # still starting: it stops what it has started
            stop([w])
        remove(note(job, "result"))
        state = repos.read(state_file())
        if state.get("job") != job["id"]:
            print("this job has no set running")
            return
        stop(state.get("procs") or [])
        save({})
    print("stopped")


def cmd_link(args):
    job_dir, job = parts.load(args[0])
    if not job.get("part") or not tree(job):
        parts.die("link needs a part with a working copy")
    chosen = closure(job_dir, job)
    found = links(job, chosen)
    for package, j in found.items():
        local = config(j)
        if local.get("build") and stale(j, local):
            try:
                build(j, local, environment(local, {"worktree": tree(j)}))
            except Failed as e:
                parts.die(str(e), 1)
    try:
        prepare(job, chosen)
    except Failed as e:
        parts.die(str(e), 1)
    print("linked: %s" % ", ".join("%s from %s" % (p, board.code(j)) for p, j in found.items()) if found else "nothing to link")


def cmd_unlink(args):
    _, job = parts.load(args[0])
    print("put back: %s" % (", ".join(unlink(job)) or "nothing was linked"))


def cmd_clean(args):
    _, job = parts.load(args[0])
    wt = tree(job) or parts.die("it has no working copy")
    p = subprocess.run(["git", "-C", wt, "diff", "origin/%s...HEAD" % job["base"], "--", "*package.json", "*package-lock.json", "*yarn.lock", "*pnpm-lock.yaml"],
                       capture_output=True, text=True)
    if p.returncode:
        parts.die("cannot compare with origin/%s: %s" % (job["base"], p.stderr.strip()), 1)
    bad = [x for x in p.stdout.splitlines() if x.startswith("+") and not x.startswith("+++") and re.search(r"(link|file|portal):", x)]
    if bad:
        print("a commit depends on a local path:\n" + "\n".join(bad[:20]))
        sys.exit(1)
    print("clean")


def cmd_show(args):
    s = repos.read(state_file())
    print("%s: %s" % (s["code"], json.dumps(s["parts"])) if any(ours(p) for p in s.get("procs") or []) else "nothing is running")


def main(argv):
    cmds = {"up": cmd_up, "down": cmd_down, "link": cmd_link, "unlink": cmd_unlink, "clean": cmd_clean, "show": cmd_show, "_up": cmd_worker}
    cmd = cmds.get(argv[1] if len(argv) > 1 else "")
    if not cmd or (len(argv) < 3) != (cmd is cmd_show):
        print(__doc__.strip())
        sys.exit(0 if argv[1:] in ([], ["-h"], ["--help"]) else 2)
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(143))
    cmd(argv[2:])


if __name__ == "__main__":
    main(sys.argv)
