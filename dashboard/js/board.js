import {$, esc, getJSON, saved, save, choice} from "/js/common.js";
import {KIND, STAGES, REVIEWERS, REVIEW_FILE, kindOf, code, nameOf, place, over, blank, nth, wholeJobs, doing, result, steps} from "/js/jobs.js";

/* No sample data: the board shows only what board.json says. */
const pad2 = n => String(n).padStart(2, "0");
let B = {version: 1, updated: null, jobs: []}, W = [], repo = saved("foundry-repo") || "all", last = "", live = false;
const openLines = new Set(); /* the parts whose steps are open on a card */
const byId = id => B.jobs.find(j => j.id === id);
function age(j) {
  const m = Math.max(0, Math.round((Date.parse(B.updated) - Date.parse(j.updated)) / 60000));
  return m < 60 ? m + "m" : m < 1440 ? Math.floor(m / 60) + "h" : Math.floor(m / 1440) + "d";
}
const hue = r => !r ? `style="--h:#454d54"` : `style="--h:var(--r${[...new Set(B.jobs.map(j => j.repo))].filter(Boolean).sort().indexOf(r) % 4})"`;
const stepList = p => `<ol class="steps">${steps(p).map(s => `<li class="${s.cur ? "cur" : s.w ? "" : "no"}"><b>${s.n}</b><span>${esc(s.w || blank(p))}</span></li>`).join("")}</ol>`;
/* one line per part: its repo, what it is doing, and its steps when pressed */
function line(p, j) {
  const o = openLines.has(p.id), what = j.parts.length > 1 && p !== j.parts[0] ? nameOf(p) : "";
  return `<div class="ln${over(p) ? " fin" : ""}" ${hue(p.repo)}><button type="button" data-line="${esc(p.id)}" aria-expanded="${o}"><i></i><b>${esc(place(p))}</b><u></u>${what ? `<em>${esc(what)}</em>` : ""}<span>${esc(doing(p))}</span></button>${o ? stepList(p) : ""}</div>`;
}
function card(j) {
  const real = j.repo ? j.parts : j.parts.filter(p => p.id !== j.id), n = j.parts.length, fin = real.filter(over).length, y = j.calls.length, one = j.parts[0];
  const ask = p => `<p class="m">${esc((n > 1 ? place(p) + ": " : "") + (p.wait || doing(p)))}</p><code class="att">${esc(attach(p) || "/foundry:status " + code(p))}</code>`;
  const say = n > 1 ? (j.going.length ? `${fin} of ${real.length} parts finished` : `All ${real.length} parts finished`) : !over(one) && !one.waiting_on && one.status !== "queued" && one.wait || "";
  return `<article class="card kind-${kindOf(j)}${y ? " k-you" : ""}${j.calls.some(p => p.status === "escalated") ? " s-escalated" : ""} s-${esc(j.status)}">
    <div class="no2"><span class="bx">${esc(code(j))}</span><span class="kd">${KIND[kindOf(j)][1]}${j.type === "hotfix" ? ", urgent" : ""}</span><span class="ag" title="Since the last change">${age(j)}</span></div>
    <div class="pl">${y ? `<div class="call">${y > 1 ? `Your call, ${y} times` : "Your call"}</div>` : ""}<h3><button type="button" class="t" data-job="${esc(j.id)}">${esc(nameOf(j))}</button></h3>
    ${y ? j.calls.map(ask).join("") : say ? `<p class="m">${esc(say)}</p>` : ""}
    ${seen(j) ? `<p class="m">Watch it</p><code class="att">${esc(seen(j))}</code>` : ""}
    <div class="lns">${j.parts.map(p => line(p, j)).join("")}</div></div></article>`;
}
const rank = j => j.calls.length ? 0 : j.other ? 1 : 2;
const sortJobs = js => js.sort((a, b) => rank(a) - rank(b) || Date.parse(b.updated) - Date.parse(a.updated));

