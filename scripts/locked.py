#!/usr/bin/env python3
"""The lock on a session that nobody started by hand (references/locked.md).

  locked.py hook <ref>    Claude Code runs this before every tool call of such a session, and instead of
                          every question it would ask: nobody is there to answer one

Claude Code's own settings do the locking: commands run in the system's sandbox, with no network, no
reading outside the repos and foundry's folders, and no writing but in the session's own folder; the
file tools have the same limits; anything not allowed is refused instead of asked.

What a report needs from outside the sandbox goes through this hook, which runs outside it. It carries
out a few exact commands itself, without a shell, and gives the session the output to print. A command
it does not know is left to the sandbox, where it can do no harm. So a mistake here fails closed.
"""
import glob
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import backlog  # noqa: E402
import board  # noqa: E402
import connections  # noqa: E402
import repos  # noqa: E402

ROOT = os.path.dirname(HERE)
TOOLS = ["Read", "Grep", "Glob", "Write", "Edit", "Bash", "Agent", "Skill", "WebSearch"]
SECRET = [".env", ".env.*", ".envrc", ".npmrc", ".yarnrc.yml", ".netrc", "*.pem", "*.key", "*.p12", "*credentials*.json", "*service-account*.json"]
# As far as such a session may take a job. Everything after these needs the user.
STATUSES = {"intake", "research", "spec", "design", "plan", "verify", "review", "approve", "post-review", "escalated"}
PLACE = {"repo", "repo_path", "remote"}   # may be set once, while the job has none
NEW = {"kind", "name", "title", "repo", "repo_path", "remote", "type", "base", "research", "tag", "source"}
SET = {"status", "waiting_on", "wait", "base", "branch", "version", "pr", "pr.head", "pr.author", "pr.draft", "round", "rounds", "run_code", "worktree", "skills_used",
       "tag", "research", "name", "title", "kind", "rework_rounds", "verify", "security", "code", "ux", "ui", "compat", "data"}
HIDDEN = re.compile(r"^git_config_|key|token|secret|passw|credential|private|auth|_dsn$|_uri$|database_url|mongo|redis", re.I)   # variables no command gets
STARTUP = (".zshenv", ".zprofile", ".zshrc", ".zlogin", ".bashrc", ".bash_profile", ".profile")
WORD = r"[\w][\w./-]*"


class No(Exception):
    """Why a command is refused. Claude reads it."""


def home(*parts):
    return os.path.realpath(os.path.join(board.home(), *parts))


def folder(ref):
    return home("locked", ref)


def hidden():
    """Names of variables that may hold a secret: those here now, and those the user's shell sets."""
    names = set(os.environ)
    for f in STARTUP:
        try:
            with open(os.path.expanduser("~/" + f), encoding="utf-8", errors="replace") as r:
                names.update(re.findall(r"(?:^|[\s;&])(?:export|typeset -x|declare -x)\s+([A-Za-z_]\w*)", r.read()))
        except OSError:
            continue
    return sorted(n for n in names if HIDDEN.search(n) and re.fullmatch(r"[A-Za-z_]\w*", n))


def temp(ref):
    """A temporary folder for this session alone: the usual one is shared by every Claude session here."""
    return "/private/tmp/foundry-" + hashlib.sha256((board.home() + ref).encode()).hexdigest()[:10] if sys.platform == "darwin" else os.path.join(folder(ref), "tmp")


DOOR = False   # set for the hook of a session that was started for the door: it stays held to it, whatever became of the record


def opens(ref):
    """{repo: (path, owner/name)} for a request that came through the door, None for one that may read every repo."""
    only = connections.allowed(ref)
    return {} if only is None and DOOR else only


