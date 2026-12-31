/* A job, opened: what it asks and the user's answer, how it got here, and its files. board.js opens and closes it. */
import {$, esc, getJSON} from "/js/common.js";
import {markdown} from "/js/markdown.js";
import {REVIEWERS, REVIEW_FILE, code, nth, over, doing, result, steps} from "/js/jobs.js";

const left = $("#rleft"), foot = $("#rfoot"), side = $("#rside");
const LABEL = {approve: "Approve and start building", change: "Ask for a change", drop: "Drop it", post: "Post the review", again: "Review the new commits", skip: "Don’t post", retry: "Try again", draft: "Open as a draft", merge: "Merge", deploy: "Deploy", later: "Not yet", do: "Make these changes", leave: "I’ll answer them myself"};
const VERDICT = [["COMMENT", "Comment"], ["APPROVE", "Approve the pull request"], ["REQUEST_CHANGES", "Ask for changes"]];
const SENT = {do: "The changes are being made. They are pushed once they pass the checks and reviews.", leave: "Left to you.", approve: "Approved. It goes on by itself now.", change: "Your change is being worked in. You see the result here before anything is built or posted.", drop: "It is being closed. Its plan and files stay here.", post: "The review is being posted.", again: "The new commits are being reviewed.", skip: "Nothing is posted.", retry: "It is being tried again with your instruction.", draft: "It is being opened as a draft.", merge: "The approval and the checks are looked at once more, then it is merged.", deploy: "It is being deployed.", later: "It stays as it is until you are ready."};
const SURE = {drop: ["Drop this job? Its work stops and nothing is merged.", "Drop it", "Keep it"], merge: ["Merge it now?", "Merge", "Not now"], deploy: ["Deploy it now?", "Deploy", "Not now"]};
const USUAL = /^(Approve the (changed )?plan|Post the (changed )?review on #\d+|Read the answer)$/; /* what the buttons say already */
const WHY = {"plan-change": "You changed the plan", rework: "You asked for changes", overrule: "You overruled a finding", "human-review": "A teammate asked for changes", "failed-round": "A try did not pass", "stop-no": "You said not yet", "post-change": "You changed the review", escalate: "It needed your decision"};
const MOVED = {built: "Built, waiting for the other parts", pr: "Pull request opened", merge: "Ready to merge", "deploy-dev": "Merged", "deploy-prod": "Merged", "on-dev": "On dev", live: "Live", "live-awaiting-backmerge": "Live", posted: "Review handled", done: "Finished", abandoned: "Stopped", queued: "Approved, waiting for room to build"};

let p = null, D = null, seen = "", gone = false; /* the part as the board has it, and what the server says of it */
let A = [], at = 0, all = false, mode = "", draft = "", more = "", asks = {}, verdict = "", leave = new Set(), busy = "", sending = false, note = null, anyway = null, folded = true;
const url = f => f === "mockup.html" ? `/mockup/${encodeURIComponent(p.id + "-" + p.slug)}` : `/view#${encodeURIComponent(p.id + "-" + p.slug)}/${f.split("/").map(encodeURIComponent).join("/")}`;
const has = f => (p.files || []).includes(f);
const link = (f, text) => has(f) ? `<a href="${esc(url(f))}" target="_blank">${esc(text)}<i aria-hidden="true"> ↗</i></a>` : "";
const cap = s => s ? s[0].toUpperCase() + s.slice(1) : s;

/* ---- what the user has answered so far ---- */
const qs = () => D?.questions || [];
const ok = n => A[n].own !== null ? !!A[n].own.trim() : A[n].pick !== null;
const alters = n => A[n].own !== null ? !!A[n].own.trim() : A[n].pick !== null && A[n].pick !== qs()[n].suggested;
const open = () => qs().map((_, n) => n).filter(n => !ok(n));
const changed = () => qs().filter((_, n) => alters(n)).length + (more.trim() ? 1 : 0);
function fresh() {
  A = qs().map(q => ({pick: q.suggested, own: q.options.length ? null : ""}));
  at = 0; mode = draft = more = ""; asks = {}; leave = new Set(); note = anyway = null;
  verdict = D?.review?.verdict || "";
}

/* ---- drawing. Typed words live in the state above, and focus is put back, so a redraw loses nothing ---- */
function put(host, html) {
  if (host._html === html) return;
  const f = document.activeElement, id = host.contains(f) ? f.id : "", sel = id && f.tagName === "TEXTAREA" ? [f.selectionStart, f.selectionEnd] : null, y = host.scrollTop;
  host.innerHTML = host._html = html; host.scrollTop = y;
  if (id) { const n = document.getElementById(id); n?.focus({preventScroll: true}); if (sel) n?.setSelectionRange(...sel); }
}
const area = (id, value, label, hint) => `<textarea id="${id}" maxlength="8000" aria-label="${esc(label)}" placeholder="${esc(hint)}">${esc(value)}</textarea>`;
const about = q => (D.asks || []).filter(a => a.about === q);
const replies = q => about(q).map(a => `<div class="reply"><p><b>You asked:</b> ${esc(a.q)}</p><div>${markdown(a.a)}</div></div>`).join("");
function askBox(key, q) {
  const s = asks[key];
  return `<div class="ask">${replies(q)}${s ? `${area("ask-" + key, s.text, "Your question", "What do you want to know?")}${s.error ? `<p class="err" role="alert">${esc(s.error)}</p>` : ""}<div class="row"><button type="button" class="btn" id="send-${key}" data-send="${key}"${s.busy ? " disabled" : ""}>${s.busy ? "Reading the job…" : "Ask"}</button><button type="button" class="btn soft" data-unask="${key}">Cancel</button></div>`
    : `<button type="button" class="tx" id="askb-${key}" data-ask="${key}">${about(q).length ? "Ask something else" : key === "job" ? "Ask about this job" : "Not sure? Ask about this"}</button>`}</div>`;
}
function question(n) {
  const q = qs()[n], a = A[n], radio = (v, on, text, tag, extra = "") => `<label class="opt"><input type="radio" id="q${n}-${v}" name="q${n}" data-n="${n}" value="${v}"${on ? " checked" : ""}><span>${esc(text)}</span>${tag ? `<em>${tag}</em>` : ""}${extra}</label>`;
  return `<fieldset class="q" id="q${n}"><legend>${esc(q.q)}</legend>${q.why ? `<p>${esc(q.why)}</p>` : ""}${q.from === "product" ? `<p>Whoever asked for this may be deciding it too. Your answer settles it.</p>` : ""}
    ${q.options.length ? "" : `<div class="opts">${area(`own${n}`, a.own, q.q, "Write your answer")}</div>`}<div class="opts"${q.options.length ? "" : " hidden"}>${q.options.map((o, k) => radio(k, a.own === null && a.pick === k, o, k === q.suggested ? "suggested" : "")).join("")}${radio("own", a.own !== null, "My own answer", "", a.own !== null && q.options.length ? area(`own${n}`, a.own, "My own answer", "Write what you want instead") : "")}</div>${askBox(n, q.q)}</fieldset>`;
}
function questions() {
  const n = qs().length, todo = open().length;
  if (!n) return "";
  const key = todo ? `<p class="key">${all || n === 1 ? "" : "Yellow: "}${todo} need${todo > 1 ? "" : "s"} your answer.${todo < n ? " The others have a suggestion, so change only what you don’t like." : ""}</p>` : "";
  if (n === 1) return `<div class="qh"><h3>One question</h3></div>${key}${question(0)}`;
  return `<div class="qh"><h3>${all ? `All ${n} questions` : `Question ${at + 1} of ${n}`}</h3>${all ? "" : `<div class="dots">${qs().map((_, i) => `<button type="button" id="dot${i}" data-go="${i}" class="${ok(i) ? alters(i) ? "chg" : "" : "need"}" aria-label="Question ${i + 1}${ok(i) ? alters(i) ? ", changed by you" : "" : ", needs your answer"}"${i === at ? ' aria-current="true"' : ""}>${i + 1}</button>`).join("")}</div>`}<button type="button" class="tx" id="qall" data-all>${all ? "Show one at a time" : "Show all at once"}</button></div>${key}
    ${all ? qs().map((_, i) => question(i)).join("") : question(at) + `<div class="row"><button type="button" class="btn soft" id="qprev" data-go="${at - 1}"${at ? "" : " hidden"}>Previous</button><button type="button" class="btn" id="qnext" data-go="${at + 1}"${at < n - 1 ? "" : " hidden"}>Next question</button></div>`}`;
}
function review() {
  const r = D.review; if (!r) return "";
  if (r.error) return `<p class="err">The review cannot be posted as it is: ${esc(r.error)}. Ask for a change, and it is written again.</p>`;
  const tick = (id, html) => `<label class="opt"><input type="checkbox" id="c-${id}" data-c="${id}"${leave.has(id) ? "" : " checked"}><span>${html}</span></label>`;
  return `<fieldset class="q"><legend>Post it as</legend><div class="opts three">${VERDICT.map(([v, t]) => `<label class="opt"><input type="radio" name="verdict" id="v-${v}" data-v="${v}"${v === verdict ? " checked" : ""}><span>${t}</span>${v === r.verdict ? "<em>suggested</em>" : ""}</label>`).join("")}</div></fieldset>
    <div class="qh"><h3>What the author will read</h3></div><div class="md">${markdown(r.body)}</div>
    ${r.comments.length ? `<div class="qh"><h3>Comments on lines</h3></div><p class="key">Untick what should not be posted.</p><div class="opts">${r.comments.map((c, i) => tick(String(i + 1), `<code>${esc(c.path)}:${c.line}</code><div class="md">${markdown(c.text)}</div>`)).join("")}</div>` : ""}
    ${r.questions.length ? `<div class="qh"><h3>Questions about the product</h3></div><p class="key">Named in the review, for whoever decides on the product.</p><div class="opts">${r.questions.map((t, i) => tick("Q" + (i + 1), esc(t).replace(/\n/g, "<br>"))).join("")}</div>` : ""}
    ${r.settled?.length ? `<div class="qh"><h3>Asked before for another change</h3></div><p class="key">Nobody is asked again. Check that it is the same question.</p><ul>${r.settled.map(x => `<li>${esc(x.q)}<br>Asked then: ${esc(x.as)}<br>${x.decision ? `Decided: ${esc(x.decision)}` : "Not decided yet"}</li>`).join("")}</ul>` : ""}`;
}
const docs = () => [["spec.md", p.type === "review" ? "Read what it is about" : p.kind === "question" ? "Read the answer" : "Read the plan"], ["mockup.html", "See the mockup"], ["decision.md", "Read the decision"]].filter(([f]) => has(f) && (f !== "decision.md" || ["escalated", "review"].includes(D.stop))).map(([f, t]) => `<a class="btn" href="${esc(url(f))}" target="_blank">${t}<i aria-hidden="true"> ↗</i></a>`).join("") + (/^https:\/\//.test(D.pr || "") ? `<a class="btn" href="${esc(D.pr)}" target="_blank" rel="noopener">Open the pull request<i aria-hidden="true"> ↗</i></a>` : "");
const lines = (t, a) => a?.length ? `<h4>${t}</h4><ul>${a.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : "";
const cmd = c => `<code class="run">${esc(c)}</code>`;
/* what became of an answer that was given */
function standing() {
  if (D.state === "working") return `<div class="now"><h3>${esc(busy ? SENT[busy] : "Your answer is being carried out.")}</h3><p>It runs in the background. You can close this.</p></div>`;
  if (D.permission) return `<div class="now you"><h3>Claude needs a permission from you</h3><p>Only its own window can give it. Run this in a terminal:</p>${cmd("claude attach " + D.permission)}</div>`;
  if (D.state === "halfway" && !D.stop) return `<div class="now you"><h3>It stopped halfway</h3><p>The session that carried out your answer ended before it was done. Your words are kept. To go on, run this in any folder:</p>${cmd("/foundry:status " + code(p))}</div>`;
  if (!D.stop) return "";
  if (D.state === "dropped") return `<div class="now you"><h3>It changed before your answer was carried out</h3><p>So nothing was done. Look at it as it is now, and answer again.</p></div>`;
  if (D.state === "halfway") return `<div class="now you"><h3>It stopped halfway</h3><p>The session that carried out your answer ended before it was done. Answer again to go on.</p></div>`;
  if (D.state === "failed") return `<div class="now you"><h3>Your last answer was not carried out</h3><p>Its session did not start or ended at once. Answer again to try once more.</p></div>`;
  return "";
}
const waitsHere = () => D.stop && !["working", "permission"].includes(D.state);
function drawLeft() {
  if (gone) return put(left, `<p class="sum">Foundry’s page server did not answer. This page tries again by itself.</p>`);
  if (!D) return put(left, `<p class="sum">Loading…</p>`);
  const b = D.brief || {}, live = waitsHere(), hand = p.waiting_on === "you" && !D.stop;
  const plan = live && ["plan", "accept"].includes(D.stop);
  const said = lines("What you will notice", b.notice) + lines("What stays the same", b.same) + (b.risk ? `<h4>What could go wrong</h4><p>${esc(b.risk)}</p>` : ""), told = said && `<div class="said">${said}</div>`;
  put(left, `${note ? `<div class="now you" role="alert"><p>${esc(note)}</p></div>` : ""}${standing()}
    ${over(p) || p.waiting_on === "you" ? "" : `<p class="doing">${esc(doing(p))}${p.wait ? `. ${esc(p.wait)}` : ""}</p>`}
    ${hand ? `<div class="now you"><h3>${esc(p.wait || doing(p))}</h3><p>This one is answered in a Claude session. Run it in any folder:</p>${cmd("/foundry:status " + code(p))}</div>` : ""}
    ${live && (plan || D.stop === "review") && D.wait && !USUAL.test(D.wait) ? `<div class="now you"><p>${esc(D.wait)}</p></div>` : ""}
    ${live && !plan && D.stop !== "review" ? `<h3 class="big">${esc(D.wait || doing(p))}</h3>` : ""}
    ${b.summary ? `<div class="sum">${D.stop === "escalated" || D.stop === "review" ? markdown(b.summary) : `<p>${esc(cap(b.summary))}</p>`}</div>` : ""}
    ${D.review?.own && !b.questions ? `<div class="md">${markdown(D.review.own)}</div>` : ""}
    <div class="docs">${docs()}</div>
    ${(plan || !D.stop) && told ? live && qs().length ? `<details class="fold"${folded ? "" : " open"}><summary>What changes, what stays and what could go wrong</summary>${told}</details>` : told : ""}
    ${live && D.later ? `<div class="qh"><h3>Written in the chat since</h3></div><p class="key">The plan does not know this yet. Ask for a change if it should.</p><div class="md">${markdown(D.later)}</div>` : ""}
    ${live ? questions() + (D.stop === "review" ? review() : "") : ""}
    ${live && plan && D.unknowns ? `<div class="qh"><h3>Open points, as they were written</h3></div><p class="key">This plan is from before questions had choices. Approving takes every recommendation in it.</p><div class="md">${markdown(D.unknowns)}</div>${area("more", more, "Your answers or changes", "Answer any of them here, or say what should be different")}` : ""}
    ${live ? askBox("job", "") : ""}`);
}
function drawFoot() {
  foot.hidden = gone || !D || !waitsHere();
  if (foot.hidden) return;
  const n = open().length, c = changed(), bs = D.buttons, off = busy ? " disabled" : "", err = mode.startsWith("!") ? mode.slice(1) : "";
  const btn = (b, text, main) => `<button type="button" class="btn ${main ? "main" : "soft"}" id="b-${b}" data-b="${b}"${off}>${text}</button>`;
  const say = {change: "What should change?", retry: "What should it do differently?"}[mode];
  if (anyway) return put(foot, `<p role="alert">This job is open in a Claude session of yours. If you answer here, don’t answer there too.</p><button type="button" class="btn main" id="b-anyway" data-anyway${off}>Answer here anyway</button><button type="button" class="btn soft" data-no>Cancel</button>`);
  if (say) return put(foot, `<div class="box"><label for="draft">${say}</label>${area("draft", draft, say, "Write it in your own words")}<div class="row"><button type="button" class="btn main" id="b-send" data-yes="${mode}"${off}>${busy ? "Sending…" : "Send"}</button><button type="button" class="btn soft" data-no>Cancel</button></div></div>`);
  if (SURE[mode]) return put(foot, `<p>${SURE[mode][0]}${mode === "drop" && D.pr ? " Its open pull request is closed too." : ""}</p><button type="button" class="btn main" id="b-sure" data-yes="${mode}"${off}>${busy ? "Sending…" : SURE[mode][1]}</button><button type="button" class="btn soft" data-no>${SURE[mode][2]}</button>`);
  const first = bs[0], plan = first === "approve", asks_ = plan || first === "do";
  const status = err || (busy ? "Sending…" : asks_ && n ? `${n} question${n > 1 ? "s" : ""} still need${n > 1 ? "" : "s"} your answer` : plan && c ? `${c === 1 ? "One answer changes" : `${c} answers change`} the plan, so you see it again before anything is built` : D.stop === "review" && leave.size ? `${leave.size} left out` : "");
  put(foot, `<p role="status"${err ? ' class="err"' : ""}>${esc(status)}</p>` + bs.map((b, i) => btn(b, i ? LABEL[b] : asks_ && n ? "Go to the next open question" : plan && c ? "Update the plan" : plan && D.stop === "accept" ? "Accept" : LABEL[b], !i)).join(""));
}

/* ---- how it got here ---- */
const clock = t => { const d = new Date(t * 1000), today = new Date().toDateString() === d.toDateString(); return (today ? "" : d.toLocaleDateString(undefined, {day: "numeric", month: "short"}) + ", ") + d.toLocaleTimeString(undefined, {hour: "2-digit", minute: "2-digit"}); };
function past() {
  const T = D.files || {}, out = [], sec = s => Date.parse(s) / 1000, used = new Set(["job.json"]), review = p.type === "review";
  const add = (t, title, files = [], more = "") => { files.forEach(([f]) => used.add(f)); if (t) out.push({t, title, links: files.map(([f, x]) => link(f, x)).filter(Boolean), more}); };
  add(sec(D.created), D.source === "chat" ? "Asked for in the chat" : "You asked for it", [["request.md", "The request"], ["pr.md", "The pull request"]]);
  if (T["research.md"]) add(T["research.md"], "Looked into it", [["research.md", "What was found"]]);
  if (T["mockup.html"]) add(T["mockup.html"], "Mockup made", [["mockup.html", "See the mockup"], ["design.md", "Design notes"]]);
  const plans = D.history.filter(h => h.status === "plan");
  plans.slice(0, -1).forEach(h => add(sec(h.at), "Plan ready"));
  if (T["spec.md"] && !["intake", "research", "spec"].includes(p.status)) add(plans.length ? sec(plans.at(-1).at) : T["spec.md"], review ? "Read the change" : p.kind === "question" ? "Answer ready" : plans.length > 1 ? "Changed plan ready" : "Plan ready", [["spec.md", review ? "What it is about" : p.kind === "question" ? "Read the answer" : "Read the plan"]]);
  (p.rounds || []).forEach((r, i) => {
    const x = result(r), d = `round-${i + 1}/`, say = i ? `, ${nth(i + 1)} ${review ? "look" : "try"}` : "";
    if (T[d + "build.md"]) add(T[d + "build.md"], (i ? "Fixed" : "Built") + say, [[d + "build.md", "What was done"]]);
    if (T[d + "verify.md"]) add(T[d + "verify.md"], ({Passed: "Checks passed", Failed: "Checks failed"}[x.check] || "Checks running") + say, [[d + "verify.md", "The checks"]]);
    const rs = REVIEW_FILE.map((f, k) => [d + `review-${f}.md`, cap(REVIEWERS[k]), r[k + 1]]).filter(([f]) => T[f]);
    if (rs.length) add(Math.max(...rs.map(([f]) => T[f])), (x.bad.length ? "Review found problems" : x.busy.length ? "Being reviewed" : "Review passed") + say, rs.map(([f, n, c]) => [f, n + (c === "X" ? ", problems" : "")]));
    ["changes.md", "rework.md", "human-review.md", "whole.md", "not-posted.md"].forEach(f => T[d + f] && add(T[d + f], {"changes.md": "You asked for changes", "rework.md": "Sent back", "human-review.md": "A teammate’s comments", "whole.md": "Tried as a whole", "not-posted.md": "A review that was overtaken"}[f], [[d + f, "Read it"]]));
  });
  if (T["decision.md"]) add(T["decision.md"], review ? "Review written" : "Last check done", [["decision.md", "Read it"]]);
  D.interventions.filter(i => i.kind !== "failed-round").forEach(i => add(sec(i.at), WHY[i.kind] || cap(String(i.kind).replace(/-/g, " ")), [], i.note));
  D.history.forEach(h => MOVED[h.status] && add(sec(h.at), MOVED[h.status]));
  const rest = (p.files || []).filter(f => !used.has(f) && !/^brief-/.test(f) && !/(^|\/)\./.test(f) && /\.(md|json|html)$/.test(f));
  return [out.sort((a, b) => a.t - b.t), ["job.json", ...rest]];
}
const plainFile = f => cap(f.replace(/^round-(\d+)\//, (_, n) => nth(n) + " try: ").replace(/\.(md|json|html)$/, "").replace(/-/g, " "));
function drawSide() {
  if (!D) return put(side, "");
  const [done, rest] = past(), S = steps(p), cur = S.findIndex(s => s.cur), next = over(p) || ["design", "question"].includes(p.kind) ? [] : S.slice(cur < 0 ? 0 : cur + 1).map(s => ({Teammate: "A teammate reviews", Merge: "Merge, with your yes"}[s.n] || s.n));
  const here = over(p) ? "" : p.waiting_on === "you" && D.state !== "working" ? "you" : "go", F = D.facts || {}, short = s => esc(String(s || "").replace(/\s*\(.*$/s, "")), row = (k, v) => v ? `<dt>${k}</dt><dd>${v}</dd>` : "";
  put(side, `<h3>How it got here</h3><ol class="tl">${done.map(e => `<li><b>${esc(e.title)}</b><time>${esc(clock(e.t))}</time>${e.more ? `<p>${esc(e.more)}</p>` : ""}${e.links.length ? `<p>${e.links.join(" ")}</p>` : ""}</li>`).join("")}${here ? `<li class="${here}"><b>${esc(here === "you" ? "Waiting for you" : D.state === "working" ? "Carrying out your answer" : doing(p))}</b></li>` : ""}${next.map(n => `<li class="next">${esc(n)}</li>`).join("")}</ol>
    <h3>Details</h3><dl>${row("Repo", esc(p.repo || "Decided in the plan"))}${row("Version", short(p.version || F.Version))}${row("Branch", short(D.branch || F.Branch))}${row("Size", p.size || F.Size ? short(p.size || F.Size) + " of 10" : "")}${row("Pull request", p.pr ? /^https:\/\//.test(D.pr || "") ? `<a href="${esc(D.pr)}" target="_blank" rel="noopener">${esc(p.pr)}</a>` : esc(p.pr) : "")}${row("Linked jobs", linked)}</dl>
    <details${side.querySelector("details")?.open ? " open" : ""}><summary>All other files</summary><ul>${rest.map(f => `<li><a href="${esc(url(f))}" target="_blank">${esc(plainFile(f))}</a></li>`).join("")}</ul></details>`);
}
let linked = "";
const draw = () => { if (p) { drawLeft(); drawFoot(); drawSide(); } };

/* ---- what the server says ---- */
async function load() {
  const want = p?.id; if (!want) return;
  const got = await getJSON("/api/job?id=" + encodeURIComponent(want)).catch(() => null);
  if (p?.id !== want) return;
  if (!got) { if (!D) { gone = true; draw(); } return; }
  const k = JSON.stringify(got), other = !D || D.print !== got.print || D.stop !== got.stop;
  gone = false;
  if (busy && !sending && got.state !== "working") { busy = ""; seen = ""; } /* it was carried out, or it ended: the buttons are the user's again */
  if (k === seen) return;
  const typed = other && D && waitsHere() && (changed() || draft.trim());
  const keep = [...A.map((a, n) => a.own?.trim() ? `${qs()[n].q}\n${a.own.trim()}` : ""), draft.trim(), more.trim()].filter(Boolean).join("\n\n");
  const open_ = Object.fromEntries(Object.entries(asks).map(([n, s]) => [D && qs()[n] && got.questions[n]?.q !== qs()[n].q ? "job" : n, s]));
  seen = k; D = got;
  if (other) {
    fresh();
    asks = open_; /* a question being written is about the job, whatever became of the plan */
    if (typed && D.stop) { draft = keep; note = "This job has changed while you were answering. Here is how it is now." + (keep ? " What you wrote is kept under “Ask for a change”." : ""); }
  }
  draw();
}
async function post(path, body) {
  const r = await fetch(path, {method: "POST", headers: {"X-Foundry-Token": D.token}, body: JSON.stringify(body)}).catch(() => null);
  const said = await r?.json().catch(() => ({})) || {};
  return r?.ok ? said : {...said, error: said.error || "Foundry’s page server did not answer."};
}
async function send(button, force) {
  if (busy) return;
  busy = button; sending = true; const was = mode; draw();
  const said = await post("/api/answer", {job: p.id, button, print: D.print, anyway: !!force, words: ["change", "retry"].includes(button) ? [draft, more].filter(s => s.trim()).join("\n\n") : button === "approve" ? more : "",
    choices: A.map(a => a.own !== null ? {own: a.own} : {pick: a.pick}), verdict, leave: [...leave]});
  anyway = null; sending = false;
  if (said.error) {
    busy = ""; mode = "!" + said.error;
    if (said.open) { anyway = button; mode = was; }
    if (said.changed) seen = "";
    draw();
  } else { busy = said.button; mode = draft = more = ""; note = null; D = {...D, state: "working"}; seen = ""; draw(); }
  load();
}
async function question_(key) {
  const s = asks[key]; if (!s?.text.trim() || s.busy) return;
  const mine = p.id, q = key === "job" ? "" : qs()[key].q;
  s.busy = true; s.error = ""; draw();
  const said = await post("/api/ask", {job: mine, about: q, words: s.text});
  if (p?.id !== mine) return;
  if (said.error) { s.busy = false; s.error = said.error; } else { D.asks = [...(D.asks || []), said]; delete asks[key]; seen = ""; }
  draw();
}

/* ---- the user's hand ---- */
left.addEventListener("toggle", e => { if (e.target.matches(".fold")) folded = !e.target.open; }, true);
left.addEventListener("input", e => {
  const t = e.target, id = t.id;
  if (t.tagName !== "TEXTAREA") return;
  if (id.startsWith("own")) A[+id.slice(3)].own = t.value; else if (id === "more") more = t.value; else if (id.startsWith("ask-")) asks[id.slice(4)].text = t.value;
  if (mode.startsWith("!")) mode = "";
  drawFoot();
});
left.addEventListener("change", e => {
  const {n, v, c} = e.target.dataset;
  if (n !== undefined) { const own = e.target.value === "own"; A[n] = own ? {pick: null, own: ""} : {pick: +e.target.value, own: null}; if (own) { draw(); $("#own" + n)?.focus({preventScroll: true}); } }
  else if (v) verdict = v; else if (c) e.target.checked ? leave.delete(c) : leave.add(c); else return;
  if (mode.startsWith("!")) mode = "";
  draw();
});
const go = n => { at = n; draw(); if (all) $("#q" + n)?.scrollIntoView({block: "center"}); else ($(`#own${n}`) || $(`#q${n} input:checked`) || $(`#q${n} input`))?.focus({preventScroll: true}); };
left.addEventListener("click", e => {
  const b = e.target.closest("button"); if (!b) return;
  const d = b.dataset;
  if ("all" in d) { all = !all; draw(); }
  else if (d.go) go(+d.go);
  else if (d.ask) { asks[d.ask] = {text: ""}; draw(); $("#ask-" + d.ask)?.focus(); }
  else if (d.unask) { delete asks[d.unask]; draw(); }
  else if (d.send) question_(d.send);
});
foot.addEventListener("input", e => { if (e.target.id === "draft") draft = e.target.value; });
foot.addEventListener("click", e => {
  const b = e.target.closest("button"); if (!b) return;
  const {b: k, yes} = b.dataset;
  if ("no" in b.dataset) { mode = ""; anyway = null; draw(); }
  else if ("anyway" in b.dataset) send(anyway, true);
  else if (yes) { if (["change", "retry"].includes(yes) && !draft.trim() && !changed()) return $("#draft").focus(); send(yes); }
  else if (k === "approve" && open().length) go(open()[0]);
  else if (SURE[k] || ["change", "retry"].includes(k)) { mode = k; draw(); (k in SURE ? $("#b-sure") : $("#draft"))?.focus(); }
  else if (k) send(k);
});

/* show(part, links): the pop-up is about this part now. Called again whenever the board changes. */
export function show(part, links = "") {
  const other = p?.id !== part?.id, moved = JSON.stringify(p) !== JSON.stringify(part);
  p = part; linked = links;
  if (!p) return;
  if (other) { D = null; seen = ""; gone = false; busy = ""; A = []; all = false; folded = true; fresh(); [left, foot, side].forEach(h => { h._html = null; h.scrollTop = 0; }); }
  draw();
  if (other || moved) load();
}
setInterval(() => { if (p && !document.hidden) load(); }, 3000);
