/* What a job is and what it is doing, in words. Used by every page that names a job.
   A job is a whole feature, fix or other piece of work; a part is one pull request in one repo.
   A part is a job.json of its own: the job itself, then the jobs it lists as children. */
export const KIND = {feature: ["F", "Feature"], bug: ["B", "Bug"], upkeep: ["U", "Upkeep"], review: ["R", "Review"], design: ["D", "Design"], question: ["Q", "Question"]};
export const STAGES = [["Intake",["intake"]],["Spec",["research","spec"]],["Design",["design"]],["Plan",["plan"]],["Build",["queued","build","verify","parts"]],["Review",["review","whole-check"]],["Approve",["approve","built","escalated","post-review"]],["Human review",["pr","merge","posted","landing"]],["On dev",["deploy-dev","on-dev"]],["Live",["deploy-prod","live","live-awaiting-backmerge"]],["Done",["done","abandoned"]]];
const DONE = STAGES.length - 1;
export const REVIEWERS = ["security", "code", "usability", "design", "compatibility", "data"]; /* chips 1 to 6 of a round; chip 0 is the checks */
export const REVIEW_FILE = ["security", "code", "ux", "ui", "compat", "data"];

const arr = v => Array.isArray(v) ? v : [];
export const kindOf = j => KIND[j.kind] ? j.kind : {hotfix: "bug", review: "review"}[j.type] || "feature";
export const code = j => `${KIND[kindOf(j)][0]}-${/^\d+$/.test(j.id) ? +j.id : j.id}`;
export const nameOf = j => j.name || j.title || j.slug || "";
export const stageOf = j => { const i = STAGES.findIndex(s => s[1].includes(j.status)); return i < 0 ? 0 : i; };
/* a job whose work is in several repos has none of its own */
export const place = j => j.repo || "Whole job";
export const over = j => stageOf(j) === DONE;
export const blank = p => p.status === "abandoned" ? "Not done" : over(p) ? "Not needed" : "Not yet"; /* for a step with nothing to say */
export const nth = n => n + (n % 100 > 10 && n % 100 < 14 ? "th" : ["th", "st", "nd", "rd"][n % 10] || "th");
export const list = a => a.length < 2 ? a.join("") : a.slice(0, -1).join(", ") + " and " + a.at(-1);
const cap = s => s ? s[0].toUpperCase() + s.slice(1) : s;

/* whether its pop-up can take the answer (answers.py decides; a part's and a whole job's own stops need a session) */
export const answerable = p => p.waiting_on === "you" && !p.parent && !arr(p.children).length && (p.type === "review" ? p.status === "post-review" : ["plan", "escalated", "merge", "deploy-dev", "deploy-prod"].includes(p.status) || p.status === "pr" && arr(p.files).includes("brief-comments.json"));

/* whole jobs, each with its parts. It stands at the stage of the part that is furthest behind. */
export function wholeJobs(all) {
  const by = new Map(all.map(j => [j.id, j])), up = new Map();
  for (const j of all) for (const id of arr(j.children)) if (by.has(id)) up.set(id, j.id);
  for (const j of all) if (j.parent && by.has(j.parent)) up.set(j.id, j.parent);
  /* either side of the link is enough, at any depth, so no job can drop off the board */
  const root = id => { const seen = new Set(); while (up.has(id) && !seen.has(id)) { seen.add(id); id = up.get(id); } return seen.has(id) ? [...seen].sort()[0] : id; };
  const group = new Map();
  for (const j of all) { const r = root(j.id); group.set(r, [...(group.get(r) || []), j]); }
  return all.filter(j => root(j.id) === j.id).map(j => {
    const order = p => { const i = arr(j.children).indexOf(p.id); return p === j ? -1 : i < 0 ? 1e6 : i; };
    const parts = group.get(j.id).sort((a, b) => order(a) - order(b)), going = parts.filter(p => !over(p));
    /* while its parts are at work, a job without a repo stands where they do */
    const at = going.filter(p => p !== j || !["parts", "landing"].includes(j.status));
    return {...j, parts, going, stage: (at.length ? at : going).length ? Math.min(...(at.length ? at : going).map(stageOf)) : DONE,
      calls: going.filter(p => p.waiting_on === "you"), other: at.length > 0 && at.every(p => p.waiting_on === "other"),
      updated: parts.map(p => p.updated || "").sort().at(-1)};
  });
}