def not_for(only, plain=True):
    """What tells of repos that a connection does not open: their names, what people call them, and where they are on GitHub.
    Without plain, names that are ordinary words, such as api, count only with their owner before them."""
    known, said = repos.paths(), set()
    for n in {str(j.get("repo")) for _, j in board.every_job(board.home()) if j.get("repo")} | set(known):
        if n in only:
            continue
        said.add(n)
        if n in known:
            said |= {x for x in [origin(known[n])] + list((repos.read(os.path.join(known[n], ".claude", "foundry", "config.json")).get("intake") or {}).get("names") or []) if isinstance(x, str) and len(x) > 2}
    said = {n for n in said if plain or not re.fullmatch(r"[^\W\d_]+", n)}
    return re.compile("|".join(r"(?<![\w-])%s(?![\w-])" % re.escape(n) for n in sorted(said)) or r"(?!)", re.I)


def paths(ref):
    """{repo: path} this session may know of."""
    only = opens(ref)
    return repos.paths() if only is None else {n: p for n, (p, _) in only.items()}


def lessons(ref):
    """A copy of the agents' lessons for a session that may not know every repo, without those that name another one."""
    only, to = opens(ref), os.path.join(folder(ref), "lessons")
    names, remotes = not_for(only), {r for _, r in only.values()}
    owners = {o.split("/")[0] for o in [origin(p) for p in repos.paths().values()] if o}
    known = re.compile(r"github\.com[/:]([\w.-]+/[\w-]+)|(?<![\w./-])((?:%s)/[\w-]+)" % "|".join(map(re.escape, sorted(owners)) if owners else [r"(?!)"]), re.I)
    elsewhere = lambda t: names.search(t) or any((a or b).lower() not in remotes for a, b in known.findall(t))
    shutil.rmtree(to, ignore_errors=True)
    os.makedirs(to, mode=0o700)
    for f in os.listdir(home("lessons")) if os.path.isdir(home("lessons")) else []:
        if f.endswith(".md"):
            with open(home("lessons", f), encoding="utf-8", errors="replace") as r:
                sections = re.split(r"(?m)^(?=#)", r.read())
            kept, out = [], None
            for s in sections:
                level = len(re.match(r"#*", s).group(0))
                if out and level > out:  # still under a heading that names another repo
                    continue
                out = level if level and elsewhere(s.partition("\n")[0]) else None
                if out:
                    continue
                kept += [p for p in re.split(r"(?m)^(?=[-*] )", s) if not elsewhere(p)]  # one lesson each, with the lines that belong to it
            with open(os.path.join(to, f), "w", encoding="utf-8") as w:
                w.write("".join(kept))
    return to


def settings(ref):
    """What Claude Code enforces on the session of this request."""
    rule = lambda tool, path: "%s(/%s/**)" % (tool, path)
    own, jobs = folder(ref), home("jobs")
    every, only = sorted({os.path.realpath(p) for p in repos.paths().values()}), opens(ref)
    if only is None:
        readable, closed = every + [jobs, home("inbox"), home("repos"), home("lessons"), home("worktrees"), ROOT], []
    else:  # its own job, and the repos of its connection. The system keeps it from the rest of the home folder; what lies elsewhere is named
        jobs = own_job(ref)[0]
        if not jobs:
            raise No("a request from the door has its job before its session starts")
        readable = sorted(p for p, _ in only.values()) + [home("repos", n) for n in sorted(only)] + [jobs, tree(jobs), ROOT]
        closed = [p for p in every if p not in readable and not any(inside(r, p) for r in readable)] + [home("inbox"), home("lessons"), home("door"), home("events")]
    fixed = [p for p in readable if p != jobs]
    shared = [p for p in {"/tmp/claude-%d" % os.getuid(), "/private/tmp/claude-%d" % os.getuid()}]
    # Foundry's own files, beside the folders it may read.
    # What Claude Code would load as settings from the folder the session starts in.
    config = [os.path.join(own, n) for n in ("lock.json", ".claude", ".mcp.json", "CLAUDE.md", "CLAUDE.local.md")]
    rest = [home(n) for n in ("settings.json", "sessions.json", "told.json", "repos.json", "backlog.md", "board.json", "listen-slack.json", "listen-slack.log", "slack-venv", "held", "answers", "notes.json", "serve.log", "connections.json")]
    hook = "%s %s hook %s%s" % (shlex.quote(sys.executable), shlex.quote(os.path.abspath(__file__)), ref, "" if only is None else " door")
    claude = os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude")
    return {
        # The user's own instructions name other work, and what such a session writes may be told in a chat.
        **({} if only is None else {"claudeMdExcludes": [os.path.join(claude, n) for n in ("CLAUDE.md", "CLAUDE.local.md", "rules/**")]}),
        "env": {"CLAUDE_CODE_TMPDIR": temp(ref), "CLAUDE_CODE_SUBPROCESS_ENV_SCRUB": "1"},
        "permissions": {
            "defaultMode": "dontAsk",
            "additionalDirectories": readable,
            "blockReadsOutsideWorkingDirectories": True,
            "blockWritesOutsideWorkingDirectories": True,
            "allow": ["Agent", "Skill", "WebSearch", rule("Edit", own), rule("Edit", jobs)],
            "deny": ["AskUserQuestion", "WebFetch", "mcp__*"] + [rule("Edit", p) for p in fixed] + [rule("Read", p) for p in closed] + ["Read(//**/%s)" % s for s in SECRET],
        },
        "sandbox": {
            "enabled": True, "failIfUnavailable": True, "allowUnsandboxedCommands": False, "autoAllowBashIfSandboxed": True,
            "network": {"strictAllowlist": True, "allowedDomains": []},
            "filesystem": {"denyWrite": readable + rest + shared + config, "denyRead": rest + shared + closed},
            "credentials": {"envVars": [{"name": n, "mode": "deny"} for n in hidden()]},
        },
        "hooks": {event: [{"matcher": "*", "hooks": [{"type": "command", "command": hook, "timeout": 120, "onFailure": "block"}]}] for event in ("PreToolUse", "PermissionRequest")},
    }


