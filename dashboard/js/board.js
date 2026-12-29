import {$, esc, getJSON, saved, save, choice} from "/js/common.js";

const rc = r => "r-" + ([...new Set(B.jobs.map(j => j.repo))].sort().indexOf(r) % 4);
const V = {
  head: (n, i, js) => `<header class="ch"><span class="no">${pad2(i + 1)}</span><h2>${n}</h2><span class="n">${js.length}</span></header>`,
  empty: (n, i) => `<div class="empty">${i === 10 ? "Nothing shipped" : "Bay empty"}<small>no boxes at ${n.toLowerCase()}</small></div>`,
  card: (j, s) => btn(j, rc(j.repo), `<span class="no2"><span class="bx">${esc(j.id)}</span><span class="rp">${esc(j.repo)}</span><span class="ag">${age(j)}</span></span>
    <span class="pl">${kind(j) === "you" ? `<span class="call"><span>${j.status === "escalated" ? "Escalated · your call" : "Your call"}</span></span>` : ""}${ttl(j)}
    <span class="kv">${TAGS[j.type] ? `<span class="${TAGS[j.type]}">${esc(j.type.toUpperCase())}</span>` : ""}${s[1].length > 1 ? `<span>${esc(j.status)}</span>` : ""}${ver(j) ? `<span>${esc(ver(j))}</span>` : ""}${partOf(j) ? `<span>↳ ${esc(partOf(j))}</span>` : ""}</span>
    ${msg(j) ? `<span class="m">${kind(j) === "other" ? "<b>SEALED</b>" : ""}${esc(msg(j))}</span>` : ""}
    ${j.rounds.length ? `<span class="rds">${rounds(j)}</span>` : ""}${intv(j) ? `<span class="iv">${intv(j)}</span>` : ""}${kind(j) === "you" && attach(j) ? `<span class="iv">${esc(attach(j))}</span>` : ""}</span>`),
  group: j => gbtn(j, `<span class="gh"><span>Bill of lading · ${esc(j.id)}</span><span class="ag">${age(j)}</span></span>${ttl(j)}
    <span class="kv"><span>cross-repo, from ${esc(j.repo)}</span>${intv(j) ? `<span>${intv(j)}</span>` : ""}</span>
    <span class="tb">${kids(j).map(c => `<span class="tr ${c.k}"><span>${esc(c.id)}</span><span>${esc(c.repo)}</span><span><span>${esc(c.stage)}</span></span></span>`).join("")}</span>`)
};
/* ---- shared board engine: data, ages, filter, theme, fixed-width horizontal board ---- */
/* No sample data: the board shows only what board.json says. */
const TAGS = {hotfix: "hot", review: "rev"};
const STAGES = [["Intake",["intake"]],["Spec",["research","spec"]],["Design",["design"]],["Plan",["plan"]],["Build",["build","verify"]],["Review",["review"]],["Approve",["approve","escalated","post-review"]],["Human review",["pr","merge","posted"]],["On dev",["deploy-dev","on-dev"]],["Live",["deploy-prod","live","live-awaiting-backmerge"]],["Done",["done","abandoned"]]];
const REV = ["verifier","security","code","ux","ui","compat","data"];
const CHIP = {P:["p","✓","pass"],X:["x","✕","changes"],".":["r","•","running"],"-":["n","–","did not run"]};
const pad2 = n => String(n).padStart(2, "0");
let B = {version: 1, updated: null, jobs: []}, repo = saved("foundry-repo") || "all", last = "", live = false;

const stageOf = st => STAGES.findIndex(s => s[1].includes(st));
const byId = id => B.jobs.find(j => j.id === id);
const kind = j => j.waiting_on === "you" ? "you" : j.waiting_on === "other" ? "other" : "";
const msg = j => j.wait || j.note || "";
const done = j => stageOf(j.status) === 10;
function age(j) {
  const m = Math.max(0, Math.round((Date.parse(B.updated) - Date.parse(j.updated)) / 60000));
  return m < 60 ? m + "m" : m < 1440 ? Math.floor(m / 60) + "h" : Math.floor(m / 1440) + "d";
}
const ver = j => [j.version && "v" + j.version, j.pr].filter(Boolean).join(" · ");
const intv = j => j.interventions > 0 ? j.interventions + (j.interventions === 1 ? " intervention" : " interventions") : "";
function partOf(j) {
  const p = j.parent && byId(j.parent);
  return p ? `${p.id} · part ${p.children.indexOf(j.id) + 1}/${p.children.length}` : (j.parent ? j.parent : "");
}
function rounds(j, tag = "R") {
  return j.rounds.map((r, i) => `<span class="rd"><span class="rn">${tag}${i + 1}</span>${r.map((s, k) => {
    const c = CHIP[s] || CHIP["-"]; return `<span class="chip c-${c[0]}" title="${REV[k]}: ${c[2]}">${c[1]}</span>`;
  }).join("")}</span>`).join("");
}
function label(j) {
  const w = kind(j) === "you" ? "Waiting on you: " + msg(j) : kind(j) === "other" ? "Waiting on someone else: " + msg(j) : msg(j);
  const rs = j.rounds.map((r, i) => `round ${i + 1} ` + r.map((s, k) => REV[k] + " " + (CHIP[s] || CHIP["-"])[2]).join(", ")).join("; ");
  return [j.id, j.title, j.repo, TAGS[j.type] ? j.type : "", j.status, w, ver(j), age(j) + " old", intv(j), partOf(j) && "part of " + partOf(j), rs].filter(Boolean).join(". ");
}
const btn = (j, cls, inner) => `<button type="button" class="card ${cls} k-${kind(j) || "none"} s-${esc(j.status)}${j.type === "hotfix" ? " hot" : ""}" data-id="${esc(j.id)}" aria-label="${esc(label(j))}">${inner}</button>`;
function kids(j) {
  return j.children.map(id => { const c = byId(id); return c ? {id, repo: c.repo, stage: STAGES[stageOf(c.status)]?.[0] || c.status, k: kind(c)} : {id, repo: "", stage: "unknown", k: ""}; });
}
const gbtn = (j, inner) => `<button type="button" class="grp" data-id="${esc(j.id)}" aria-label="${esc(`Cross-repo job ${j.id}, ${j.title}, ${j.repo}, ${msg(j)}. Children: ` + kids(j).map(c => `${c.id} ${c.repo} at ${c.stage}`).join("; ") + (intv(j) ? ". " + intv(j) : ""))}">${inner}</button>`;
const ttl = j => `<span class="t" title="${esc(j.title)}">${esc(j.title)}</span>`;
const ORDER = {you: 0, other: 1, "": 2};
const sortJobs = js => js.sort((a, b) => ORDER[kind(a)] - ORDER[kind(b)] || Date.parse(b.updated) - Date.parse(a.updated));

