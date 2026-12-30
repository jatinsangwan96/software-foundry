import {$, esc, getJSON, saved, save, choice} from "/js/common.js";
import {KIND, STAGES, kindOf, code, nameOf, place, over, blank, wholeJobs, doing, steps, answerable} from "/js/jobs.js";
import {show} from "/js/ask.js";

/* No sample data: the board shows only what board.json says. */
const pad2 = n => String(n).padStart(2, "0");
let B = {version: 1, updated: null, jobs: []}, W = [], repo = saved("foundry-repo") || "all", last = "", live = false, first = false;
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
  const ask = p => `<p class="m">${esc((n > 1 ? place(p) + ": " : "") + (p.wait || doing(p)))}</p>${attach(p) ? `<code class="att">${esc(attach(p))}</code>` : answerable(p) ? `<button type="button" class="open" data-job="${esc(j.id)}">Answer it</button>` : `<code class="att">/foundry:status ${esc(code(p))}</code>`}`;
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
  if (rd.open) reader();
  edges();
}
function tick() {
  getJSON("/board.json")
    .then(b => { live = true; B = norm(b); }, () => { live = false; })
    .finally(() => { const k = JSON.stringify(B) + live; if (k !== last) { last = k; render(); } if (!first) { first = true; fromHash(); } });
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
/* the job, opened: a row per part when it has several, and the chosen part in ask.js */
const rd = $("#reader");
let cur = null, part = null;
function reader() {
  const j = W.find(x => x.id === cur), p = j?.parts.find(x => x.id === part) || j?.parts.find(answerable) || j?.calls[0] || j?.parts[0];
  if (!p) return rd.close();
  part = p.id;
  $("#rtitle").textContent = nameOf(j);
  $("#rcode").textContent = `${code(j)}, ${KIND[kindOf(j)][1].toLowerCase()}`;
  $("#rtracks").hidden = j.parts.length < 2;
  if (j.parts.length > 1) {
    const heads = steps(p).map(s => s.n), f = document.activeElement?.dataset?.part;
    $("#rgrid").innerHTML = `<div class="th">Part</div>${heads.map(h => `<div class="th">${h}</div>`).join("")}` + j.parts.map(x => `<div ${hue(x.repo)}><button type="button" class="rp" data-part="${esc(x.id)}" aria-pressed="${x === p}">${esc(place(x))}${x !== j.parts[0] ? `<small>${esc(nameOf(x))}</small>` : ""}</button></div>` + steps(x).map(s => `<div class="cell ${s.cur ? "cur" : s.w ? "" : "none"}"><p>${esc(s.w || blank(x))}</p></div>`).join("")).join("");
    $("#rgrid").style.setProperty("--n", heads.length);
    if (f) $("#rgrid").querySelector(`[data-part="${CSS.escape(f)}"]`)?.focus({preventScroll: true});
  }
  const other = [...(Array.isArray(j.links) ? j.links : []), ...W.filter(x => (Array.isArray(x.links) ? x.links : []).includes(j.id)).map(x => x.id)].filter((x, i, a) => a.indexOf(x) === i).map(byId).filter(Boolean);
  show(p, other.map(x => `<button type="button" class="tx" data-job="${esc(x.parent || x.id)}">${esc(code(x))} ${esc(nameOf(x))}</button>`).join(""));
}
function openJob(id) { cur = id; part = null; if (!rd.open) rd.showModal(); reader(); }
/* /board#067 opens that job: the home page and the chat link to it */
function fromHash() { const id = location.hash.slice(1), j = id && W.find(x => x.parts.some(p => p.id === id)); if (j && !rd.open) { openJob(j.id); part = id; reader(); } }
addEventListener("hashchange", fromHash);
$("#cols").onclick = e => {
  const b = e.target.closest("button");
  if (b?.dataset.line) { const l = b.dataset.line; openLines.has(l) ? openLines.delete(l) : openLines.add(l); render(); }
  else if (b?.dataset.job) openJob(b.dataset.job);
};
rd.onclick = e => {
  const b = e.target.closest("button"); if (!b) return;
  const {part: p, job} = b.dataset;
  if (b.id === "rclose") rd.close();
  else if (p) { part = p; reader(); }
  else if (job) openJob(job);
};
rd.onclose = () => { cur = part = null; show(null); if (location.hash) history.replaceState(null, "", location.pathname); };
render(); tick(); setInterval(tick, 2000); sessions(); setInterval(sessions, 10000);
