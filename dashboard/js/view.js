import {$, esc, getJSON, saved, save, choice} from "/js/common.js";
import {markdown} from "/js/markdown.js";
import {nth} from "/js/jobs.js";

/* /view#<job folder>/<file> */
const NAMES = {"spec.md": "The plan", "design.md": "Design notes", "request.md": "The request", "decision.md": "The decision", "research.md": "What was found", "retro.md": "Lessons", "pr.md": "The pull request", "job.json": "The job’s record"};
let raw = saved("foundry-file") === "raw", text = null, brief = null, file = "";
const plain = f => NAMES[f] || (f[0] || "").toUpperCase() + f.slice(1).replace(/^round-(\d+)\//i, (_, n) => nth(n) + " try: ").replace(/\.(md|json|html)$/, "").replace(/-/g, " ");
const list = (t, a) => a?.length ? `<h2>${t}</h2><ul>${a.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : "";
function easy() {
  if (!/\.md$/.test(file)) return null;
  if (file !== "spec.md" || !brief) return markdown(text);
  /* what a person needs first, then every section as it was written */
  const [top, ...rest] = text.split(/^## /m), title = top.match(/^#\s+(.+)$/m)?.[1] || "The plan";
  const fold = (h, body) => `<details><summary>${esc(h)}</summary><div class="md">${markdown(body)}</div></details>`;
  return `<h1>${esc(title)}</h1><p class="lead">${esc(brief.summary)}</p>${list("What you will notice", brief.notice)}${list("What stays the same", brief.same)}${brief.risk ? `<h2>What could go wrong</h2><p>${esc(brief.risk)}</p>` : ""}<h2>The details</h2>` +
    fold("Version, branch and open points", top.replace(/^#\s+.+$/m, "")) + rest.map(s => { const i = s.indexOf("\n"); return fold(i < 0 ? s : s.slice(0, i), i < 0 ? "" : s.slice(i)); }).join("");
}
function draw() {
  const m = $("#text"), html = text === null || raw ? null : easy();
  $("#how").hidden = text === null || !/\.md$/.test(file);
  choice($("#how"), {label: "How to show it", value: raw ? "raw" : "easy", options: [{value: "easy", text: "Easy to read"}, {value: "raw", text: "Original file"}], onChange: v => { raw = v === "raw"; save("foundry-file", v); draw(); }});
  m.className = html === null ? "raw" : "md";
  if (html === null) m.textContent = text ?? "This file could not be found."; else m.innerHTML = html;
}
async function load() {
  let parts = []; try { parts = location.hash.slice(1).split("/").map(decodeURIComponent); } catch { /* not an address of ours */ }
  const [job, ...f] = parts; file = f.join("/"); text = brief = null;
  const at = `/jobs/${encodeURIComponent(job || "")}/${f.map(encodeURIComponent).join("/")}`;
  if (/^\d+-[\w-]+$/.test(job || "") && file && !f.includes("..")) {
    const [r, j] = await Promise.all([fetch(at, {cache: "no-store"}).catch(() => null), getJSON("/api/job?id=" + job.split("-")[0]).catch(() => null)]);
    text = r?.ok ? await r.text() : null;
    brief = j?.plan_brief || null;
    $("#vjob").textContent = j ? `${j.code}, ${j.name}` : "";
  }
  $("#vname").textContent = plain(file); document.title = `${plain(file)} · ${$("#vjob").textContent || "Foundry"}`;
  draw(); scrollTo(0, 0);
}
addEventListener("hashchange", load);
load();
