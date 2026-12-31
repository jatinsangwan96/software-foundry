import {$, esc, getJSON} from "/js/common.js";
import {code, nameOf, place as where, doing, wholeJobs, answerable} from "/js/jobs.js";

/* The commands and agents come from the plugin's own files (/api/plugin). Only what those files do not
   say is written here: how commands are grouped, and what each option means. A command missing from
   GROUPS still shows, under "Other". */
const GROUPS = [["Start work", ["new", "next", "review"]], ["Move a job on", ["status", "rework", "publish", "abandon"]], ["Learn", ["retro"]], ["Release", ["release", "backmerge"]], ["Look", ["board", "metrics"]], ["Set up", ["init", "connect"]]];
const OPTIONS = {
  new: [["--hotfix", "a fix for something broken in production"], ["--research", "look into the unknowns before writing the plan"], ["--tag @a,@b", "people to mention when it asks for a review"], ["--later", "keep it in the backlog instead of starting now"]],
  next: [["ref", "one exact request, by the code in its {ref:…}"], ["repo", "the next request for that repo"]],
  board: [["stop", "stop serving these pages"]],
  connect: [["name", "give a program on this Mac a key, and choose the repos it opens"], ["list", "who holds a key, and what it opens"], ["name off", "withdraw it"], ["posting on", "post finished reviews without asking; posting off asks first"], ["answers on", "answer questions from a chat without asking you first; answers off stops it"], ["following off", "stop looking at your open pull requests; following on starts it again"], ["fixes on", "make small changes a teammate asks for, fix failed checks, and push, without asking; fixes off brings them to you"], ["limits", "how much may start by itself: at once, and in 24 hours"]],
  init: [["--refresh", "check an existing setup again and keep your choices"]],
};
const OPEN = {board: "/board", metrics: "/metrics"};
const WAY = [["Request", "You add one on the backlog page or in a chat, to start now or later."], ["Plan", "Research if needed, then a written plan. A mockup too when screens change."], ["You approve the plan", "Approve it, change it or drop it.", 1], ["Build", "In its own copy of the repo, on its own branch."], ["Check", "Runs the repo's checks and each promised result."], ["Review", "Security, code, design and more, side by side. Up to two rounds of fixes."], ["Pull request", "Opened, with a review request if the repo wants one. Foundry then watches it for comments and an approval."], ["A teammate reviews", "Foundry never approves its own work."], ["You approve the merge", "Only after that review and green checks.", 1], ["You approve the deploy", "Only where a deploy is set up.", 1]];
const NEVER = ["Build before you approve the plan.", "Post a review on someone's pull request without your yes, unless you turned that on.", "Merge, release or deploy.", "Change your own checkout. Every job works in its own copy.", "Keep a lesson from a job, or a rule from a chat, without your yes."];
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
  $("#doors").innerHTML = [["/board", "Job yard", "Board", plural(jobs.length, "open job"), "Every job and the stage it has reached."], ["/backlog", "Loading dock", "Backlog", plural(open.length, "open request"), "Everything waiting to be started, one by one or several together." + (auto ? ` Started by themselves: ${auto.today} of ${auto.a_day} in the last 24 hours${auto.working ? `, ${auto.working} at work now` : ""}${auto.queued ? `, ${auto.queued} waiting for room` : ""}.` : "")], ["/metrics", "Fuel log", "Metrics", "cost and tokens", "What each job, agent and version used."]]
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
/* which repos each key opens: what was ticked or unticked is kept until Save is pressed, and only that is sent */
const drafts = new Map(), told = new Map(), saving = new Set(), as = k => JSON.stringify([k.id, k.repos, k.closed]);
let held = null, went = false, saves = 0;
function keys() {
  $("#keys").hidden = !held.keys.length;
  const html = held.keys.map(k => {
    const all = [...new Set([...held.repos, ...k.repos, ...k.closed])].sort(), can = r => k.repos.includes(r) || held.repos.includes(r), d = drafts.get(k.id) || new Map(), busy = saving.has(k.id), said = told.get(k.id);
    for (const [r, on] of d) if (!can(r) || on === k.repos.includes(r)) d.delete(r); /* gone, or done elsewhere */
    return `<fieldset class="key"${busy ? " disabled" : ""}><legend>${esc(k.name)}</legend><div>${all.map(r => `<label><input type="checkbox" id="k-${esc(k.name)}-${esc(r)}" data-key="${esc(k.name)}" data-repo="${esc(r)}"${d.get(r) ?? k.repos.includes(r) ? " checked" : ""}${can(r) ? "" : " disabled"}><span>${esc(r)}${k.closed.includes(r) ? `<small>${can(r) ? "closed: its origin changed since you opened it" : "closed: not set up now"}</small>` : ""}</span></label>`).join("")}</div>
      <p><button type="button" class="copy" id="ks-${esc(k.name)}" data-save="${esc(k.name)}"${d.size ? "" : " disabled"}>Save</button><span role="status">${esc(busy ? "Saving…" : said?.as === as(k) ? said.text : d.size ? plural(d.size, "change") + " not saved" : `Opens ${plural(k.repos.length, "repo")}`)}</span></p></fieldset>`;
  }).join("");
  if ($("#keyrows")._html === html) return;
  const f = document.activeElement?.id; $("#keyrows").innerHTML = $("#keyrows")._html = html; if (f) document.getElementById(f)?.focus({preventScroll: true});
}
const keyed = name => held.keys.find(k => k.name === name);
$("#keyrows").onchange = e => {
  const {key, repo} = e.target.dataset, k = keyed(key); if (!k) return;
  if (!drafts.has(k.id)) drafts.set(k.id, new Map());
  drafts.get(k.id).set(repo, e.target.checked); told.delete(k.id); keys();
};
$("#keyrows").onclick = async e => {
  const k = keyed(e.target.closest("[data-save]")?.dataset.save); if (!k || saving.has(k.id)) return;
  const d = [...drafts.get(k.id) || []], pick = on => d.filter(x => x[1] === on).map(x => x[0]);
  saving.add(k.id); keys();
  const r = await fetch("/api/key", {method: "POST", headers: {"X-Foundry-Token": token}, body: JSON.stringify({name: k.name, id: k.id, add: pick(true), remove: pick(false)})}).catch(() => null), said = await r?.json().catch(() => ({})) || {};
  saving.delete(k.id); saves++;
  if (r?.ok) { held.keys = held.keys.map(x => x.id === k.id ? said : x); drafts.delete(k.id); }
  const now = held.keys.find(x => x.id === k.id);
  if (now) told.set(k.id, {as: as(now), text: r?.ok ? "Saved. It holds from now on." : said.error || "Foundry’s page server did not answer."});
  keys(); document.getElementById("ks-" + k.name)?.focus({preventScroll: true});
};
let last = "";
async function tick() {
  if (document.hidden) return;
  const get = u => getJSON(u).catch(() => null);
  const before = saves, all = await Promise.all(["/board.json", "/api/backlog", "/api/sessions", "/api/repos", "/api/notes", "/api/keys"].map(get));
  $("#off").hidden = !!all[1];
  if (!all[1]) return; /* offline: keep showing what was last known */
  token = all[1].token; delete all[1].token; if (all[4]) delete all[4].token;
  if (all[5]) { delete all[5].token; if (before === saves && !saving.size) { held = all[5]; keys(); } } /* not what was read before a save */
  if (!went) { went = true; if (location.hash === "#keys") requestAnimationFrame(() => $("#keys").scrollIntoView()); }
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
