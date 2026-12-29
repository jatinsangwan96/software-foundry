#!/usr/bin/env python3
"""Collect foundry's token, cost and context measurements into one lasting record.

Usage: metrics.py [--quiet]

Reads Claude Code's session logs (every foundry agent run, and the orchestrator session that
dispatched it) and the job folders, and writes FOUNDRY_HOME/metrics.json for the metrics page.
Claude Code deletes old session logs, so a run already in the record is kept when its log is gone:
the record only grows. A log that has not changed since the last collection is not read again.

Cost is an estimate at API list prices (PRICES below), the same for every version, so versions
compare fairly. It is not what a subscription is billed.
"""
import bisect
import collections
import datetime
import glob
import json
import os
import re
import sys
import tempfile

H = os.path.expanduser(os.environ.get("FOUNDRY_HOME", "~/.claude/foundry"))
CLAUDE = os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude"))
OUT = os.path.join(H, "metrics.json")
SCHEMA = 1
PARSER = 3  # bump when parsing changes: logs still on disk are read again, records of deleted ones stay

# $ per million tokens: input, cache write (5 min), cache write (1 hour), cache read, output.
# Cache reads are each model's own published price, not one fixed fraction of input.
PRICES = {
    "fable": (8.0, 10.0, 16.0, 0.20, 40.0),
    "opus": (4.0, 5.0, 8.0, 0.20, 20.0),
    "sonnet": (2.0, 2.5, 4.0, 0.10, 10.0),
    "haiku": (0.10, 0.125, 0.20, 0.01, 0.50),
}
PHASE = {
    "researcher": "research", "spec-writer": "spec", "designer": "design", "builder": "build",
    "verifier": "verify", "approver": "approve", "retro": "retro",
}
SERIES = 48  # points kept of each run's context curve

JOB_RE = re.compile(r"jobs/(\d{3})-([a-z0-9][a-z0-9-]*)")
ROUND_RE = re.compile(r"^Round: (\d+)", re.M)
RESUME = "The coordinator sent a message"
VERSION_RE = re.compile(r"^Base directory for this skill: \S*/foundry/(\d+\.\d+\.\d+)/skills/")


def family(model):
    m = model or ""
    for f in PRICES:
        if f in m:
            return f
    return "sonnet"


def phase(agent):
    return "review" if agent.startswith("review-") else PHASE.get(agent, agent)


def cost(u, model):
    i, w5, w1, r, o = PRICES[family(model)]
    cc = u.get("cache_creation") or {}
    w = u.get("cache_creation_input_tokens", 0) or 0
    w1t = cc.get("ephemeral_1h_input_tokens", 0) or 0
    w5t = cc.get("ephemeral_5m_input_tokens", w - w1t) or 0
    return ((u.get("input_tokens", 0) or 0) * i + w5t * w5 + w1t * w1
            + (u.get("cache_read_input_tokens", 0) or 0) * r + (u.get("output_tokens", 0) or 0) * o) / 1e6


def text_of(msg):
    c = msg.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    return ""