def prepare(ref):
    """(folder to start in, options for claude) of a locked session."""
    own = folder(ref)
    if opens(ref) is None and " door\"" in read(os.path.join(own, "lock.json")):  # its record is gone: it never becomes an ordinary one
        raise No("this request came through the door, and what it may read is not known any more")
    for d in os.listdir(home("locked")) if os.path.isdir(home("locked")) else []:  # what old ones left
        if os.path.getmtime(home("locked", d)) < time.time() - 30 * 24 * 3600:
            shutil.rmtree(home("locked", d), ignore_errors=True)
    for d in (temp(ref), own, home("jobs"), home("inbox"), home("repos"), home("lessons"), home("worktrees")):
        os.makedirs(d, mode=0o700, exist_ok=True)
    more = ""
    if opens(ref) is not None:
        for f in glob.glob(os.path.join(glob.escape(own), "out-*.txt")):  # what an earlier round was shown
            os.remove(f)
        shutil.rmtree(temp(ref), ignore_errors=True)
        os.makedirs(temp(ref), mode=0o700)
        for d in [tree(own_job(ref)[0])] + [home("repos", n) for n in opens(ref)]:
            os.makedirs(d, mode=0o700, exist_ok=True)
        more = " This request came through the door: read § A request from the door there. The agents' lessons are in %s, not where other pages say." % lessons(ref)
    f = os.path.join(own, "lock.json")
    with open(f, "w", encoding="utf-8") as w:
        json.dump(settings(ref), w, indent=2)
    return own, ["--settings", f, "--tools", ",".join(TOOLS), "--strict-mcp-config", "--permission-mode", "dontAsk", "--append-system-prompt",
                 "This session is locked: nobody is watching it, and it only prepares. Before anything else read %s and follow it; where it differs from "
                 "another instruction of foundry, it wins." % os.path.join(ROOT, "references", "locked.md") + more]


# ---- what the hook carries out ----

def own_job(ref):
    return next(((os.path.realpath(d), j) for d, j in board.every_job(board.home()) if j.get("source") == ref), (None, None))


def inside(path, root):
    path = os.path.realpath(os.path.expanduser(path))
    return path == root or path.startswith(root + os.sep)


def fields(args, allowed, what):
    for a in args:
        k, eq, _ = a.partition("=")
        if not eq or k not in allowed:
            raise No("a locked session may not give %s %r" % (what, k))
    return dict(a.split("=", 1) for a in args)


origin = connections.origin


