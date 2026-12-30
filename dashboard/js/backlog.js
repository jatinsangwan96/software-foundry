import {$, esc, getJSON, choice} from "/js/common.js";

const STEP = 150; /* rows drawn at first, and added each time the end comes into view */
const MANY = 5; /* more than this asks once first */
let items = [], token = "", max = 20, live = false, last = "";
let held = false, known = [], preview = false;
let src = "", rp = "", said = "", shown = STEP;
const sel = new Set(), open = new Set(), busy = new Set();

const can = d => (d.status === "open" || d.status === "failed") && !busy.has(d.ref);
const hue = r => [...new Set(items.map(d => d.repo))].sort().indexOf(r) % 4;
const vis = () => {
  const q = $("#q").value.trim().toLowerCase();
  return items.filter(d => (!src || d.source === src) && (!rp || d.repo === rp) && (!q || `${d.text} ${d.repo} ${d.source} ${d.type} ${d.ref}`.toLowerCase().includes(q)));
};
function end(d) {
  const attach = d.session ? `<code>claude attach ${esc(d.session)}</code>` : "";
  if (busy.has(d.ref) || d.status === "starting") return `<div class="st"><b>Starting…</b>${attach}</div>`;
  if (d.status === "waiting") return `<div class="st"><b>Waiting for you</b>${attach}</div>`;
  if (d.status === "job") return `<div class="st"><b>Job ${esc(d.job)} started</b><small><a href="/board">See it on the board</a></small>${attach}</div>`;
  if (d.status === "closed") return `<div class="st"><b>Closed</b><small>${esc(d.error)}</small></div>`;
  if (d.status === "taken") return `<div class="st"><b>Taken</b><small>A session took it but has made no job yet. If none is running it:</small><code>/foundry:next ${esc(d.ref)}</code>${attach}</div>`;
  if (d.status === "failed") return `<div class="st bad"><b>Did not start</b><small>${esc(d.error)} <button type="button" data-go="${esc(d.ref)}">Try again</button></small>${attach}</div>`;
  if (d.auto) return `<div class="st"><b>${d.held ? "Waits to start" : "Starts in a moment"}</b><small>${d.held ? esc(d.held) + ". " : ""}<button type="button" data-go="${esc(d.ref)}">${d.held ? "Start it anyway" : "Start it now"}</button></small></div>`;
  return `<button type="button" class="go" data-go="${esc(d.ref)}">Start the job</button>`;
}
const TAG = {hotfix: ["hot", "Hotfix"], review: ["", "Review"]};
const row = d => `<div class="row${sel.has(d.ref) ? " on" : ""}"><input type="checkbox" data-c="${esc(d.ref)}" aria-label="Select: ${esc(d.text)}"${sel.has(d.ref) ? " checked" : ""}${can(d) ? "" : " disabled"}>
  <button type="button" class="tx" data-t="${esc(d.ref)}" aria-expanded="${open.has(d.ref)}"><span>${TAG[d.type] ? `<b class="tag ${TAG[d.type][0]}">${TAG[d.type][1]}</b>` : ""}${esc(d.text)}</span></button>
  <div class="rp"><i style="background:var(--r${hue(d.repo)})"></i>${esc(d.repo)}</div><div class="so"><b>${esc(d.source)}</b></div>${end(d)}</div>`;