def parse_log(path, want_versions=False):
    """One pass over a session log: usage per API message, tools, compactions, the first prompt."""
    seen = {}
    order = []
    tools = collections.Counter()
    result_kb = collections.Counter()
    pending = {}
    first_prompt = None
    compactions = 0
    versions = []
    start = end = None
    # A visit is one stretch of work: the first prompt, then each message that resumed the agent (SendMessage).
    visits = [{"start": None, "end": None, "turns": 0, "cost": 0.0, "ctx_peak": 0, "round": None}]
    with open(path, errors="ignore") as fh:
        for line in fh:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            ts = d.get("timestamp")
            t = d.get("type")
            m = d.get("message") if isinstance(d.get("message"), dict) else {}
            if t == "user":
                if d.get("isCompactSummary"):
                    compactions += 1
                tx = text_of(m)
                if first_prompt is None and not d.get("isMeta") and tx:
                    first_prompt = tx
                elif tx and visits[-1]["turns"] and (tx.startswith(RESUME) or not d.get("isMeta")):
                    rr = re.search(r"\bRound (\d+)\b", tx)
                    visits.append({"start": ts, "end": ts, "turns": 0, "cost": 0.0, "ctx_peak": 0,
                                   "round": int(rr.group(1)) if rr else None})
                # A skill load is the only marker of the plugin version; reminders that quote old paths are not.
                if want_versions and ts and not d.get("isCompactSummary"):
                    g = VERSION_RE.match(tx)
                    if g:
                        versions.append((ts, g.group(1)))
                for b in m.get("content") if isinstance(m.get("content"), list) else []:
                    if isinstance(b, dict) and b.get("type") == "tool_result":
                        result_kb[pending.get(b.get("tool_use_id"), "?")] += len(json.dumps(b.get("content"))) / 1024
            elif t == "assistant":
                mid, u = m.get("id"), m.get("usage")
                for b in m.get("content") or []:
                    if isinstance(b, dict) and b.get("type") == "tool_use":
                        tools[b.get("name")] += 1
                        pending[b.get("id")] = b.get("name")
                if mid and u:
                    if mid not in seen:
                        order.append(mid)
                        v = visits[-1]
                        v["turns"] += 1
                        v["start"] = v["start"] or ts
                        v["end"] = ts or v["end"]
                    seen[mid] = (m.get("model"), u, ts, len(visits) - 1)
                    start = start or ts
                    end = ts or end
    turns = [seen[i] for i in order]
    tok = collections.Counter()
    models = collections.Counter()
    ctx = []
    usd = 0.0
    for model, u, _, vi in turns:
        for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"):
            tok[k] += u.get(k, 0) or 0
        models[family(model)] += 1
        ctx.append((u.get("input_tokens", 0) or 0) + (u.get("cache_read_input_tokens", 0) or 0)
                   + (u.get("cache_creation_input_tokens", 0) or 0))
        usd += cost(u, model)
        visits[vi]["cost"] += cost(u, model)
        visits[vi]["ctx_peak"] = max(visits[vi]["ctx_peak"], ctx[-1])
    if len(ctx) > SERIES:
        step = (len(ctx) - 1) / (SERIES - 1)
        series = [ctx[round(k * step)] for k in range(SERIES)]
    else:
        series = ctx
    return {
        "turns": len(turns), "cost": round(usd, 4),
        "tokens": {"input": tok["input_tokens"], "cache_write": tok["cache_creation_input_tokens"],
                   "cache_read": tok["cache_read_input_tokens"], "output": tok["output_tokens"]},
        "models": dict(models), "model": models.most_common(1)[0][0] if models else None,
        "ctx_first": ctx[0] if ctx else 0, "ctx_peak": max(ctx) if ctx else 0,
        "ctx_avg": round(sum(ctx) / len(ctx)) if ctx else 0, "ctx_series": series,
        "tools": dict(tools.most_common()),
        "result_kb": {k: round(v, 1) for k, v in result_kb.most_common() if v >= 1},
        "compactions": compactions, "start": start, "end": end,
        "visits": [dict(v, cost=round(v["cost"], 4)) for v in visits if v["turns"]],
    }, first_prompt or "", versions


def stamp(path):
    st = os.stat(path)
    return [int(st.st_mtime), st.st_size]


def load_previous():
    try:
        with open(OUT) as fh:
            prev = json.load(fh)
        if prev.get("schema") == SCHEMA:
            return prev
    except (OSError, ValueError):
        pass
    return {"runs": {}, "sessions": {}, "jobs": {}}