function render() {
  W = wholeJobs(B.jobs);
  const open = W.filter(j => j.going.length), repos = [...new Set(B.jobs.map(j => j.repo))].filter(Boolean).sort();
  const has = (j, r) => j.parts.some(p => p.repo === r);
  if (repo !== "all" && !repos.includes(repo)) repo = "all";
  $("#cOpen").textContent = open.length;
  $("#cYou").textContent = open.filter(j => j.calls.length).length;
  $("#cOther").textContent = open.filter(j => j.other).length;
  document.body.dataset.you = open.some(j => j.calls.length);
  choice($("#filter"), {label: "Repo", select: true, value: repo === "all" ? "" : repo, onChange: v => { repo = v || "all"; save("foundry-repo", repo); render(); },
    options: [{value: "", text: "All repos", note: open.length}, ...repos.map(r => ({value: r, text: r, note: open.filter(j => has(j, r)).length}))]});
  const vis = W.filter(j => repo === "all" || has(j, repo));
  const tops = [...document.querySelectorAll(".cb")].map(c => c.scrollTop), f = document.activeElement?.dataset || {};
  $("#cols").innerHTML = STAGES.map(([name], i) => {
    const js = sortJobs(vis.filter(j => j.stage === i));
    return `<section class="col${i === STAGES.length - 1 ? " done" : ""}${js.some(j => j.calls.length) ? " has-you" : ""}" aria-label="${name}, ${js.length} ${js.length === 1 ? "job" : "jobs"}">
      <header class="ch"><span class="no">${pad2(i + 1)}</span><h2>${name}</h2><span class="n">${js.length}</span></header>
      <div class="cb">${js.map(card).join("") || `<div class="empty">Bay empty</div>`}</div></section>`;
  }).join("");
  const back = f.job ? `[data-job="${CSS.escape(f.job)}"]` : f.line ? `[data-line="${CSS.escape(f.line)}"]` : "";
  if (back) $("#cols").querySelector(back)?.focus({preventScroll: true});
  document.querySelectorAll(".cb").forEach((c, i) => c.scrollTop = tops[i] || 0);
  const d = B.updated ? new Date(B.updated) : null;
  $("#live").dataset.s = live ? "live" : "off";
  $("#live").innerHTML = live ? `<span class="lv">Live</span> <span class="lt">${d ? `updated ${pad2(d.getHours())}:${pad2(d.getMinutes())}` : "no updates yet"}</span>`
    : `<span class="lv">Offline</span> <span class="lt">board.json unreadable</span>`;
  $("#none").hidden = !(live && !W.length);
  if (rd.open && !file) reader();
  edges();
}
function tick() {
  getJSON("/board.json")
    .then(b => { live = true; B = norm(b); }, () => { live = false; })
    .finally(() => { const k = JSON.stringify(B) + live; if (k !== last) { last = k; render(); } });
}

/* a job missing a list (older or hand-edited board.json) must not stop the board */
const arr = v => Array.isArray(v) ? v : [];
function norm(b) {
  const jobs = arr(b && b.jobs).filter(j => j && typeof j === "object").map(j => ({...j, id: String(j.id ?? ""), rounds: arr(j.rounds).map(arr), children: arr(j.children).map(String), files: arr(j.files)}));
  return {version: 1, ...b, jobs};
}

/* sessions the backlog page started: the command that opens each, while it can still be opened */
let ses = {}, watch = {};
const attach = j => ses[j.id] && !over(j) ? "claude attach " + ses[j.id] : "";
/* a session that started by itself is locked: it can be watched while it works, and answers nothing */
const seen = j => watch[j.id] && j.waiting_on !== "you" && !over(j) ? "claude attach " + watch[j.id] : "";
const sessions = () => Promise.all(["/api/sessions", "/api/watch"].map(u => getJSON(u).catch(() => ({}))))
  .then(([s, w]) => { if (JSON.stringify([s, w]) !== JSON.stringify([ses, watch])) { ses = s; watch = w; render(); } });