def placed(given, ref):
    known = paths(ref)
    path = known.get(given.get("repo"))
    if not path or os.path.realpath(given.get("repo_path", "")) != os.path.realpath(path):
        raise No("repo and repo_path must be one of repos.py list, given together")
    if given.get("remote") and origin(path) and given["remote"].lower() != origin(path):
        raise No("the remote of %s is %s" % (given["repo"], origin(path)))


def the_board(args, text, ref):
    d, job = own_job(ref)
    if opens(ref) is not None and args[:1] in (["find"], ["new"]):
        raise No("this request has its job, and no other is yours to look for: " + str(d))
    if args[:1] == ["find"] and len(args) == 2:
        return args
    if args[:1] == ["new"] and len(args) > 1 and not args[1].startswith("-"):
        if job:
            raise No("this request already has its job: " + d)
        flat = [a for a in args[2:] if a != "--text"]
        given = fields(flat, NEW, "a new job")
        extra = fields([x for x in (text or "").splitlines() if x.strip()], {"name", "title"}, "a new job") if text else {}
        repo = given.get("repo")
        if set(given) & set(extra):
            raise No("give each field once")
        if repo:
            placed(given, ref)
        if not repo and (given.get("repo_path") or given.get("remote")):
            raise No("without a repo there is no repo_path or remote")
        if given.get("source") != ref:
            raise No("source must be " + ref)
        return args
    if args[:1] == ["set"] and len(args) > 2:
        if not d or not inside(args[1], d) or os.path.realpath(args[1]) != d:
            raise No("only the job of this request can be changed" + (": " + d if d else "; create it first"))
        rest, plain = list(args[2:]), []
        while rest:
            a = rest.pop(0)
            if a == "--chip" and rest and rest[0].isdigit():
                rest.pop(0)
            elif a == "--note" and rest:
                rest.pop(0)
            elif a.startswith("--"):
                raise No("board.py set takes only --chip and --note here")
            else:
                plain.append(a)
        given = fields(plain, SET | (PLACE if not job.get("repo") else set()), "a job")
        if PLACE & set(given):
            placed(given, ref)
        if given.get("status", "plan") not in STATUSES:
            raise No("a locked session stops at the plan, or at a review's post-review. Set waiting_on=you there and finish; the user goes on from it")
        if given.get("run_code", "false") != "false":
            raise No("a locked session never runs a project's code: run_code=false")
        if "worktree" in given and os.path.realpath(os.path.expanduser(given["worktree"])) != tree(d):
            raise No("the worktree of this job is " + tree(d))
        return args
    raise No("a locked session may use board.py new, set and find only")


def the_backlog(args, _, ref):
    if opens(ref) is not None:
        raise No("the backlog is not needed here: this request is taken and linked already")
    if args == ["take", "--ref", ref] or args[:1] == ["list"] or (args[:1] in (["link"], ["release"], ["close"]) and args[1:2] == [ref]):
        return args
    raise No("a locked session may take, link, release and close its own request only: " + ref)


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def tree(job_dir):
    return home("worktrees", os.path.basename(job_dir))


def git_does(args):
    """The subcommand of a git command and what follows it."""
    rest = list(args)
    while rest and rest[0].startswith("-"):
        rest = rest[2:] if rest[0] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else rest[1:]
    return rest[:1], rest[1:]


def leaves(words):
    """Whether a command needs what is outside the sandbox: GitHub, or foundry's own files."""
    words = list(words)
    while words and re.fullmatch(r"\w+=.*", words[0], re.S):
        words.pop(0)
    name, args = os.path.basename(words[0]) if words else "", words[1:]
    if name == "git":
        do, rest = git_does(args)
        return do in (["fetch"], ["pull"], ["push"], ["clone"]) or do == ["worktree"] and rest[:1] in (["add"], ["remove"])
    return name == "gh" or bool(re.fullmatch(r"python3?(\.\d+)?", name) and args and ours(args[0]))


def ours(path):
    return os.path.realpath(os.path.expanduser(path)).startswith(os.path.realpath(HERE) + os.sep)