function draw() {
  for (const r of sel) if (!items.some(d => d.ref === r && can(d))) sel.delete(r);
  const v = vis(), ready = v.filter(can);
  const repos = [...new Set(items.map(d => d.repo))].sort(), sources = [...new Set(items.map(d => d.source))].sort();
  if (src && !sources.includes(src)) src = "";
  if (rp && !repos.includes(rp)) rp = "";
  $("#n").textContent = items.filter(d => d.status !== "job" && d.status !== "closed").length;
  const n = (k, v) => items.filter(d => d[k] === v).length, pick = f => v => { f(v); shown = STEP; $("#list").scrollTop = 0; draw(); };
  choice($("#src"), {label: "Source", value: src, onChange: pick(v => src = v), options: [{value: "", text: "All"}, ...sources.map(s => ({value: s, text: s, note: n("source", s)}))]});
  choice($("#rp"), {label: "Repo", select: true, value: rp, onChange: pick(v => rp = v), options: [{value: "", text: "All repos", note: items.length}, ...repos.map(r => ({value: r, text: r, note: n("repo", r)}))]});
  /* keep the first row in view where it is, whatever is added above it */
  const list = $("#list"), edge = list.getBoundingClientRect().top + 40, top = list.scrollTop > 0 && [...list.querySelectorAll(".tx")].map(t => [t.dataset.t, t.closest(".row").getBoundingClientRect()]).find(([, r]) => r.bottom > edge);
  const a = document.activeElement, key = a && ["go", "c", "t"].find(k => a.dataset[k] !== undefined), val = key && a.dataset[key], all = a && a.id === "all";
  $("#list").innerHTML = `<div class="row head"><input type="checkbox" id="all" aria-label="Select everything shown"${ready.length ? "" : " disabled"}><div>Request</div><div>Repo</div><div>Source</div><div></div></div>` +
    (v.slice(0, shown).map(row).join("") + (v.length > shown ? `<div class="none" id="more">${v.length - shown} more…</div>` : "") || `<div class="none">${items.length ? "Nothing in the backlog matches this." : live ? "The backlog is empty. Press “Add a request” to write the first one." : ""}</div>`);
  const same = top && list.querySelector(`[data-t="${CSS.escape(top[0])}"]`);
  if (same) list.scrollTop += same.closest(".row").getBoundingClientRect().top - top[1].top;
  if (v.length > shown) more.observe($("#more"));
  picked();
  if (all) $("#all").focus();
  else if (key) document.querySelector(`[data-${key}="${CSS.escape(val)}"]`)?.focus();
}
/* everything that follows from the ticks, without drawing the list again */
function picked() {
  const ready = vis().filter(can), on = ready.filter(d => sel.has(d.ref)).length;
  $("#all").checked = ready.length > 0 && on === ready.length;
  $("#all").indeterminate = on > 0 && on < ready.length;
  $("#bar").hidden = !sel.size && !said;
  $("#bn").textContent = sel.size ? `${sel.size} selected` : "";
  $("#bt").textContent = said || (sel.size > max ? `At most ${max} can start at once.` : sel.size > 1 ? "They run side by side. Each stops for you at its plan, on the board." : "It stops for you at its plan.");
  $("#run").hidden = !sel.size;
  $("#run").disabled = sel.size > max;
  $("#run").textContent = sel.size === 1 ? "Start the job" : `Start ${sel.size} jobs`;
  $("#off").hidden = live;
  $("#off").textContent = live ? "" : "Offline: foundry's page server is not running. Run /foundry:board to start it.";
}
const more = new IntersectionObserver(es => { if (es.some(e => e.isIntersecting)) { more.disconnect(); shown += STEP; draw(); } }, {root: $("#list"), rootMargin: "600px"});
async function tick(force) {
  if (document.hidden && force !== true) return;
  try {
    const b = await getJSON("/api/backlog");
    items = b.items.reverse().map(d => ({...d, repo: d.repo || "Decided in the plan"})); token = b.token; max = b.max; live = true; held = b.paused; known = b.repos || []; preview = b.read_only; /* newest first */
  } catch { live = false; }
  const k = JSON.stringify([items, live, held, known]);
  if (k !== last) { last = k; draw(); form(); }
}
async function post(path, body) {
  try {
    const r = await fetch(path, {method: "POST", headers: {"X-Foundry-Token": token}, body: JSON.stringify(body)}), b = await r.json();
    return r.ok ? b : {...b, error: b.error || "It could not be done."};
  } catch { return {error: "Foundry's page server did not answer, so this may not have been done. Try again."}; }
}