def collect():
    prev = load_previous()
    runs = dict(prev.get("runs", {}))
    sessions = dict(prev.get("sessions", {}))
    jobs = dict(prev.get("jobs", {}))
    fresh = prev.get("parser") == PARSER
    present = set()
    session_files = {}

    for meta in glob.glob(os.path.join(CLAUDE, "projects", "*", "*", "subagents", "*.meta.json")):
        try:
            with open(meta) as fh:
                info = json.load(fh)
        except (OSError, ValueError):
            continue
        agent_type = info.get("agentType", "")
        if not agent_type.startswith("foundry:"):
            continue
        log = meta[: -len(".meta.json")] + ".jsonl"
        if not os.path.exists(log):
            continue
        sdir = os.path.dirname(os.path.dirname(log))
        sid = os.path.basename(sdir)
        key = sid + "/" + os.path.basename(log)[: -len(".jsonl")]
        present.add(key)
        session_files[sid] = sdir + ".jsonl"
        if fresh and key in runs and runs[key].get("src_stamp") == stamp(log):
            continue
        stats, prompt, _ = parse_log(log)
        desc = info.get("description", "")
        j = JOB_RE.search(prompt)
        job = j.group(1) if j else (re.search(r"\bjob (\d{3})\b", desc) or [None, None])[1]
        r = ROUND_RE.search(prompt) or re.search(r"\bround (\d+)\b", desc, re.I)
        rn = int(r.group(1)) if r else max(map(int, re.findall(r"round-(\d+)/", prompt)), default=None)
        agent = agent_type.split(":", 1)[1].replace("foundry-", "", 1)
        runs[key] = dict(stats, agent=agent, phase=phase(agent), job=job, slug=j.group(2) if j else None,
                         round=rn, description=desc, session=sid,
                         project=os.path.basename(os.path.dirname(sdir)), src_stamp=stamp(log))

    for key, run in runs.items():
        run["log_gone"] = key not in present

    # Orchestrator sessions: the main log of each session that dispatched a foundry agent.
    for sid, log in session_files.items():
        if not os.path.exists(log):
            continue
        if fresh and sid in sessions and sessions[sid].get("src_stamp") == stamp(log):
            continue
        stats, _, versions = parse_log(log, want_versions=True)
        versions.sort(key=lambda tv: tv[0])  # by time only; equal times keep file order
        sessions[sid] = dict(stats, project=os.path.basename(os.path.dirname(log)),
                             versions=[[t, v] for t, v in versions], src_stamp=stamp(log))
    for sid, s in sessions.items():
        s["log_gone"] = sid not in session_files

    # Plugin version per run: the last foundry skill path its session loaded before the run began.
    for run in runs.values():
        vs = sessions.get(run["session"], {}).get("versions") or []
        if not vs:
            run.setdefault("version", None)
            continue
        times = [t for t, _ in vs]
        k = bisect.bisect_right(times, run.get("start") or "") - 1
        run["version"] = vs[max(k, 0)][1]
    for s in sessions.values():
        vs = s.get("versions") or []
        s["version"] = collections.Counter(v for _, v in vs).most_common(1)[0][0] if vs else None

    # Each session's own cost is shared among its jobs by their agents' cost.
    by_session = collections.defaultdict(collections.Counter)
    for run in runs.values():
        if run["job"]:
            by_session[run["session"]][run["job"]] += run["cost"]
    for sid, s in sessions.items():
        share = by_session.get(sid, {})
        total = sum(share.values()) or 1
        s["jobs"] = {j: round(v / total, 4) for j, v in share.items()}

    for folder in glob.glob(os.path.join(H, "jobs", "[0-9][0-9][0-9]-*")):
        jid, slug = os.path.basename(folder).split("-", 1)
        try:
            with open(os.path.join(folder, "job.json")) as fh:
                jj = json.load(fh)
        except (OSError, ValueError):
            jj = {}
        complexity = None
        try:
            with open(os.path.join(folder, "spec.md"), errors="ignore") as fh:
                for line in fh:
                    if line.startswith("## "):
                        break
                    if line.lower().startswith("complexity:"):
                        words = line.split(":", 1)[1].split()
                        complexity = words[0].strip("()").lower() if words else None
        except OSError:
            pass
        rounds = jj.get("rounds") or []
        jobs[jid] = {
            "id": jid, "slug": slug, "repo": jj.get("repo"), "type": jj.get("type", "feature"),
            "status": jj.get("status"), "title": jj.get("title"), "created": jj.get("created"),
            "rounds": len(rounds), "complexity": complexity,
            "design": os.path.exists(os.path.join(folder, "design.md")),
            "builders": [r.get("builder") for r in rounds],
            "verify": [r.get("verify") for r in rounds],
            "interventions": len(jj.get("interventions") or []),
            "round_results": [{"n": r.get("n"), "verify": r.get("verify"), "reviews": r.get("reviews") or {}}
                              for r in rounds],
            "stops": [{"at": i.get("at"), "stage": i.get("stage"), "kind": i.get("kind"),
                       "note": (i.get("note") or "")[:160]} for i in jj.get("interventions") or []],
            "pr": (jj.get("pr") or {}).get("number") if isinstance(jj.get("pr"), dict) else jj.get("pr"),
            "updated": jj.get("updated"),
        }

    # Totals per job: agents by phase, plus the job's share of its sessions.
    for jid, job in jobs.items():
        phases = collections.Counter()
        versions = collections.Counter()
        for run in runs.values():
            if run["job"] == jid:
                phases[run["phase"]] += run["cost"]
                if run.get("version"):
                    versions[run["version"]] += run["cost"]
        orch = sum(s["cost"] * s["jobs"].get(jid, 0) for s in sessions.values())
        if orch:
            phases["orchestrator"] += orch
        job["phases"] = {k: round(v, 3) for k, v in phases.items()}
        job["cost"] = round(sum(phases.values()), 3)
        job["version"] = versions.most_common(1)[0][0] if versions else None
        job["runs"] = sum(1 for r in runs.values() if r["job"] == jid)

    record = {
        "schema": SCHEMA, "parser": PARSER,
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "prices": {k: dict(zip(("input", "cache_write_5m", "cache_write_1h", "cache_read", "output"), v))
                   for k, v in PRICES.items()},
        "runs": runs, "sessions": sessions, "jobs": jobs,
    }
    fd, tmp = tempfile.mkstemp(dir=H, prefix=".metrics-")
    with os.fdopen(fd, "w") as fh:
        json.dump(record, fh, separators=(",", ":"))
    os.chmod(tmp, 0o644)
    os.replace(tmp, OUT)
    return record


def main(argv):
    if any(a not in ("--quiet",) for a in argv):
        sys.exit(__doc__.strip())
    if not os.path.isdir(H):
        sys.exit(f"metrics: no foundry home at {H}")
    rec = collect()
    if "--quiet" not in argv:
        measured = [j for j in rec["jobs"].values() if j["runs"]]
        gone = sum(1 for r in rec["runs"].values() if r["log_gone"])
        print(f"metrics: {len(rec['runs'])} agent runs ({gone} kept after their log was deleted), "
              f"{len(rec['sessions'])} sessions, {len(measured)} jobs measured -> {OUT}")


if __name__ == "__main__":
    main(sys.argv[1:])