def the_git(args, ref):
    known = {os.path.realpath(p) for p in paths(ref).values()}
    if len(args) < 3 or args[0] != "-C" or os.path.realpath(os.path.expanduser(args[1])) not in known:
        raise No("write it as git -C <repo_path of a known repo> …")
    repo, do = os.path.realpath(os.path.expanduser(args[1])), [a for a in args[2:] if a not in ("-q", "--quiet")]
    d, _ = own_job(ref)
    safe = ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false"]   # no program of the repo's runs
    if token(next((n for n, p in repos.paths().items() if os.path.realpath(p) == repo), None)):
        safe += ["-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential"]
    safe += ["-C", repo]
    if do[:2] == ["fetch", "origin"] and all(re.fullmatch(WORD, a) for a in do[2:]):
        return safe + ["fetch", "--no-recurse-submodules", "--no-auto-maintenance"] + do[1:]
    if do[:2] == ["worktree", "add"] and d and len(do) == 5 and do[2] == "--detach" and os.path.realpath(os.path.expanduser(do[3])) == tree(d) and re.fullmatch(WORD, do[4]):
        return safe + ["worktree", "add", "--detach", tree(d), do[4]]
    if do[:2] == ["worktree", "remove"] and d and [os.path.realpath(os.path.expanduser(a)) for a in do[2:] if a != "--force"] == [tree(d)]:
        return safe + ["worktree", "remove", "--force", tree(d)]
    raise No("outside the sandbox git may only fetch from origin, and add (--detach) or remove this job's worktree" + (": " + tree(d) if d else ""))


API = re.compile(r"(?:|pulls(?:/\d+(?:/(?:files|commits|comments|reviews))?)?|pulls/comments/\d+|issues(?:/\d+(?:/comments)?)?|issues/comments/\d+|commits(?:/[\w.-]+(?:/(?:check-runs|status|comments))?)?|"
                 r"compare/[\w.-]+|branches(?:/[\w.-]+)?|tags|releases|readme|languages|contents(?:/[\w.-]+)*|git/(?:trees|blobs|commits)/[\w.-]+)/?")


VALUED = {"--json": "--json", "--jq": "--jq", "-q": "--jq", "--repo": "--repo", "-R": "--repo", "--limit": "--limit", "-L": "--limit", "--state": "--state", "-s": "--state", "--search": "--search", "-S": "--search"}
SIMPLE = {"--comments", "--name-only", "--patch", "--paginate", "--required"}


def gh_words(args):
    """({option: value}, the other words) of a gh command, read as gh reads it: each option takes exactly the word after it.
    An option given twice, or one whose value looks like an option, is refused: that is how a word is made to mean another."""
    opts, plain, rest = {}, [], list(args)
    while rest:
        a = rest.pop(0)
        name, eq, value = a.partition("=")
        if not a.startswith("-"):
            plain.append(a)
        elif a in SIMPLE:
            opts[a] = ""
        elif name in VALUED:
            if not eq:
                if not rest or rest[0].startswith("-"):
                    raise No("give %s a value" % name)
                value = rest.pop(0)
            if VALUED[name] in opts:
                raise No("give %s once" % name)
            opts[VALUED[name]] = value
        else:
            raise No("a locked session may not give gh " + name)
    return opts, plain


ONE = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)(?:/(?:pull|issues)/\d+)?/?")


def within(args, only):
    """Raise No unless a gh command names a repo of the connection, and no other in any way."""
    remotes = {r for _, r in only.values()}
    no = No("this request may read only %s on GitHub; name one of them, as owner/name or by its address" % (", ".join(sorted(remotes)) or "nothing"))
    opts, plain = gh_words(args)
    named = {opts["--repo"].lower()} if "--repo" in opts else set()
    if not re.fullmatch(r"[\w\s.,#/-]*", opts.get("--search", "")) or re.search(r"\b(?:OR|AND|NOT)\b", opts.get("--search", ""), re.I):  # repo:x, or brackets that end the part held to one repo
        raise No("a search here takes plain words only, without quotes, brackets, colons, or, and, not")
    if re.search(r"closingIssues|closedByPull|project", opts.get("--json", ""), re.I):
        raise No("those fields can show other repos; leave them out")
    if plain[:1] == ["api"]:
        for a in plain[1:]:
            path = a.split("?")[0].lstrip("/").split("/")
            if path[0] != "repos" or len(path) < 3 or not API.fullmatch("/".join(path[3:])):  # a timeline or a list of sub-issues shows those of other repos
                raise no
            named.add("/".join(path[1:3]).lower())
    else:
        for a in plain[2:]:
            m = ONE.fullmatch(a)
            if m or plain[:2] == ["repo", "view"]:
                named.add((m.group(1) if m else a).lower())
            elif not re.fullmatch(r"\d+", a):  # a pull request or an issue by its number; a branch may be given as owner:branch
                raise no
    if not named or not named <= remotes:
        raise no