const tries = p => p.type === "review" ? 1 : Math.max(1, p.round || 0, arr(p.rounds).length);
const pr = p => p.pr ? " on " + p.pr : "";
/* the reviews start as soon as the checks pass, sometimes before the status says so */
const now = p => p.status === "verify" && arr(p.rounds).at(-1)?.[0] === "P" && arr(p.rounds).at(-1).slice(1).some(c => c !== "-") ? "review" : p.status;
/* one line: what is happening in this part now */
export function doing(p) {
  const n = tries(p), t = n > 1 ? `, ${nth(n)} try` : "", review = p.type === "review";
  switch (now(p)) {
    case "intake": return "Not started yet";
    case "research": return "Looking into it";
    case "spec": return review ? "Reading the change" : "Writing the plan";
    case "design": return "Drawing the mockup";
    case "plan": return "Plan ready for you";
    case "queued": return p.wait || "Waiting to start";
    case "built": return "Built" + (p.wait ? ". " + p.wait : ", waiting for the other parts");
    case "parts": return "Its parts are being built";
    case "whole-check": return "Trying all parts together";
    case "landing": return "Merging its parts in order";
    case "build": return n > 1 ? "Fixing what was found" + t : "Building";
    case "verify": return "Running the checks" + t;
    case "review": return "Being reviewed" + t;
    case "approve": return "Last check before " + (review ? "you see it" : "the pull request");
    case "escalated": return "Stuck, needs your decision";
    case "post-review": return p.waiting_on === "you" ? "Review ready for you" : "Posting the review";
    case "posted": return "Waiting for the author" + pr(p);
    case "pr": return p.draft ? `Draft pull request ${p.pr}, not sent for review` : p.waiting_on === "you" ? "Pull request is ready for you" : "Waiting for a teammate" + pr(p);
    case "merge": return "Ready to merge" + pr(p);
    case "deploy-dev": return "Merged, ready to deploy to dev";
    case "deploy-prod": return "Merged, ready to deploy";
    case "on-dev": return "On dev, not released yet";
    case "live": return "Live, not closed yet";
    case "live-awaiting-backmerge": return "Live, still to merge back";
    case "abandoned": return "Abandoned";
    case "done": return review ? "Review finished" : p.pr ? "Done, " + p.pr : "Done";
    default: return cap(String(p.status || "Unknown"));
  }
}

/* what a round's chips say: P passed, X found problems, . running, - did not run */
export function result(round) {
  const [check, ...rest] = arr(round), of = c => rest.map((x, i) => x === c ? REVIEWERS[i] : "").filter(Boolean);
  return {check: {P: "Passed", X: "Failed", ".": "Running"}[check] || "", bad: of("X"), good: of("P"), busy: of(".")};
}
/* the steps of a part, in words; cur marks where it is now */
export function steps(p) {
  const r = arr(p.rounds), review = p.type === "review", say = (i, w) => w + (r.length > 1 && !review ? `, ${nth(i + 1)} try` : "");
  const last = f => { for (let i = r.length - 1; i >= 0; i--) { const w = f(result(r[i])); if (w) return say(i, w); } return ""; };
  const seen = x => x.check, looked = x => x.busy.length ? "Running" : x.bad.length ? `${cap(list(x.bad))} found problems` : x.good.length ? "Passed" : "";
  /* the step it is on now shows this try only, never the result of the one before */
  const at_ = now(p), latest = f => { const w = r.length ? f(result(r.at(-1))) : ""; return w && say(r.length - 1, w); };
  const check = (at_ === "verify" ? latest : last)(seen), rev = (at_ === "review" ? latest : last)(looked);
  const at = stageOf(p), end = p.status === "abandoned";
  if (review) {
    const cur = over(p) ? 9 : {verify: 0, review: 1, approve: 1, "post-review": 2, posted: 3}[now(p)] ?? -1;
    return [["Checks", check], ["Review", rev], ["Your yes", cur > 2 ? "Done" : ""], ["Author", over(p) && !end ? "Finished" : ""]].map(([n, w], i) => ({n, w: w || (i === cur ? doing(p) : ""), cur: i === cur}));
  }
  const cur = over(p) ? 9 : {build: 0, verify: 1, review: 2, approve: 2, escalated: 2, built: 3, pr: 3, merge: 4, parts: 0, "whole-check": 1, landing: 4}[now(p)] ?? (at > 7 ? 9 : -1), n = tries(p);
  const row = [["Build", cur > 0 && r.length ? "Done" + (n > 1 ? `, ${nth(n)} try` : "") : ""], ["Check", check], ["Review", rev], ["Teammate", cur > 3 && p.pr && !end ? "Done" : ""], ["Merge", cur > 4 && p.pr && !end ? "Merged" : ""]];
  /* a step before the current one did happen, even when an old job kept no result of it */
  return row.map(([name, w], i) => ({n: name, w: i === cur && (i === 0 || i > 2 || !w) ? doing(p) : w || (i < cur && p.pr && !end ? "Not recorded" : ""), cur: i === cur}));
}