/* a new request. What is being written stays in the form: the list is redrawn beside it, never the form's own text */
const HINT = {now: "It starts as soon as there is room, and stops for you at its plan.", later: "It waits here until you press Start."};
const fresh = () => ({repo: "", type: "feature", when: "later", ref: "p" + [...crypto.getRandomValues(new Uint8Array(6))].map(b => b.toString(16).padStart(2, "0")).join(""), error: "", busy: false});
let N = fresh();
function form() {
  $("#hold").hidden = !held; $("#pause").hidden = held || !live || preview;
  $("#new").disabled = !live || preview;
  const set = k => v => { N[k] = v; N.error = ""; form(); };
  choice($("#arp"), {label: "Repo", select: true, value: N.repo, onChange: set("repo"), options: [{value: "", text: N.type === "review" ? "From its address" : "Decided in the plan"}, ...known.map(r => ({value: r, text: r}))]});
  choice($("#aty"), {label: "Type", value: N.type, onChange: set("type"), options: [{value: "feature", text: "Change or bug"}, {value: "hotfix", text: "Urgent fix"}, {value: "review", text: "Review a pull request"}]});
  choice($("#awh"), {label: "When", value: N.when, onChange: set("when"), options: [{value: "later", text: "Keep for later"}, {value: "now", text: "Start now"}]});
  $("#want").placeholder = N.type === "review" ? "The full address of the pull request" : "In your own words: what should change, or what is wrong";
  $("#ahint").textContent = N.error || (held && N.when === "now" ? "Paused right now: it starts once you go on." : HINT[N.when]);
  $("#ahint").classList.toggle("bad", !!N.error);
  $("#ayes").textContent = N.busy ? "Adding…" : N.when === "now" ? "Add and start" : "Add to the backlog";
  $("#ayes").disabled = N.busy;
}
function show(on) { $("#add").hidden = !on; $("#new").setAttribute("aria-expanded", on); on ? $("#want").focus() : $("#new").focus(); }
$("#add").onsubmit = async e => {
  e.preventDefault();
  const text = $("#want").value.trim();
  if (N.busy) return;
  if (!text) { N.error = "Say what you want."; form(); return $("#want").focus(); }
  N.busy = true; form();
  const b = await post("/api/add", {text, repo: N.repo || null, type: N.type, now: N.when === "now", ref: N.ref});
  N.busy = false;
  if (b.error) { N.error = b.error; if (b.added) { N.ref = fresh().ref; last = ""; tick(true); } return form(); }
  const {repo} = N; N = {...fresh(), repo}; $("#want").value = "";
  src = rp = ""; $("#q").value = ""; shown = STEP; form(); show(false); last = ""; await tick(true); $("#list").scrollTop = 0;
};
$("#want").onkeydown = e => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); $("#add").requestSubmit(); } };
async function start(refs) {
  if (!refs.length) return;
  refs.forEach(r => { busy.add(r); sel.delete(r); });
  said = ""; draw();
  try {
    const r = await fetch("/api/start", {method: "POST", headers: {"Content-Type": "application/json", "X-Foundry-Token": token}, body: JSON.stringify({refs})});
    const b = await r.json();
    if (!r.ok) said = b.error;
    else for (const [ref, e] of Object.entries(b.errors)) { const d = items.find(d => d.ref === ref); if (d && d.status === "open") said = e; }
  } catch { said = "Foundry's page server did not answer, so nothing more was started."; }
  refs.forEach(r => busy.delete(r));
  last = ""; await tick(true);
  if (items.some(d => refs.includes(d.ref) && d.status === "failed")) { said = ""; draw(); } /* the row says why */
}
document.addEventListener("click", e => {
  const b = e.target.closest("button, input"); if (!b) return;
  const {go, t, c} = b.dataset;
  if (go !== undefined) return start([go]);
  if (t !== undefined) { open.has(t) ? open.delete(t) : open.add(t); b.setAttribute("aria-expanded", open.has(t)); return; }
  if (c !== undefined) { said = ""; b.checked ? sel.add(c) : sel.delete(c); b.closest(".row").classList.toggle("on", b.checked); return picked(); }
  if (b.id === "all") { const v = vis().filter(can), full = v.every(d => sel.has(d.ref)); said = ""; v.forEach(d => full ? sel.delete(d.ref) : sel.add(d.ref)); }
  else if (b.id === "new") return show($("#add").hidden);
  else if (b.id === "ano") return show(false);
  else if (b.id === "pause" || b.id === "goon") { post("/api/pause", {on: b.id === "pause"}).then(r => { said = r.error || ""; last = ""; tick(true); }); return; }
  else if (b.id === "clr") { sel.clear(); said = ""; }
  else if (b.id === "run") {
    if (sel.size <= MANY) return start([...sel]);
    $("#dh").textContent = `Start ${sel.size} jobs at once?`; $("#yes").textContent = `Start ${sel.size} jobs`; $("#dlg").showModal(); return;
  }
  else if (b.id === "yes") { $("#dlg").close(); return start([...sel]); }
  else if (b.id === "no") return $("#dlg").close();
  else return;
  draw();
});
$("#q").oninput = () => { shown = STEP; draw(); };
document.addEventListener("visibilitychange", () => tick());
form(); tick(true); setInterval(tick, 3000);