def the_gh(args, _=None):
    if args == ["auth", "status"]:
        return args
    opts, plain = gh_words(args)
    if re.search(r"\benv\b|\$ENV", opts.get("--jq", ""), re.I):
        raise No("a --jq program may not read the environment")
    if "--repo" in opts and not re.fullmatch(r"[\w.-]+/[\w.-]+", opts["--repo"]):
        raise No("give a repo as owner/name")
    if any("://" in a and not a.startswith("https://github.com/") for a in plain + [v for k, v in opts.items() if k not in ("--jq", "--search")]):
        raise No("only addresses at https://github.com/")
    if plain[:1] == ["api"]:
        if len(plain) == 2 and re.fullmatch(r"/?(repos/[\w./?=&%-]+|user)", plain[1]) and ".." not in plain[1] and set(opts) <= {"--jq", "--paginate"}:
            return args
        raise No("gh api may only read: gh api repos/… with --jq and --paginate")
    if plain[:2] in (["pr", "view"], ["pr", "diff"], ["pr", "checks"], ["pr", "list"], ["issue", "view"], ["issue", "list"], ["repo", "view"]):
        if any(a.count("/") > 1 and not a.startswith("https://github.com/") for a in plain[2:]) or len(plain) > 3:
            raise No("give a pull request by its number or its https://github.com/ address, and a repo as owner/name")
        return args
    raise No("a locked session may only read GitHub: gh pr view, diff, checks and list, gh issue view and list, gh repo view, gh auth status, gh api repos/…")


def the_mkdir(args, ref):
    d, _ = own_job(ref)
    paths = [a for a in args if a != "-p"]
    if d and paths and all(inside(p, d) for p in paths):
        return ["mkdir", "-p"] + paths
    return None


def repo_of(argv, ref):
    """The known repo a command is about: the one it names, else that of the job or of the request."""
    known = paths(ref)
    named = re.search(r"(?:github\.com/|repos/|\s)([\w.-]+/[\w.-]+)", " " + " ".join(argv[1:]))
    for name, path in known.items():
        if "-C" in argv and os.path.realpath(path) == argv[argv.index("-C") + 1] or named and origin(path) == named.group(1).lower():
            return name
    _, job = own_job(ref)
    with backlog.Backlog() as b:
        line = b.find(ref) or {}
    return (job or {}).get("repo") or line.get("repo")


def token(repo):
    """The token of the account a repo's settings name, for gh and git fetch alone; {} when they name none."""
    path = repos.paths().get(repo or "")
    who = path and repos.read(os.path.join(path, ".claude", "foundry", "config.json")).get("account")
    if not isinstance(who, str) or not who:
        return {}
    p = subprocess.run(["gh", "auth", "token", "-u", who], capture_output=True, text=True)
    return {"GH_TOKEN": p.stdout.strip()} if p.returncode == 0 else {}


