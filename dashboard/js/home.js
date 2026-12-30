import {$, esc, getJSON} from "/js/common.js";
import {code, nameOf, place as where, doing, wholeJobs, answerable} from "/js/jobs.js";

/* The commands and agents come from the plugin's own files (/api/plugin). Only what those files do not
   say is written here: how commands are grouped, and what each option means. A command missing from
   GROUPS still shows, under "Other". */
const GROUPS = [["Start work", ["new", "next", "review"]], ["Move a job on", ["status", "rework", "publish", "abandon"]], ["Release", ["release", "backmerge"]], ["Look", ["board", "metrics"]], ["Set up", ["init", "connect", "listen"]]];
const OPTIONS = {
  new: [["--hotfix", "a fix for something broken in production"], ["--research", "look into the unknowns before writing the plan"], ["--tag @a,@b", "people to mention when it asks for a review"], ["--later", "keep it in the backlog instead of starting now"]],
  next: [["ref", "one exact request, by the code in its {ref:…}"], ["repo", "the next request for that repo"]],
  board: [["stop", "stop serving these pages"]],
  connect: [["name", "give a program on this Mac a key, and choose the repos it opens"], ["list", "who holds a key, and what it opens"], ["name off", "withdraw it"]],
  listen: [["setup", "make the bot and connect it, step by step"], ["start", "listen in the background, from login on"], ["stop", "stop listening"], ["status", "whether it is connected, and what waits"], ["auto on", "let requests from the chat start by themselves"], ["auto off", "stop that"], ["answers on", "answer questions in the chat without asking you first; answers off stops it"], ["decisions names", "who decides on the product: questions of a review or a bug are asked in its thread, tagging one of them; decisions off stops it"], ["watch #channel", "tagging you there asks for the review of a pull request; watch off #channel stops it"], ["posting on", "post finished reviews without asking"], ["posting off", "ask before posting one"], ["hello", "write how the bot introduces itself in a new channel"]],
  init: [["--refresh", "check an existing setup again and keep your choices"]],
};
const OPEN = {board: "/board", metrics: "/metrics"};
const WAY = [["Request", "You add one on the backlog page or in a chat, to start now or later."], ["Plan", "Research if needed, then a written plan. A mockup too when screens change."], ["You approve the plan", "Approve it, change it or drop it.", 1], ["Build", "In its own copy of the repo, on its own branch."], ["Check", "Runs the repo's checks and each promised result."], ["Review", "Security, code, design and more, side by side. Up to two rounds of fixes."], ["Pull request", "Opened, with a review request if the repo wants one."], ["A teammate reviews", "Foundry never approves its own work."], ["You approve the merge", "Only after that review and green checks.", 1], ["You approve the deploy", "Only where a deploy is set up.", 1]];
const NEVER = ["Build before you approve the plan.", "Post a review on someone's pull request without your yes, unless you turned that on.", "Merge, release or deploy.", "Change your own checkout. Every job works in its own copy.", "Keep a lesson from a job as a rule."];
const WHERE = [["~/.claude/foundry/backlog.md", "Every request, open and done."], ["~/.claude/foundry/jobs/", "One folder per job: its plan, checks, reviews and decisions."], ["~/.claude/foundry/repos/<repo>/plans/", "The plans you approved."], ["<repo>/.claude/foundry/config.json", "That repo's settings, kept out of git."]];

const ORDER = ["researcher", "spec-writer", "designer", "builder", "verifier", "review-security", "review-code", "review-ux", "review-ui", "review-compat", "review-data", "approver", "retro"];
const place = n => (ORDER.indexOf(n) + 1) || 99; /* the order they work in; a new agent goes last */
const sentences = s => s.match(/.+?[.!?](?=\s+[A-Z]|$)/g) || [s];
const copy = (text, label = text) => `<button type="button" class="copy" data-copy="${esc(text)}" aria-label="Copy ${esc(text)}">${esc(label)}</button>`;
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;