/* board: one fixed column width, scrolls sideways in its own container */
const bd = $("#board"), yard = $("#yard");
const smooth = () => matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
function step() { const c = bd.querySelectorAll(".col"); return c.length > 1 ? c[1].offsetLeft - c[0].offsetLeft : 240; }
let acc = 0, tgt = null; /* successive key presses add up instead of cancelling a running smooth scroll */
function go(dx) {
  tgt = Math.max(0, Math.min(bd.scrollWidth - bd.clientWidth, (tgt ?? bd.scrollLeft) + dx));
  bd.scrollTo({left: tgt, behavior: smooth()});
}
bd.addEventListener("scrollend", () => tgt = null);
function edges() {
  const max = bd.scrollWidth - bd.clientWidth, l = bd.scrollLeft;
  yard.classList.toggle("can-l", l > 2); yard.classList.toggle("can-r", l < max - 2);
  $("#prev").disabled = l <= 2; $("#next").disabled = l >= max - 2;
  const r = bd.getBoundingClientRect(), cs = [...bd.querySelectorAll(".col")].map(c => c.getBoundingClientRect());
  let a = cs.findIndex(c => c.left >= r.left - 1), z = cs.findLastIndex(c => c.right <= r.right + 1);
  if (a < 0) a = 0; if (z < a) z = a;
  $("#pos").innerHTML = a === 0 && z === cs.length - 1 ? `All <b>${cs.length}</b> stages` : `Stages <b>${a + 1}–${z + 1}</b> of ${cs.length}`;
}
let settle;
bd.addEventListener("scroll", () => { requestAnimationFrame(edges); clearTimeout(settle); settle = setTimeout(() => { tgt = null; acc = 0; }, 150); }, {passive: true});
addEventListener("resize", edges);
/* shift + wheel: add up the deltas, move one column per ~notch, so snapping never swallows it */
bd.addEventListener("wheel", e => { if (!e.shiftKey || e.deltaX || !e.deltaY) return; e.preventDefault(); acc += e.deltaY; if (Math.abs(acc) >= 40) { go(Math.sign(acc) * step()); acc = 0; } }, {passive: false});
bd.addEventListener("scrollend", () => acc = 0);
bd.addEventListener("keydown", e => {
  const s = step(), w = Math.max(s, Math.floor(bd.clientWidth / s) * s);
  const m = {ArrowRight: s, ArrowLeft: -s, PageDown: w, PageUp: -w, End: 1e5, Home: -1e5}[e.key];
  if (m === undefined || (e.target !== bd && (e.key === "Home" || e.key === "End"))) return;
  e.preventDefault(); go(m);
});
$("#prev").onclick = () => go(-Math.max(step(), Math.floor(bd.clientWidth / step()) * step()));
$("#next").onclick = () => go(Math.max(step(), Math.floor(bd.clientWidth / step()) * step()));
/* the job, opened: a track per part, then the chosen part's history and files */
const rd = $("#reader"), rt = $("#rtext");
let cur = null, part = null, file = "", rec = {};
const folder = p => `/jobs/${encodeURIComponent(p.id + "-" + p.slug)}/`;
const plainFile = f => f.replace(/^round-(\d+)\//, (_, n) => nth(n) + " try: ").replace(/\.(md|json|html)$/, "").replace(/-/g, " ");
const link = (p, f, text) => (p.files || []).includes(f) ? `<button type="button" class="lk" data-f="${esc(f)}">${text}</button>` : `<span>${text}</span>`;
function history(p) {
  const t = p.type === "review" ? "look" : "try";
  const out = (p.rounds || []).map((r, i) => {
    const x = result(r), at = `round-${i + 1}/`, items = [];
    if ((p.files || []).includes(at + "build.md")) items.push(link(p, at + "build.md", "What was built"));
    if (x.check) items.push(link(p, at + "verify.md", {Passed: "Checks passed", Failed: "Checks failed", Running: "Checks running"}[x.check]));
    REVIEWERS.forEach((n, k) => { const c = r[k + 1], w = {P: "passed", X: "found problems", ".": "is running"}[c]; if (w) items.push(link(p, `${at}review-${REVIEW_FILE[k]}.md`, `${n[0].toUpperCase() + n.slice(1)} review ${w}`)); });
    return `<section class="try"><h4>${nth(i + 1)} ${t}</h4><ul>${items.map(x => `<li>${x}</li>`).join("") || "<li>Not finished yet</li>"}</ul></section>`;
  }).reverse().join("");
  const WHY = {"plan-change": "You changed the plan", rework: "You asked for changes", overrule: "You overruled a finding", "human-review": "A teammate asked for changes", "failed-round": "A try did not pass", "stop-no": "You said not yet", "post-change": "You changed the review", escalate: "It needed your decision"};
  const why = (rec.id === p.id && rec.interventions || []).map(i => `<li><b>${esc(WHY[i.kind] || String(i.kind).replace(/-/g, " "))}.</b> ${esc(i.note)}</li>`).join("");
  return (out || `<p class="dimmed">${p.repo ? "Nothing has been built in this part" : "Its parts have not been tried together"}${over(p) ? "." : " yet."}</p>`) + (why ? `<section class="try"><h4>Where it stopped or changed</h4><ul>${why}</ul></section>` : "");
}
function reader() {
  const j = W.find(x => x.id === cur), p = j?.parts.find(x => x.id === part) || j?.parts[0];
  if (!p) return rd.close();
  part = p.id;
  $("#rtitle").textContent = nameOf(j);
  $("#rcode").textContent = `${code(j)}, ${KIND[kindOf(j)][1].toLowerCase()}`;
  $("#rses").textContent = attach(p) || seen(p) || (p.waiting_on === "you" && !over(p) ? "/foundry:status " + code(p) : "");
  const heads = steps(p).map(s => s.n), url = rec.id === p.id && /^https:\/\//.test(rec.pr?.url || "") ? rec.pr.url : "";
  $("#rgrid").innerHTML = `<div class="th">Part</div>${heads.map(h => `<div class="th">${h}</div>`).join("")}` + j.parts.map(x => `<div ${hue(x.repo)}><button type="button" class="rp" data-part="${esc(x.id)}" aria-pressed="${x === p}">${esc(place(x))}${j.parts.length > 1 && x !== j.parts[0] ? `<small>${esc(nameOf(x))}</small>` : ""}</button></div>` + steps(x).map(s => `<div class="cell ${s.cur ? "cur" : s.w ? "" : "none"}"><p>${esc(s.w || blank(x))}</p></div>`).join("")).join("");
  $("#rgrid").style.setProperty("--n", heads.length);
  const f = (k, v) => v ? `<dt>${k}</dt><dd>${v}</dd>` : "";
  const other = [...(Array.isArray(j.links) ? j.links : []), ...W.filter(x => (Array.isArray(x.links) ? x.links : []).includes(j.id)).map(x => x.id)].filter((x, i, a) => a.indexOf(x) === i).map(byId).filter(Boolean);
  $("#rfacts").innerHTML = `<h3>${esc(nameOf(p))}</h3><dl>${f("Now", esc(doing(p)))}${f(p.waiting_on ? "Waiting for" : "Note", over(p) ? "" : esc(p.wait))}${f("Repo", esc(p.repo || (j.parts.length > 1 ? "Each part has its own" : "Decided in the plan")))}${f("Pull request", p.pr ? url ? `<a href="${esc(url)}" target="_blank" rel="noopener">${esc(p.pr)}</a>` : esc(p.pr) : "")}${f("Version", esc(p.version))}${f("Size", p.size ? `${esc(p.size)} of 10` : "")}${f("Branch", rec.id === p.id && rec.branch ? `<code>${esc(rec.branch)}</code>` : "")}${f("Linked jobs", other.map(x => `<button type="button" class="lk" data-job="${esc(x.parent || x.id)}">${esc(code(x))} ${esc(nameOf(x))}</button>`).join(""))}</dl>
    <h4>Files</h4><div id="rfiles">${["job.json", ...(p.files || []).filter(x => x !== "job.json" && /\.(md|json|html)$/.test(x))].map(x => `<button type="button" class="lk" data-f="${esc(x)}" title="${esc(x)}"${x === file ? ' aria-current="true"' : ""}>${esc(plainFile(x))}</button>`).join("")}</div>`;
  $("#rlog").hidden = !!file; $("#rfile").hidden = !file;
  if (!file) $("#rlog").innerHTML = history(p);
}
async function openPart(id) {
  part = id; file = ""; rec = {}; reader();
  const p = byId(part), got = p && await getJSON(folder(p) + "job.json").catch(() => null);
  if (got && part === id) { rec = got; if (!file) reader(); }
}
async function show(f) {
  file = f; reader(); $("#rname").textContent = plainFile(f); rt.textContent = "Loading…";
  const p = byId(part);
  try {
    const r = await fetch(folder(p) + f.split("/").map(encodeURIComponent).join("/"), {cache: "no-store"}), text = r.ok ? await r.text() : "This file could not be found.";
    if (file === f && part === p.id) { rt.textContent = text; rt.scrollTop = 0; }
  } catch { rt.textContent = "Foundry's page server did not answer."; }
}
function openJob(id) { cur = id; if (!rd.open) rd.showModal(); $("#rbody").scrollTop = 0; openPart(id); }
$("#cols").onclick = e => {
  const b = e.target.closest("button");
  if (b?.dataset.line) { const l = b.dataset.line; openLines.has(l) ? openLines.delete(l) : openLines.add(l); render(); }
  else if (b?.dataset.job) openJob(b.dataset.job);
};
rd.onclick = e => {
  const b = e.target.closest("button"); if (!b) return;
  const {f, part: p, job} = b.dataset;
  if (b.id === "rclose") rd.close();
  else if (b.id === "rback") { file = ""; reader(); }
  else if (f) show(f);
  else if (p) openPart(p).then(() => 0), $("#rgrid").querySelector(`[data-part="${CSS.escape(p)}"]`)?.focus();
  else if (job) openJob(job);
};
rd.onclose = () => { file = ""; cur = null; };
render(); tick(); setInterval(tick, 2000); sessions(); setInterval(sessions, 10000);