def plan(words, text, ref):
    """The exact command to carry out for one command of the session; None when it is not one of ours."""
    if not words:
        return None
    name, args = os.path.basename(words[0]), words[1:]
    if re.fullmatch(r"python3?(\.\d+)?", name) and args and ours(args[0]):
        script = os.path.basename(args[0])
        if args[1:] == ["--help"] and script in ("board.py", "backlog.py", "repos.py", "parts.py"):
            return [sys.executable, os.path.join(HERE, script), "--help"]
        do = {"board.py": the_board, "backlog.py": the_backlog}.get(script)
        if do:
            return [sys.executable, os.path.join(HERE, script)] + do(args[1:], text, ref)
        if script == "repos.py" and args[1:] == ["list"] and opens(ref) is not None:
            return [sys.executable, "-c", "import sys; print(sys.argv[1])", "\n".join("%s\t%s" % x for x in sorted(paths(ref).items()))]
        if script == "repos.py" and args[1:] == ["list"]:
            return [sys.executable, os.path.join(HERE, script), "list"]
        if script == "reviews.py" and args[1:] == ["posting"]:
            return [sys.executable, os.path.join(HERE, script), "posting"]
        d, _ = own_job(ref)
        if script == "parts.py" and len(args) == 3 and args[1] == "check" and d and os.path.realpath(args[2]) == d:
            if opens(ref) is not None:
                try:
                    with open(os.path.join(d, "parts.json"), encoding="utf-8") as f:
                        wanted = {str(p.get("repo")) for p in json.load(f)}
                except (OSError, ValueError, AttributeError, TypeError):
                    wanted = set()
                if wanted - set(opens(ref)):
                    raise No("foundry knows no repo called " + ", ".join(sorted(wanted - set(opens(ref)))))
            return [sys.executable, os.path.join(HERE, script), "check", d]
        raise No("a locked session may not run " + script + " that way")
    if text is not None:
        return None
    if name == "gh":
        only = opens(ref)
        if only is not None:
            if args == ["auth", "status"]:  # which accounts there are is not for it
                return [sys.executable, "-c", "print('signed in as these repos need')"]
            within(args, only)
        return ["gh"] + the_gh(args)
    if name == "git" and leaves(words):
        return the_git(args, ref)
    if name == "mkdir":
        return the_mkdir(args, ref)
    return None


def split(command):
    """[(words, heredoc text)] of commands joined with &&; None when a shell would do more than run them."""
    text, m = None, re.fullmatch(r"([^\n]*?)\s*<<\s*'(\w+)'\s*\n(.*?)\n?\2\s*", command, re.S)
    if m:
        command, text = m.group(1), m.group(3)
    command = command.replace("\\\n", " ").strip()
    if "\n" in command:
        return None
    lex = shlex.shlex(command, posix=True, punctuation_chars=True)
    lex.whitespace_split, lex.commenters = True, ""
    try:
        words = list(lex)
    except ValueError:
        return None
    # What a shell would still expand, looked for outside single quotes.
    bare = re.sub(r"'[^']*'", "", command)
    if re.search(r"[$`]", bare) or re.search(r"(?<!&)&(?!&)|[;|<>()]", re.sub(r'"[^"]*"', "", bare)):
        return None
    out, now = [], []
    for w in words:
        if w == "&&":
            out.append(now)
            now = []
        else:
            now.append(w)
    out.append(now)
    return [(ws, text if n == len(out) - 1 else None) for n, ws in enumerate(out)]


