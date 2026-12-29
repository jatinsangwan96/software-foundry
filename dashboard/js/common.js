/* Shared by every page: small helpers, the page links and theme button, and the choice control. */
export const $ = s => document.querySelector(s);
export const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
export const getJSON = url => fetch(url, {cache: "no-store"}).then(r => r.ok ? r.json() : Promise.reject(new Error(url + " " + r.status)));
/* localStorage may be blocked; a page must still work without it */
export const saved = k => { try { return localStorage.getItem(k); } catch { return null; } };
export const save = (k, v) => { try { localStorage.setItem(k, v); } catch { /* not kept */ } };

/* ---- page links and theme ---- */
const PAGES = [["/", "Home"], ["/board", "Board"], ["/backlog", "Backlog"], ["/metrics", "Metrics"]];
const mq = matchMedia("(prefers-color-scheme: dark)");
const nav = $("#pages"), at = location.pathname.replace(/\.html$/, "").replace(/^\/index$/, "/");
nav.innerHTML = PAGES.map(([u, n]) => `<a href="${u}"${u === at ? ' aria-current="page"' : ""}>${n}</a>`).join("") +
  `<button type="button" id="theme"><span aria-hidden="true">&#9680;</span><span></span></button>`;
function theme() {
  const t = saved("foundry-theme") || (mq.matches ? "dark" : "light"), to = t === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = t;
  $("#theme").lastElementChild.textContent = to === "dark" ? "Dark" : "Light";
  $("#theme").setAttribute("aria-label", `Switch to ${to} theme`);
}
$("#theme").onclick = () => { save("foundry-theme", document.documentElement.dataset.theme === "dark" ? "light" : "dark"); theme(); };
mq.addEventListener("change", theme);
theme();

/* ---- choice: one value out of several ----
   choice(host, {label, options: [{value, text, note}], value, onChange, select})
   Up to four values are buttons; more become a select. An option whose value is "" ("All …") does not
   count. select: true always gives a select. Call it again on every render: it redraws only when
   something changed. While its menu is open, a new state waits until the menu closes. */
let ids = 0;
export function choice(host, state) {
  const {label, options, value, onChange, select = false} = state;
  host._change = onChange;
  host._next = host._open ? state : null;
  if (host._open) return;
  const key = JSON.stringify([label, options, value, select]);
  if (host._key === key) return;
  host._key = key;
  const focused = host.contains(document.activeElement), many = select || options.filter(o => o.value !== "").length > 4;
  host.classList.add("choice");
  if (!many) {
    host.setAttribute("role", "group"); host.setAttribute("aria-label", label);
    host.innerHTML = options.map((o, i) => `<button type="button" data-i="${i}" aria-pressed="${o.value === value}">${esc(o.text)}</button>`).join("");
    host.querySelectorAll("button").forEach(b => b.onclick = () => host._change(options[b.dataset.i].value));
    if (focused) host.querySelector("[aria-pressed=true]")?.focus();
    return;
  }
  host.removeAttribute("role"); host.removeAttribute("aria-label");
  const id = "menu" + ++ids, cur = Math.max(0, options.findIndex(o => o.value === value));
  host.innerHTML = `<button type="button" class="pick" role="combobox" aria-haspopup="listbox" aria-expanded="false" aria-controls="${id}" aria-label="${esc(label)}: ${esc(options[cur]?.text)}"><span class="v">${esc(options[cur]?.text)}</span></button>
    <div class="menu" id="${id}" role="listbox" aria-label="${esc(label)}" hidden>${options.map((o, i) => `<div role="option" id="${id}-${i}" data-i="${i}" aria-selected="${i === cur}"><span>${esc(o.text)}</span>${o.note !== undefined ? `<small>${esc(o.note)}</small>` : ""}</div>`).join("")}</div>`;
  const b = host.firstElementChild, m = host.lastElementChild;
  let on = cur, typed = "", timer;
  const mark = i => {
    m.children[on]?.classList.remove("on");
    on = Math.max(0, Math.min(options.length - 1, i));
    m.children[on]?.classList.add("on");
    m.children[on]?.scrollIntoView({block: "nearest"});
    b.setAttribute("aria-activedescendant", `${id}-${on}`);
  };
  const outside = e => { if (!host.contains(e.target)) close(); };
  const open = () => {
    host._open = true; m.hidden = false; b.setAttribute("aria-expanded", "true");
    m.classList.remove("right"); m.classList.toggle("right", m.getBoundingClientRect().right > innerWidth - 8);
    mark(cur); document.addEventListener("pointerdown", outside, true);
    b.focus(); /* Safari does not focus a button that is clicked, and the keys are handled there */
  };
  const close = () => {
    host._open = false; m.hidden = true; b.setAttribute("aria-expanded", "false"); b.removeAttribute("aria-activedescendant");
    document.removeEventListener("pointerdown", outside, true);
    if (host._next) choice(host, host._next);
  };
  const take = i => { close(); host.querySelector("button").focus(); if (options[i] && options[i].value !== value) host._change(options[i].value); };
  b.onclick = () => host._open ? close() : open();
  b.onblur = e => { if (host._open && !host.contains(e.relatedTarget)) close(); };
  m.onpointerdown = e => e.preventDefault(); /* keep focus on the button */
  m.onpointermove = e => { const o = e.target.closest("[role=option]"); if (o && +o.dataset.i !== on) mark(+o.dataset.i); };
  m.onclick = e => { const o = e.target.closest("[role=option]"); if (o) take(+o.dataset.i); };
  b.onkeydown = e => {
    const step = {ArrowDown: 1, ArrowUp: -1, PageDown: 8, PageUp: -8, Home: -1e6, End: 1e6}[e.key];
    if (step) { e.preventDefault(); host._open ? mark(on + step) : open(); }
    else if (e.key === "Escape" && host._open) { e.preventDefault(); close(); }
    else if (e.key === "Enter" || (e.key === " " && !typed)) { e.preventDefault(); host._open ? take(on) : open(); }
    else if (e.key.length === 1 && !e.metaKey && !e.ctrlKey && !e.altKey) { /* type to find: a start first, then anywhere */
      e.preventDefault(); if (!host._open) open();
      typed += e.key.toLowerCase(); clearTimeout(timer); timer = setTimeout(() => typed = "", 900);
      const t = options.map(o => o.text.toLowerCase());
      let i = t.findIndex(x => x.startsWith(typed)); if (i < 0) i = t.findIndex(x => x.includes(typed));
      if (i >= 0) mark(i);
    }
  };
  if (focused) b.focus();
}