function commands(list) {
  const by = new Map(list.map(c => [c.name, c])), used = new Set(GROUPS.flatMap(g => g[1]));
  const groups = [...GROUPS, ["Other", list.map(c => c.name).filter(n => !used.has(n))]];
  $("#cmds").innerHTML = groups.map(([title, names]) => {
    const cs = names.map(n => by.get(n)).filter(Boolean);
    return cs.length ? `<div class="grp"><h3>${title}</h3><div>${cs.map(c => `<div class="cmd"><code>/foundry:${esc(c.name)} <i>${esc(c.hint)}</i></code>
      <p>${esc(sentences(c.description).slice(0, 2).join(" "))}</p>
      <div class="acts">${OPEN[c.name] ? `<a class="copy" href="${OPEN[c.name]}">Open</a>` : ""}${copy("/foundry:" + c.name, "Copy")}</div>
      ${OPTIONS[c.name] ? `<ul>${OPTIONS[c.name].map(([o, t]) => `<li><code>${esc(o)}</code>${esc(t)}</li>`).join("")}</ul>` : ""}</div>`).join("")}</div></div>` : "";
  }).join("");
}
function live([board, backlog, sessions, repos]) {
  const jobs = wholeJobs(board?.jobs || []).filter(j => j.going.length), you = jobs.flatMap(j => j.calls.map(p => ({j, p})));
  const open = (backlog?.items || []).filter(d => d.status !== "job" && d.status !== "closed");
  const auto = backlog?.auto;
  $("#calls").hidden = !you.length;
  $("#callrows").innerHTML = you.map(({j, p}) => `<div class="call"><b>${esc(code(j))}</b><div><p>${esc(nameOf(j))}</p><small>${esc(where(p))}: ${esc(p.wait || doing(p))}</small></div>${answerable(p) ? `<a class="copy" href="/board#${esc(p.id)}">Answer it</a>` : copy(sessions?.[p.id] ? "claude attach " + sessions[p.id] : "/foundry:status " + code(p))}</div>`).join("");
  $("#doors").innerHTML = [["/board", "Job yard", "Board", plural(jobs.length, "open job"), "Every job and the stage it has reached."], ["/backlog", "Loading dock", "Backlog", plural(open.length, "open request"), "Everything waiting to be started, one by one or several together." + (auto ? ` Requests from the chat start by themselves: ${auto.today} of ${auto.a_day} in the last 24 hours${auto.working ? `, ${auto.working} at work now` : ""}${auto.queued ? `, ${auto.queued} waiting for room` : ""}.` : "")], ["/metrics", "Fuel log", "Metrics", "cost and tokens", "What each job, agent and version used."]]
    .map(([u, name, n, k, t]) => `<a href="${u}"><b>${name}</b><span><strong>${n}: ${k}</strong>${t}</span></a>`).join("");
  const count = (a, r) => a.filter(x => x.repo === r).length;
  const known = new Set((repos || []).map(r => r.name)); /* a request may name a repo foundry has never seen */
  const all = [...(repos || []), ...[...new Set(open.map(d => d.repo))].filter(n => n && !known.has(n) && /^[\w.-]+$/.test(n)).sort().map(name => ({name, ready: false}))].sort((a, b) => b.ready - a.ready);
  $("#repos").innerHTML = all.map(r => `<div class="ln"><b>${esc(r.name)}</b><small>${r.ready ? `${plural(jobs.filter(j => j.parts.some(p => p.repo === r.name)).length, "open job")}, ${count(open, r.name)} in backlog` : `<span class="warn">Not set up</span>, ${count(open, r.name)} in backlog`}</small></div>`).join("") + (all.every(r => r.ready) && all.length ? "" : `<div class="ln"><p>${all.length ? "To start jobs in one that is not set up, run /foundry:init in it." : "None yet. Run /foundry:init in a repo."}</p></div>`);
}
let token = "";
function notes(list) {
  $("#notes").hidden = !list.length;
  $("#noterows").innerHTML = list.map(n => `<div class="note"><div><p>${esc(n.text).replace(/\n/g, "<br>")}</p><small>${esc(new Date(n.at * 1000).toLocaleString(undefined, {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"}))}</small></div><button type="button" class="copy" data-read="${esc(n.ref)}">Got it</button></div>`).join("");
}
$("#noterows").onclick = async e => {
  const b = e.target.closest("[data-read]"); if (!b) return;
  b.disabled = true;
  const r = await fetch("/api/note", {method: "POST", headers: {"X-Foundry-Token": token}, body: JSON.stringify({ref: b.dataset.read})}).catch(() => null);
  if (r?.ok) { b.closest(".note").remove(); $("#notes").hidden = !$("#noterows").children.length; } else b.disabled = false;
};
let last = "";
async function tick() {
  if (document.hidden) return;
  const get = u => getJSON(u).catch(() => null);
  const all = await Promise.all(["/board.json", "/api/backlog", "/api/sessions", "/api/repos", "/api/notes"].map(get));
  $("#off").hidden = !!all[1];
  if (!all[1]) return; /* offline: keep showing what was last known */
  token = all[1].token; delete all[1].token; if (all[4]) delete all[4].token;
  if (!plugin) load();
  const k = JSON.stringify(all); if (k !== last) { last = k; live(all); notes(all[4]?.notes || []); }
}
/* for a browser that refuses clipboard access */
function oldCopy(text) {
  const t = Object.assign(document.createElement("textarea"), {value: text}), back = document.activeElement;
  t.style.cssText = "position:fixed;opacity:0"; document.body.append(t); t.select();
  const ok = document.execCommand("copy"); t.remove(); back?.focus(); return ok;
}
document.addEventListener("click", async e => {
  const b = e.target.closest("[data-copy]"); if (!b) return;
  b._label ??= b.textContent;
  const ok = await navigator.clipboard.writeText(b.dataset.copy).then(() => true, () => oldCopy(b.dataset.copy));
  b.textContent = ok ? "Copied" : "Not copied";
  clearTimeout(b._back); b._back = setTimeout(() => b.textContent = b._label, 1200);
});
$("#way").innerHTML = WAY.map(([n, t, you]) => `<li${you ? ' class="you"' : ""}><b>${n}</b><small>${t}</small></li>`).join("");
$("#never").innerHTML = NEVER.map(t => `<li>${t}</li>`).join("");
$("#where").innerHTML = WHERE.map(([p, t]) => `<div><dt><code>${esc(p)}</code></dt><dd>${t}</dd></div>`).join("");
let plugin = null;
const load = () => getJSON("/api/plugin").then(p => {
  plugin = p;
  $("#ver").textContent = p.version;
  commands(p.commands);
  $("#agents").innerHTML = p.agents.map(a => ({...a, name: a.name.replace(/^foundry-/, "")})).sort((a, b) => place(a.name) - place(b.name)).map(a => { const s = sentences(a.description).filter(x => !/^Foundry .* (stage|reviewer)\.$/.test(x) && !/^Dispatched|^Writes VERDICT/.test(x)); return `<div class="ln"><b>${esc(a.name)}</b><small>${esc(a.model)}</small><p>${esc(s[0] || "")}</p></div>`; }).join("");
}).catch(() => { /* tick says it is offline, and loads this once the server answers */ });
document.addEventListener("visibilitychange", tick);
load(); tick(); setInterval(tick, 5000);