def outside(argv, ref):
    """The environment of a command carried out here: what it needs and no more, since its output is read inside."""
    keep = {"PATH", "HOME", "USER", "LOGNAME", "LANG", "TMPDIR", "FOUNDRY_HOME", "SSL_CERT_FILE"} | {k for k in os.environ if k.lower() in ("http_proxy", "https_proxy", "no_proxy")}
    if argv[0] == "git":
        keep.add("SSH_AUTH_SOCK")
    env = {k: v for k, v in os.environ.items() if k in keep}
    env.update(GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1", GH_PAGER="cat", NO_COLOR="1", FOUNDRY_BY="locked")
    if argv[0] in ("gh", "git"):
        env.update(token(repo_of(argv, ref)))
    return env


def bash(command, ref):
    """What to run in place of a command; None leaves it to the sandbox."""
    parts = split(command)
    try:
        todo = parts and [plan(words, text, ref) for words, text in parts]
    except No as x:
        raise No("%s. (references/locked.md says what a locked session can do.)" % x)
    if not todo or not all(todo):
        if any(leaves(x.replace('"', " ").split()) for x in re.split(r"[;|&\n()`$]+", command)):
            raise No("this needs to leave the sandbox, which only a few exact commands may. Run it by itself, with no pipe, redirect, variable or other command around it, "
                     "and with full paths written out; it is then carried out for you. (references/locked.md)")
        return None
    code, said = 0, ""
    for argv, (_, text) in zip(todo, parts):
        env = outside(argv, ref)
        try:
            p = subprocess.run(argv, input=text, stdin=None if text is not None else subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=100, env=env, cwd=folder(ref))
        except (OSError, subprocess.TimeoutExpired) as x:
            code, said = 1, said + "%s did not finish: %s\n" % (argv[0], type(x).__name__)
            break
        code, said = p.returncode, said + p.stdout + p.stderr
        if code:
            break
    fd, out = tempfile.mkstemp(dir=folder(ref), prefix="out-", suffix=".txt")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(said)
    return "cat %s; exit %d" % (shlex.quote(out), code)


def check(tool, given, ref):
    """The changed input of a tool call, or None. Raises No."""
    if tool not in TOOLS + ["SubagentHandback", "TaskCreate", "TaskUpdate", "TaskList", "TaskGet", "TaskOutput", "TodoWrite", "ToolSearch", "StructuredOutput"]:
        raise No("a locked session has no " + tool)
    if tool == "Agent" and given.get("isolation"):
        raise No("agents of a locked session work in the same place as it: leave out isolation")
    if tool in ("Write", "Edit"):
        path, (d, _) = given.get("file_path") or "", own_job(ref)
        for root, not_this in ((folder(ref), ("lock.json",)), (d, ("job.json", "product.json"))):
            if root and inside(path, root):
                parts = os.path.relpath(os.path.realpath(path), root).split(os.sep)
                if parts[-1].lower() not in not_this and not any(p.startswith(".") or p.upper().startswith("CLAUDE") for p in parts):  # nothing Claude Code would load
                    return None
        raise No("a locked session writes only in its own job folder" + (": " + d if d else ", which board.py new makes") + "; job.json changes through board.py, and product.json is not yours to write")
    if tool == "Bash":
        command = bash(given.get("command") or "", ref) or given.get("command") or ""
        names = [n for n in hidden() if n in os.environ]
        return dict(given, command=("unset %s; " % " ".join(names) if names else "") + command)
    return None


def answer(tool, given, ref):
    """What to say to a question Claude Code would ask. It asks before any write under ~/.claude, where the
    job folders are. A command stays in the sandbox whatever is said here, so only other tools are weighed."""
    try:
        if tool != "Bash":
            if tool not in ("Write", "Edit"):
                raise No("a locked session cannot ask for this")
            check(tool, given, ref)
        return {"behavior": "allow"}
    except No as x:
        return {"behavior": "deny", "message": str(x)}


def main(argv):
    global DOOR
    if len(argv) == 4 and argv[3] == "door":
        DOOR, argv = True, argv[:3]
    if len(argv) != 3 or argv[1] != "hook" or not re.fullmatch(r"[a-z][a-z0-9-]{2,63}", argv[2]):
        print(__doc__.strip())
        sys.exit(0 if argv[1:] in ([], ["-h"], ["--help"]) else 2)
    out = {"hookEventName": "PreToolUse"}
    try:
        call = json.load(sys.stdin)
        if call.get("hook_event_name") == "PermissionRequest":
            out = {"hookEventName": "PermissionRequest", "decision": answer(call["tool_name"], call.get("tool_input") or {}, argv[2])}
            print(json.dumps({"hookSpecificOutput": out}))
            return
        new = check(call["tool_name"], call.get("tool_input") or {}, argv[2])
        if new:
            out.update(permissionDecision="allow", updatedInput=new)
    except No as x:
        out.update(permissionDecision="deny", permissionDecisionReason=str(x))
    except Exception as x:
        out.update(permissionDecision="deny", permissionDecisionReason="the lock could not check this: " + type(x).__name__)
    if len(out) > 1:
        print(json.dumps({"hookSpecificOutput": out}))


if __name__ == "__main__":
    main(sys.argv)
