#!/usr/bin/env python3
"""Rules that people proposed in a chat, until the user weighed them (/foundry:retro).

  proposals.py list             those that wait, as JSON
  proposals.py keep <id> <home> the rule as it is to be written, from standard input. home: repo:<name> (the next job there
                                writes it into the repo's own rules), agent:<foundry-…>, working-style, or asker (the
                                program that passed it on keeps it itself, for how it talks)
  proposals.py drop <id>        it does not become a rule

Whoever proposed it hears once what became of it (door.md § Events). proposals.json: {<id>: {"connection", "repo", "words",
"from", "at", "state": new | kept | dropped, "home", "rule", "settled"}}. The id is the ref of its record in door/.
"""
import contextlib
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
import autostart  # noqa: E402
import connections  # noqa: E402
import repos  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEEP = 90 * 86400  # how long a settled one is remembered


def style():
    return os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "rules", "working-style.md")


def add(ref, name, repo, words, frm):
    """Keep a proposed rule. The same one twice changes nothing."""
    with connections.change(connections.home("proposals.json")) as data:
        for old in [r for r, p in data.items() if (p.get("settled") or time.time()) < time.time() - KEEP]:
            data.pop(old)
        new = ref not in data
        if new:
            data[ref] = {"connection": name, "repo": repo, "words": words, "from": frm, "at": time.time(), "state": "new"}
    if new:
        autostart.note(ref, "A rule was proposed%s%s: “%s”\nWeigh it with /foundry:retro. Until then it changes nothing." % (
            " by " + frm["who"] if frm.get("who") else "", " in " + frm["where"] if frm.get("where") else "", " ".join(words.split())[:300]))


def waiting():
    return [dict(p, id=r) for r, p in sorted(repos.read(connections.home("proposals.json")).items(), key=lambda x: x[1].get("at") or 0) if p.get("state") == "new"]


def place(home):
    """(file, its heading) a kept rule is written to, or None when whoever passed it on keeps it. Raises ValueError."""
    kind, _, name = home.partition(":")
    if home == "asker":
        return None
    if home == "working-style":
        return style(), "# Working style\n"
    if kind == "repo" and name in repos.paths():
        return connections.home("repos", name, "pending-rules.md"), "# Pending codebase rules\n"
    if kind == "agent" and re.fullmatch(r"foundry-[a-z-]+", name) and (name == "foundry-orchestrator" or os.path.exists(os.path.join(ROOT, "agents", name + ".md"))):
        return connections.home("lessons", name + ".md"), "# Lessons: %s\n" % name.replace("-", " ", 1)
    raise ValueError("a home is repo:<a repo foundry knows>, agent:<a foundry agent>, working-style or asker")


def write(path, heading, rule, frm):
    said = "- %s\n  Because: proposed by %s%s (%s).\n" % (rule.replace("\n", "\n  "), frm.get("who") or "someone", " in " + frm["where"] if frm.get("where") else "", time.strftime("%Y-%m-%d"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    old = ""
    with contextlib.suppress(FileNotFoundError), open(path, encoding="utf-8") as f:
        old = f.read()
    if "- %s\n" % rule.replace("\n", "\n  ") not in old:  # a try that was cut off wrote it already
        with open(path, "a", encoding="utf-8") as f:
            f.write(("" if old.endswith("\n") or not old else "\n") + ("\n" if old else heading + "\n") + said)


def settle(ref, home=None, rule=""):
    """Keep a rule in a home, or drop it, and tell whoever proposed it. Raises ValueError."""
    import door
    p = repos.read(connections.home("proposals.json")).get(ref)
    if not p or p.get("state") != "new":
        raise ValueError("no such rule waits")
    if home:
        rule = rule.strip()
        if not rule or len(rule) > 2000:
            raise ValueError("give the rule on standard input, in at most 2000 characters")
        at, said = place(home), door.fit(ref, connections.scope(p["connection"]), rule)
        if not at and not said:
            raise ValueError("this wording cannot be handed to the program: it holds a key, something about the user, or a repo it may not see. Word it without that")
        if not at and not connections.leave(ref):
            raise ValueError("the program that passed it on has no key any more; choose another home")
        if at:
            write(*at, rule, p.get("from") or {})
    # Told first: what is cut off here is settled again, and told once.
    door.say(ref, "rule", "rule", outcome="kept" if home else "dropped", text=said if home else "", yours=home == "asker")
    with connections.change(connections.home("proposals.json")) as data:
        data[ref].update(state="kept" if home else "dropped", settled=time.time(), **({"home": home, "rule": rule} if home else {}))
    autostart.note_read(ref)


def main(argv):
    a = argv[1:]
    try:
        if a == ["list"]:
            print(json.dumps(waiting(), indent=2, ensure_ascii=False))
        elif a[:1] == ["keep"] and len(a) == 3:
            settle(a[1], a[2], sys.stdin.read())
            print("kept")
        elif a[:1] == ["drop"] and len(a) == 2:
            settle(a[1])
            print("dropped")
        else:
            print(__doc__.strip())
            sys.exit(0 if a in ([], ["-h"], ["--help"]) else 2)
    except ValueError as x:
        sys.exit("proposals.py: %s" % x)


if __name__ == "__main__":
    main(sys.argv)