function render() {
  const all = B.jobs, open = all.filter(j => !done(j));
  const repos = [...new Set(all.map(j => j.repo))].sort();
  if (repo !== "all" && !repos.includes(repo)) repo = "all";
  $("#cOpen").textContent = open.length;
  $("#cYou").textContent = open.filter(j => kind(j) === "you").length;
  $("#cOther").textContent = open.filter(j => kind(j) === "other").length;
  document.body.dataset.you = open.some(j => kind(j) === "you");
  const count = r => all.filter(j => j.repo === r && !done(j)).length;
  choice($("#filter"), {label: "Repo", select: true, value: repo === "all" ? "" : repo, onChange: v => { repo = v || "all"; save("foundry-repo", repo); render(); },
    options: [{value: "", text: "All repos", note: open.length}, ...repos.map(r => ({value: r, text: r, note: count(r)}))]});
  const vis = all.filter(j => repo === "all" || j.repo === repo);
  const tops = [...document.querySelectorAll(".cb")].map(c => c.scrollTop);
  $("#cols").innerHTML = STAGES.map((s, i) => {
    const js = sortJobs(vis.filter(j => stageOf(j.status) === i));
    const body = js.length ? js.map(j => j.children.length ? V.group(j) : V.card(j, s)).join("") : V.empty(s[0], i);
    return `<section class="col${i === 10 ? " done" : ""}${js.length ? "" : " is-empty"}${js.some(j => kind(j) === "you") ? " has-you" : ""}" aria-label="${s[0]}, ${js.length} ${js.length === 1 ? "job" : "jobs"}">${V.head(s[0], i, js)}<div class="cb">${body}</div></section>`;
  }).join("");
  document.querySelectorAll(".cb").forEach((c, i) => c.scrollTop = tops[i] || 0);
  const d = B.updated ? new Date(B.updated) : null;
  $("#live").dataset.s = live ? "live" : "off";
  $("#live").innerHTML = live ? `<span class="lv">Live</span> <span class="lt">${d ? `updated ${pad2(d.getHours())}:${pad2(d.getMinutes())}` : "no updates yet"}</span>`
    : `<span class="lv">Offline</span> <span class="lt">board.json unreadable</span>`;
  $("#none").hidden = !(live && !all.length);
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
let ses = {};
const attach = j => ses[j.id] && !done(j) ? "claude attach " + ses[j.id] : "";
const sessions = () => getJSON("/api/sessions").catch(() => ({}))
  .then(s => { if (JSON.stringify(s) !== JSON.stringify(ses)) { ses = s; render(); } });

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
  V.edges && V.edges(a, z, l, max);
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
/* click a box: read its files (job.json plus the files board.json lists) */
const rd = $("#reader"), rf = $("#rfiles"), rt = $("#rtext");
let cur = null;
async function show(f) {
  for (const b of rf.children) b.setAttribute("aria-current", b.dataset.f === f);
  rt.textContent = "loading…";
  try {
    const r = await fetch(`/jobs/${encodeURIComponent(cur.id + "-" + cur.slug)}/${f.split("/").map(encodeURIComponent).join("/")}`, {cache: "no-store"});
    rt.textContent = r.ok ? await r.text() : `(${r.status}) not found`;
  } catch (err) { rt.textContent = String(err); }
}
$("#cols").onclick = e => {
  const c = e.target.closest(".card,.grp"); if (!c) return;
  cur = byId(c.dataset.id); if (!cur) return;
  $("#rtitle").textContent = `${cur.id} · ${cur.title}`;
  $("#rses").textContent = attach(cur);
  const files = ["job.json", ...(cur.files || []).filter(x => x !== "job.json")];
  rf.innerHTML = files.map(f => `<button type="button" data-f="${esc(f)}">${esc(f)}</button>`).join("");
  rd.showModal(); show(files.includes("spec.md") ? "spec.md" : "job.json");
};
rf.onclick = e => { const b = e.target.closest("button"); if (b && cur) show(b.dataset.f); };
$("#rclose").onclick = () => rd.close();
render(); tick(); setInterval(tick, 2000); sessions(); setInterval(sessions, 10000);
