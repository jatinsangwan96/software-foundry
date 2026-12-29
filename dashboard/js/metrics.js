import {$, esc, getJSON, saved, save, choice} from "/js/common.js";
import {code, nameOf} from "/js/jobs.js";

const PH = [["build","Build"],["orchestrator","Orchestrator"],["review","Review"],["verify","Verify"],["spec","Spec"],["design","Design"],["research","Research"],["wrap","Approve + retro"]];
const PC = Object.fromEntries(PH.map((p, i) => [p[0], `var(--p${i + 1})`]));
const PN = Object.fromEntries(PH);
const AGENTS = ["spec-writer","researcher","designer","builder","verifier","review-security","review-code","review-ux","review-ui","review-compat","review-data","approver","retro"];
const tick = v => "$" + (Number.isInteger(v) ? v : v.toFixed(1));
const usd = v => v >= 100 ? "$" + v.toFixed(0) : v >= 10 ? "$" + v.toFixed(1) : "$" + v.toFixed(2);
const kt = v => v >= 1e6 ? (v / 1e6).toFixed(1) + "M" : Math.round(v / 1e3) + "K";
const med = a => { if (!a.length) return 0; const s = [...a].sort((x, y) => x - y), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
const sum = a => a.reduce((x, y) => x + y, 0);
const semv = v => (v || "0.0.0").split(".").map(Number);
const vcmp = (a, b) => { const x = semv(a), y = semv(b); for (let i = 0; i < 3; i++) if (x[i] !== y[i]) return x[i] - y[i]; return 0; };
const tool = n => String(n).replace(/^mcp__(?:plugin_)?[^_]+(?:_[^_]+)*?__/, "");
const size = kb => kb >= 1024 ? (kb / 1024).toFixed(1) + " MB" : Math.round(kb) + " KB";
const wrapPh = p => p === "approve" || p === "retro" ? "wrap" : p;
const NS = "http://www.w3.org/2000/svg";
let M = null, ver = saved("foundry-metrics-ver") || "all", jobSel = null, runSort = "cost";
let view = saved("foundry-metrics-view") === "time" ? "time" : "path";

/* ---- tooltip: one, follows the pointer ---- */
const tip = $("#tip");
function showTip(e, html) { tip.innerHTML = html; tip.style.opacity = 1; moveTip(e); }
function moveTip(e) {
  const w = tip.offsetWidth, h = tip.offsetHeight;
  let x = e.clientX + 14, y = e.clientY + 14;
  if (x + w > innerWidth - 8) x = e.clientX - w - 14;
  if (y + h > innerHeight - 8) y = e.clientY - h - 14;
  tip.style.left = x + "px"; tip.style.top = y + "px";
}
function hideTip() { tip.style.opacity = 0; }
function hover(el, html) {
  el.addEventListener("pointerenter", e => showTip(e, typeof html === "function" ? html() : html));
  el.addEventListener("pointermove", moveTip);
  el.addEventListener("pointerleave", hideTip);
}
const row = (k, v, c) => `<div class="r"><span>${c ? `<i class="sw" style="background:${c}"></i>` : ""}${esc(k)}</span><span>${v}</span></div>`;

/* ---- svg helpers ---- */
function el(tag, attrs, parent) {
  const n = document.createElementNS(NS, tag);
  for (const k in attrs) n.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(n);
  return n;
}
function svg(host, w, h, label) {
  host.innerHTML = "";
  return el("svg", {viewBox: `0 0 ${w} ${h}`, role: "img", "aria-label": label}, host);
}
function text(p, x, y, s, attrs = {}) { const t = el("text", Object.assign({x, y}, attrs), p); t.textContent = s; return t; }
function niceMax(v) { if (v <= 0) return 1; const e = Math.pow(10, Math.floor(Math.log10(v))); for (const m of [1, 2, 2.5, 5, 10]) if (m * e >= v) return m * e; return 10 * e; }
// a bar whose data end (top) is rounded 4px and whose base sits square on the baseline
function barPath(x, y, w, h, r = 4) {
  r = Math.min(r, w / 2, h);
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
}
function hbarPath(x, y, w, h, r = 4) {
  r = Math.min(r, h / 2, w);
  return `M${x},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h - r}Q${x + w},${y + h} ${x + w - r},${y + h}H${x}Z`;
}
const width = host => Math.max(320, host.clientWidth || 800);

/* ---- data views ---- */
const inVer = v => ver === "all" || v === ver;
const jobsAll = () => Object.values(M.jobs).filter(j => j.runs > 0).sort((a, b) => a.id.localeCompare(b.id));
const jobsShown = () => jobsAll().filter(j => inVer(j.version)).sort((a, b) => vcmp(a.version, b.version) || a.id.localeCompare(b.id));
const runsShown = () => Object.values(M.runs).filter(r => r.turns > 0 && inVer(r.version));
const phasesOf = j => { const p = {}; for (const k in j.phases) p[wrapPh(k)] = (p[wrapPh(k)] || 0) + j.phases[k]; return p; };
const versions = () => [...new Set(Object.values(M.runs).map(r => r.version).filter(Boolean))].sort(vcmp);

function legend(host) {
  host.innerHTML = PH.map(([k, n]) => `<span><i style="background:${PC[k]}"></i>${esc(n)}</span>`).join("");
}

/* ---- header ---- */
function header() {
  const js = jobsShown(), rs = runsShown();
  $("#cJobs").textContent = js.length;
  $("#cRuns").textContent = rs.length;
  $("#cCost").textContent = usd(sum(js.map(j => j.cost)));
  $("#cMed").textContent = usd(med(js.map(j => j.cost)));
  const all = jobsAll();
  choice($("#vers"), {label: "Plugin version", value: ver === "all" ? "" : ver, onChange: v => { ver = v || "all"; save("foundry-metrics-ver", ver); render(); },
    options: [{value: "", text: "All versions", note: all.length + " jobs"}, ...versions().reverse().map(v => ({value: v, text: "v" + v, note: all.filter(x => x.version === v).length}))]});
  const g = new Date(M.generated);
  $("#gen").innerHTML = `<b>Collected</b>${g.toLocaleString([], {dateStyle: "medium", timeStyle: "short"})}`;
  const gone = Object.values(M.runs).filter(r => r.log_gone).length;
  const p = M.prices;
  $("#foot").textContent = `Cost is an estimate at API list prices ($/M tokens: Opus ${p.opus.input}/${p.opus.output}, Sonnet ${p.sonnet.input}/${p.sonnet.output}, cache reads ${p.opus.cache_read}/${p.sonnet.cache_read}), the same for every version; it is not what a subscription bills. Orchestrator cost is the session's, shared among its jobs by their agents' cost. ${gone} runs are kept from logs Claude Code has since deleted. Refresh with /foundry:metrics.`;
}

/* ---- chart A: cost per job, stacked by phase ---- */
function jobsChart() {
  const host = $("#cJobsChart"), js = jobsShown(), W = width(host), H = 300, L = 48, R = 8, T = 10, B = 54;
  const s = svg(host, W, H, `Cost per job by phase, ${js.length} jobs`);
  if (!js.length) { text(s, L, 40, "No jobs in this version."); return; }
  const max = niceMax(Math.max(...js.map(j => j.cost))), pw = W - L - R, ph = H - T - B;
  const y = v => T + ph - v / max * ph;
  for (let i = 0; i <= 4; i++) {
    const v = max * i / 4;
    el("line", {x1: L, x2: W - R, y1: y(v), y2: y(v), class: i ? "grid" : "base"}, s);
    text(s, L - 6, y(v) + 4, tick(v), {"text-anchor": "end"});
  }
  const slot = pw / js.length, bw = Math.max(6, Math.min(34, slot * .7));
  let prevV = null;
  js.forEach((j, i) => {
    const cx = L + slot * (i + .5), x = cx - bw / 2, p = phasesOf(j);
    let acc = 0;
    const keys = PH.map(q => q[0]).filter(k => p[k] > 0);
    keys.forEach((k, n) => {
      const top = y(acc + p[k]), bot = y(acc), last = n === keys.length - 1;
      const h = Math.max(0, bot - top - (n ? 2 : 0));
      if (h > 0) el("path", {d: last ? barPath(x, top, bw, h) : `M${x},${top}h${bw}v${h}h${-bw}Z`, fill: PC[k]}, s);
      acc += p[k];
    });
    if (j.id === jobSel) el("rect", {x: x - 3, y: y(j.cost) - 3, width: bw + 6, height: y(0) - y(j.cost) + 3, class: "sel"}, s);
    if (slot >= 22 || i % Math.ceil(22 / slot) === 0) text(s, cx, H - B + 16, code(j), {"text-anchor": "middle"});
    if (j.version !== prevV) {
      if (i) el("line", {x1: cx - slot / 2, x2: cx - slot / 2, y1: T, y2: H - B + 40, class: "grid", "stroke-dasharray": "3 3"}, s);
      text(s, cx - slot / 2 + 4, H - B + 37, "v" + (j.version || "?"), {class: "lab"});
      prevV = j.version;
    }
    const hit = el("rect", {x: cx - slot / 2, y: T, width: slot, height: ph, class: "hit", tabindex: 0, "aria-label": `${code(j)} ${nameOf(j)}, ${usd(j.cost)}`}, s);
    hover(hit, () => `<b>${esc(code(j))} ${esc(nameOf(j))}</b><br>${esc(j.repo || "")} · v${esc(j.version || "?")} · ${esc(j.status || "")}<br>${j.rounds} rounds${j.complexity ? " · " + esc(j.complexity) : ""}${j.design ? " · design" : ""}<hr style="border:0;border-top:1px solid #ffffff30;margin:5px 0">` +
      PH.filter(q => p[q[0]] > 0).map(q => row(q[1], usd(p[q[0]]), PC[q[0]])).join("") + row("Total", `<b>${usd(j.cost)}</b>`));
    const pick = () => { jobSel = j.id; render(); $("#job").scrollIntoView({behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth"}); };
    hit.addEventListener("click", pick);
    hit.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } });
  });
  const tb = $("#tJobs");
  tb.innerHTML = `<table><thead><tr><th>Job</th><th>Repo</th><th>Version</th><th>Status</th><th class="n">Rounds</th><th>Complexity</th>${PH.map(q => `<th class="n">${esc(q[1])}</th>`).join("")}<th class="n">Total</th></tr></thead><tbody>` +
    js.map(j => { const p = phasesOf(j); return `<tr><td><b>${esc(code(j))}</b> ${esc(nameOf(j))}</td><td>${esc(j.repo || "")}</td><td class="num">${esc(j.version || "")}</td><td>${esc(j.status || "")}</td><td class="n">${j.rounds}</td><td>${esc(j.complexity || "")}</td>${PH.map(q => `<td class="n">${p[q[0]] ? usd(p[q[0]]) : ""}</td>`).join("")}<td class="n"><b>${usd(j.cost)}</b></td></tr>`; }).join("") + "</tbody></table>";
}

/* ---- charts B: per version ---- */
function versionCharts() {
  const vs = versions(), all = jobsAll();
  const rows = vs.map(v => { const js = all.filter(j => j.version === v); return {v, js, med: med(js.map(j => j.cost)), rounds: med(js.map(j => j.rounds))}; }).filter(r => r.js.length);
  const host = $("#cVer"), W = width(host), rh = 30, L = 64, R = 150, H = rows.length * rh + 26;
  const s = svg(host, W, H, "Median cost per job by plugin version");
  const max = niceMax(Math.max(...rows.map(r => r.med), 1)), pw = W - L - R;
  for (let i = 0; i <= 4; i++) { const x = L + pw * i / 4; el("line", {x1: x, x2: x, y1: 0, y2: H - 20, class: i ? "grid" : "base"}, s); text(s, x, H - 6, tick(max * i / 4), {"text-anchor": "middle"}); }
  rows.forEach((r, i) => {
    const yy = i * rh + 6, w = Math.max(2, r.med / max * pw);
    text(s, L - 8, yy + 13, "v" + r.v, {"text-anchor": "end", class: "lab"});
    el("path", {d: hbarPath(L, yy, w, 18), fill: r.v === ver ? "var(--p1)" : "var(--dim)", opacity: r.v === ver || ver === "all" ? 1 : .55}, s);
    text(s, L + w + 6, yy + 13, `${usd(r.med)} · ${r.js.length} job${r.js.length > 1 ? "s" : ""}`, {class: "val"});
    const hit = el("rect", {x: 0, y: yy - 4, width: W, height: rh, class: "hit"}, s);
    hover(hit, `<b>v${esc(r.v)}</b>` + row("Jobs", r.js.length) + row("Median job", usd(r.med)) + row("Median rounds", r.rounds) + row("Total", usd(sum(r.js.map(j => j.cost)))));
  });
  const sh = $("#cShare"), W2 = width(sh), H2 = rows.length * rh + 6;
  const s2 = svg(sh, W2, H2, "Share of cost by phase in each plugin version");
  rows.forEach((r, i) => {
    const yy = i * rh + 6, p = {};
    r.js.forEach(j => { const q = phasesOf(j); for (const k in q) p[k] = (p[k] || 0) + q[k]; });
    const tot = sum(Object.values(p)) || 1, pw2 = W2 - L - 8;
    text(s2, L - 8, yy + 13, "v" + r.v, {"text-anchor": "end", class: "lab"});
    let x = L;
    const keys = PH.map(q => q[0]).filter(k => p[k] > 0);
    keys.forEach((k, n) => {
      const w = p[k] / tot * pw2 - (n < keys.length - 1 ? 2 : 0);
      if (w > 0) {
        const seg = el("path", {d: n === keys.length - 1 ? hbarPath(x, yy, w, 18) : `M${x},${yy}h${w}v18h${-w}Z`, fill: PC[k]}, s2);
        hover(seg, `<b>v${esc(r.v)} · ${esc(PN[k])}</b>` + row("Share", Math.round(p[k] / tot * 100) + "%") + row("Cost", usd(p[k])));
        if (w > 34) text(s2, x + 4, yy + 13, Math.round(p[k] / tot * 100) + "%", {class: "val", style: `fill:${k === "verify" ? "#0b0b0b" : "#fff"}`});
      }
      x += p[k] / tot * pw2;
    });
  });
}

/* ---- chart C: context by agent ---- */
function ctxChart() {
  const rs = runsShown(), host = $("#cCtx");
  const ag = AGENTS.filter(a => rs.some(r => r.agent === a));
  const W = width(host), rh = 30, L = 118, R = 250, H = ag.length * rh + 28;
  const s = svg(host, W, H, "Starting and peak context per agent run");
  if (!ag.length) { text(s, L, 20, "No runs in this version."); return; }
  const max = niceMax(Math.max(...rs.map(r => r.ctx_peak))), pw = W - L - R, x = v => L + v / max * pw;
  for (let i = 0; i <= 4; i++) { const v = max * i / 4; el("line", {x1: x(v), x2: x(v), y1: 0, y2: H - 20, class: i ? "grid" : "base"}, s); text(s, x(v), H - 6, kt(v), {"text-anchor": "middle"}); }
  ag.forEach((a, i) => {
    const L2 = rs.filter(r => r.agent === a), cy = i * rh + 14, col = PC[wrapPh(L2[0].phase)];
    const mf = med(L2.map(r => r.ctx_first)), mp = med(L2.map(r => r.ctx_peak));
    text(s, L - 10, cy + 4, a, {"text-anchor": "end", class: "lab"});
    el("line", {x1: x(mf), x2: x(mp), y1: cy, y2: cy, stroke: col, "stroke-width": 2}, s);
    L2.forEach(r => {
      const d = el("circle", {cx: x(r.ctx_peak), cy, r: 4, fill: col, stroke: "var(--placard)", "stroke-width": 1.5, opacity: .85}, s);
      hover(d, () => `<b>${esc(a)} · ${esc(M.jobs[r.job] ? code(M.jobs[r.job]) : r.job || "?")}${r.round ? " · round " + r.round : ""}</b>` + row("Model", esc(r.model || "")) + row("Version", "v" + esc(r.version || "?")) + row("Turns", r.turns) + row("Start", kt(r.ctx_first)) + row("Peak", kt(r.ctx_peak)) + row("Cost", usd(r.cost)));
    });
    el("circle", {cx: x(mf), cy, r: 5, fill: "var(--placard)", stroke: "var(--ink)", "stroke-width": 2}, s);
    el("rect", {x: x(mp) - 1, y: cy - 8, width: 2, height: 16, fill: "var(--ink)"}, s);
    text(s, W - R + 12, cy + 4, `start ${kt(mf)} · peak ${kt(mp)} · ${Math.round(med(L2.map(r => r.turns)))} turns`, {class: "val"});
  });
}

/* ---- table D: agent runs ---- */
function runsTable() {
  const rs = runsShown();
  const rows = AGENTS.filter(a => rs.some(r => r.agent === a)).map(a => {
    const L2 = rs.filter(r => r.agent === a), models = {}, kb = {}, tools = {};
    L2.forEach(r => { for (const k in r.models) models[k] = (models[k] || 0) + r.models[k]; for (const k in r.result_kb) kb[k] = (kb[k] || 0) + r.result_kb[k]; });
    return {a, ph: wrapPh(L2[0].phase), runs: L2.length, turns: Math.round(med(L2.map(r => r.turns))), first: med(L2.map(r => r.ctx_first)), peak: med(L2.map(r => r.ctx_peak)),
      cost: med(L2.map(r => r.cost)), total: sum(L2.map(r => r.cost)), write: med(L2.map(r => r.tokens.cache_write)), comp: sum(L2.map(r => r.compactions || 0)),
      models: Object.entries(models).sort((x, y) => y[1] - x[1]).map(([k, v]) => `${k} ${Math.round(v / sum(Object.values(models)) * 100)}%`).join(" · "),
      kb: Object.entries(kb).sort((x, y) => y[1] - x[1]).slice(0, 3).map(([k, v]) => `${esc(tool(k))} ${size(v / L2.length)}`).join(" · ")};
  });
  const cols = [["a","Agent"],["runs","Runs",1],["turns","Turns",1],["first","Start ctx",1],["peak","Peak ctx",1],["write","Cache writes",1],["cost","Per run",1],["total","Total",1],["models","Models"],["kb","Biggest tool results, per run"]];
  rows.sort((x, y) => typeof x[runSort] === "number" ? y[runSort] - x[runSort] : String(x[runSort]).localeCompare(String(y[runSort])));
  const fmt = (k, v) => k === "first" || k === "peak" || k === "write" ? kt(v) : k === "cost" || k === "total" ? usd(v) : esc(v);
  $("#tRuns").innerHTML = `<table><thead><tr>${cols.map(c => `<th class="${c[2] ? "n" : ""}"${runSort === c[0] ? ' aria-sort="descending"' : ""}><button type="button" data-k="${c[0]}">${c[1]}</button></th>`).join("")}</tr></thead><tbody>` +
    rows.map(r => `<tr>${cols.map(c => c[0] === "a" ? `<td><i class="sw" style="background:${PC[r.ph]}"></i>${esc(r.a)}</td>` : `<td class="${c[2] ? "n" : ""}">${fmt(c[0], r[c[0]])}</td>`).join("")}</tr>`).join("") + "</tbody></table>";
  $("#tRuns").querySelectorAll("th button").forEach(b => b.onclick = () => { runSort = b.dataset.k; runsTable(); });
}

/* ---- E: one job, every run ---- */
function jobView() {
  const all = jobsAll();
  if (!jobSel || !M.jobs[jobSel]) jobSel = all.length ? all[all.length - 1].id : null;
  choice($("#jobsel"), {label: "Job to show", select: true, value: jobSel, onChange: v => { jobSel = v; render(); },
    options: [...all].reverse().map(j => ({value: j.id, text: `${code(j)} ${nameOf(j)}`, note: "v" + (j.version || "?")}))});
  const j = M.jobs[jobSel], host = $("#cJob");
  if (!j) { host.innerHTML = ""; $("#jFacts").innerHTML = ""; $("#jFlow").innerHTML = ""; return; }
  const rs = Object.values(M.runs).filter(r => r.job === j.id && r.turns > 0 && r.start).sort((a, b) => a.start.localeCompare(b.start));
  const f = (k, v) => `<div>${k}<b>${v}</b></div>`;
  $("#jFacts").innerHTML = f("Repo", esc(j.repo || "?")) + f("Version", "v" + esc(j.version || "?")) + f("Status", esc(j.status || "?")) + f("Rounds", j.rounds) + f("Complexity", esc(j.complexity || "—")) +
    f("Builders", esc((j.builders || []).filter(Boolean).join(", ") || "—")) + f("Interventions", j.interventions) + f("Agent runs", rs.length) + f("Est. cost", usd(j.cost)) + f("Orchestrator", usd(j.phases.orchestrator || 0));
  tabs();
  if (view === "path") { flow(j, rs); return; }
  const W = width(host), rh = 34, L = 210, SP = Math.min(220, W * .22), R = 130, TOP = 18, H = rs.length * rh + 30 + TOP;
  const s = svg(host, W, H, `Agent runs of ${code(j)} ${nameOf(j)}`);
  if (!rs.length) { text(s, 0, 20, "No agent runs recorded."); return; }
  // Time axis with idle stretches squeezed: a gap longer than GAP between runs is drawn as GAP, with a break mark.
  const GAP = 10 * 6e4, iv = rs.map(r => [+new Date(r.start), +new Date(r.end || r.start)]).sort((x, y) => x[0] - y[0]);
  const spans = [];
  iv.forEach(([a, b]) => { const l = spans[spans.length - 1]; if (l && a <= l[1] + GAP) l[1] = Math.max(l[1], b); else spans.push([a, b]); });
  const t0 = spans[0][0], t1 = spans[spans.length - 1][1];
  const virt = t => { let v = 0; for (let k = 0; k < spans.length; k++) { const [a, b] = spans[k]; if (t <= a) return v; if (t <= b) return v + t - a; v += b - a; if (k + 1 < spans.length) { const g = spans[k + 1][0] - b; if (t < spans[k + 1][0]) return v + (t - b) / g * Math.min(g, GAP); v += Math.min(g, GAP); } } return v; };
  const vmax = Math.max(1, virt(t1));
  const gw = W - L - SP - R - 24, gx = v => L + virt(v) / vmax * gw;
  const cmax = Math.max(...rs.map(r => r.ctx_peak)), sx = L + gw + 16;
  const span = (t1 - t0) / 36e5; // wall-clock length, idle stretches included
  text(s, L, H - 6, new Date(t0).toLocaleString([], {month: "short", day: "numeric", hour: "2-digit", minute: "2-digit"}));
  text(s, L + gw, H - 6, `+${span >= 24 ? (span / 24).toFixed(1) + " days" : span.toFixed(1) + " h"}`, {"text-anchor": "end"});
  text(s, sx, H - 6, `context, 0–${kt(cmax)}`);
  let lastLab = -1e9;
  for (let k = 0; k + 1 < spans.length; k++) {
    const g = spans[k + 1][0] - spans[k][1];
    if (g <= GAP) continue;
    const bx = gx(spans[k][1] + g / 2), hrs = g / 36e5;
    el("line", {x1: bx, x2: bx, y1: TOP - 4, y2: H - 22, class: "base", "stroke-dasharray": "2 4"}, s);
    if (bx - lastLab > 70) {
      text(s, bx, 11, `${hrs >= 24 ? (hrs / 24).toFixed(1) + " d" : hrs >= 1 ? hrs.toFixed(1) + " h" : Math.round(hrs * 60) + " min"} idle`, {"text-anchor": "middle"});
      lastLab = bx;
    }
  }
  rs.forEach((r, i) => {
    const yy = TOP + i * rh + 4, col = PC[wrapPh(r.phase)], a = +new Date(r.start), b = +new Date(r.end || r.start);
    el("rect", {x: 0, y: yy - 2, width: W, height: rh - 2, fill: i % 2 ? "transparent" : "var(--grid)", opacity: .35}, s);
    text(s, 0, yy + 14, r.agent, {class: "lab"});
    text(s, 0, yy + 27, `${r.round ? "round " + r.round + " · " : ""}${r.model || ""}`);
    el("path", {d: hbarPath(gx(a), yy + 6, Math.max(4, gx(b) - gx(a)), 16), fill: col}, s);
    const pts = r.ctx_series || [], n = pts.length;
    if (n > 1) {
      const px = k => sx + k / (n - 1) * SP, py = v => yy + 26 - v / cmax * 24;
      el("path", {d: pts.map((v, k) => (k ? "L" : "M") + px(k).toFixed(1) + "," + py(v).toFixed(1)).join(""), fill: "none", stroke: col, "stroke-width": 2, "stroke-linejoin": "round"}, s);
      el("line", {x1: sx, x2: sx + SP, y1: yy + 26, y2: yy + 26, class: "base"}, s);
    }
    text(s, W - R + 8, yy + 14, `${usd(r.cost)} · ${r.turns} turns`, {class: "val"});
    text(s, W - R + 8, yy + 27, `${kt(r.ctx_first)} → ${kt(r.ctx_peak)}`);
    const hit = el("rect", {x: 0, y: yy - 2, width: W, height: rh - 2, class: "hit"}, s);
    const tk = Object.entries(r.result_kb || {}).slice(0, 4);
    hover(hit, () => `<b>${esc(r.agent)}${r.round ? " · round " + r.round : ""}</b><br>${esc(r.description || "")}` + row("Model", esc(r.model || "")) + row("Turns", r.turns) + row("Context start", kt(r.ctx_first)) + row("Context peak", kt(r.ctx_peak)) +
      row("Cache writes", kt(r.tokens.cache_write)) + row("Cache reads", kt(r.tokens.cache_read)) + row("Output", kt(r.tokens.output)) + row("Ran for", Math.round((b - a) / 6e4) + " min") + row("Cost", usd(r.cost)) +
      (tk.length ? `<hr style="border:0;border-top:1px solid #ffffff30;margin:5px 0">Biggest tool results` + tk.map(([k, v]) => row(tool(k), size(v))).join("") : ""));
  });
}

/* ---- job view tabs: Path or Timeline, one at a time ---- */
function tabs() {
  document.querySelectorAll('[role=tab]').forEach(t => {
    const on = t.dataset.view === view;
    t.setAttribute("aria-selected", on); t.tabIndex = on ? 0 : -1;
    $("#" + t.getAttribute("aria-controls")).hidden = !on;
  });
}
function setView(v, focus) {
  view = v; save("foundry-metrics-view", v); jobView();
  if (focus) $(`[role=tab][data-view=${v}]`).focus();
}
document.querySelectorAll('[role=tab]').forEach(t => {
  t.onclick = () => setView(t.dataset.view);
  t.onkeydown = e => { if (e.key === "ArrowRight" || e.key === "ArrowLeft") { e.preventDefault(); setView(view === "path" ? "time" : "path", true); } };
});

/* ---- E2: the path a job took ---- */
const NAME = {"spec-writer": "Spec writer", researcher: "Researcher", designer: "Designer", builder: "Builder", verifier: "Verifier",
  "review-security": "Security review", "review-code": "Code review", "review-ux": "UX review", "review-ui": "UI review",
  "review-compat": "Compat review", "review-data": "Data review", approver: "Approver", retro: "Retro"};
const dt = s => s ? new Date(s).toLocaleString([], {month: "short", day: "numeric", hour: "2-digit", minute: "2-digit"}) : "";
function verdict(j, agent, n) {
  const rr = (j.round_results || []).find(x => x.n === n);
  if (!rr) return null;
  const v = agent === "verifier" ? rr.verify : agent.startsWith("review-") ? (rr.reviews || {})[agent.slice(7)] : null;
  return v && v !== "running" && v !== "-" ? v : null;
}
function flow(j, runs) {
  const ev = [{t: "intake", at: j.created}];
  runs.forEach(r => (r.visits && r.visits.length ? r.visits : [{start: r.start, end: r.end, turns: r.turns, cost: r.cost, ctx_peak: r.ctx_peak, round: r.round}])
    .forEach((v, i) => ev.push({t: "run", at: v.start, end: v.end || v.start, r, v, round: v.round ?? r.round, resumed: i > 0})));
  (j.stops || []).forEach(x => ev.push({t: "stop", at: x.at, x}));
  ev.sort((a, b) => (a.at || "").localeCompare(b.at || "") || (a.t === "intake" ? -1 : 0));
  const steps = [];
  for (const e of ev) {
    const g = steps[steps.length - 1], t = +new Date(e.at);
    // parallel: it began while an agent of the step was still at work, or within seconds of the step (one dispatch)
    if (e.t === "run" && g && g.t === "run" && (t < g.until - 5e3 || t - g.from < 15e3)) { g.items.push(e); g.until = Math.max(g.until, +new Date(e.end)); }
    else steps.push({t: e.t, items: [e], from: t, until: +new Date(e.end || e.at)});
  }
  steps.push({t: "end", items: [{t: "end"}]});
  const box = e => {
    if (e.t === "intake") return `<span class="box in"><b>Intake</b><span class="m">${esc(dt(e.at))}</span></span>`;
    if (e.t === "end") return `<span class="box end" style="--c:var(--ink)"><b>${esc(j.status || "?")}</b><span class="m">${j.pr ? "PR #" + esc(j.pr) + " · " : ""}${esc(dt(j.updated))}</span></span>`;
    if (e.t === "stop") return `<span class="box you"><b>You · ${esc((e.x.kind || "").replace(/-/g, " "))}</b><span class="m">at ${esc(e.x.stage || "")} · ${esc(dt(e.at))}</span></span>`;
    const r = e.r, v = e.v, vd = verdict(j, r.agent, e.round);
    return `<span class="box" style="--c:${PC[wrapPh(r.phase)]}"><b>${esc(NAME[r.agent] || r.agent)}${vd ? `<span class="v ${vd === "PASS" ? "ok" : "no"}">${esc(vd)}</span>` : ""}</b>` +
      `<span class="m">${e.round ? "round " + e.round + " · " : ""}${esc(r.model || "")}${e.resumed ? ' · <span class="rs">resumed</span>' : ""}</span>` +
      `<span class="m">${v.turns} turns · ${usd(v.cost)} · peak ${kt(v.ctx_peak || r.ctx_peak)}</span></span>`;
  };
  let n = 0, cur = 0, html = "";
  const tips = [];
  for (const g of steps) {
    const rd = g.t === "run" ? Math.max(0, ...g.items.map(e => e.round || 0)) : 0;
    if (rd > cur) { html += `<li class="rnd">Round ${rd}</li>`; cur = rd; }
    n++;
    const inner = g.items.length > 1 ? `<span class="par"><span class="pl2">In parallel · ${g.items.length}</span>${g.items.map(box).join("")}</span>` : box(g.items[0]);
    html += `<li><span class="step"><span class="k">${n}</span>${inner}</span></li>`;
    g.items.forEach(e => tips.push(e));
  }
  const host = $("#jFlow");
  host.innerHTML = html;
  const runBoxes = [...host.querySelectorAll(".box")];
  runBoxes.forEach((b, i) => {
    const e = tips[i];
    if (!e) return;
    if (e.t === "run") hover(b, () => `<b>${esc(NAME[e.r.agent] || e.r.agent)}${e.round ? " · round " + e.round : ""}</b><br>${esc(e.r.description || "")}` + row("Model", esc(e.r.model || "")) + row("Started", dt(e.at)) +
      row("Ran for", Math.max(1, Math.round((+new Date(e.end) - +new Date(e.at)) / 6e4)) + " min") + row("Turns", e.v.turns) + row("Peak context", kt(e.v.ctx_peak || e.r.ctx_peak)) + row("Cost", usd(e.v.cost)));
    else if (e.t === "stop") hover(b, `<b>You stepped in · ${esc(e.x.kind || "")}</b><br>${esc(e.x.note || "")}`);
  });
}

/* ---- F: orchestrator sessions ---- */
function orchTable() {
  const ss = Object.entries(M.sessions).filter(([, s]) => s.turns > 0 && Object.keys(s.jobs || {}).length && inVer(s.version)).sort((a, b) => (a[1].start || "").localeCompare(b[1].start || ""));
  $("#tOrch").innerHTML = `<table><thead><tr><th>Started</th><th>Project</th><th>Version</th><th>Jobs</th><th class="n">Turns</th><th class="n">Start ctx</th><th class="n">Peak ctx</th><th>Turns by model (dark: Opus)</th><th class="n">Compactions</th><th class="n">Est. cost</th></tr></thead><tbody>` +
    ss.map(([id, s]) => {
      const m = s.models || {}, t = sum(Object.values(m)) || 1, o = m.opus || 0;
      const bar = `<span title="${esc(Object.entries(m).map(([k, v]) => k + " " + v).join(", "))}" style="display:inline-flex;width:120px;height:10px;gap:2px;vertical-align:middle">${Object.entries(m).sort().map(([k, v], i) => `<span style="flex:${v};background:${k === "opus" ? "var(--ink)" : k === "sonnet" ? "var(--line)" : "var(--dim)"};border-radius:${i ? "0 3px 3px 0" : "0"}"></span>`).join("")}</span> <span class="num">opus ${Math.round(o / t * 100)}%</span>`;
      return `<tr><td class="num">${s.start ? new Date(s.start).toLocaleDateString([], {month: "short", day: "numeric"}) : ""}</td><td>${esc((s.project || "").split("-").slice(-3).join("-"))}</td><td class="num">${esc(s.version || "")}</td><td class="num">${Object.keys(s.jobs).sort().map(esc).join(" ")}</td><td class="n">${s.turns}</td><td class="n">${kt(s.ctx_first)}</td><td class="n">${kt(s.ctx_peak)}</td><td>${bar}</td><td class="n">${s.compactions || 0}</td><td class="n">${usd(s.cost)}</td></tr>`;
    }).join("") + "</tbody></table>";
}

function render() {
  if (!M) return;
  header(); legend($("#leg1")); legend($("#leg2"));
  jobsChart(); versionCharts(); ctxChart(); runsTable(); jobView(); orchTable();
}

let rz; addEventListener("resize", () => { clearTimeout(rz); rz = setTimeout(render, 120); });

Promise.all([getJSON("/metrics.json"), getJSON("/board.json").catch(() => ({}))]).then(([d, b]) => {
  M = d;
  /* metrics.json keeps what a job was called when it was measured; the board has its kind and name now */
  for (const j of b.jobs || []) if (M.jobs[j.id]) Object.assign(M.jobs[j.id], {kind: j.kind, name: j.name}); $("#main").hidden = false;
  if (ver !== "all" && !versions().includes(ver)) ver = "all";
  render();
}).catch(() => { $("#none").hidden = false; });
