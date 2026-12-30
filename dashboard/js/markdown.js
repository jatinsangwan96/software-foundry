/* Markdown as readable HTML. What it is given was written by agents, sometimes from a stranger's words: everything is
   escaped first, no HTML of the text survives, and a link leads only to http(s). */
import {esc} from "/js/common.js";

function inline(s) {
  /* what is finished is put aside, so that no later rule can write inside a tag */
  const kept = [], keep = html => `\u0000${kept.push(html) - 1}\u0000`;
  const link = (u, t) => keep(`<a href="${u}" target="_blank" rel="noopener noreferrer">`) + t + keep("</a>");
  s = esc(s).replace(/'/g, "&#39;").replace(/(`+)(.+?)\1/g, (_, t, c) => keep(`<code>${c.trim()}</code>`));
  s = s.replace(/!?\[([^\]]+)\]\((https?:\/\/[^\s)\u0000]+)\)/g, (_, t, u) => link(u, t))
    .replace(/(^|[\s(])(https?:\/\/[^\s<)\u0000]+[^\s<).,;:!?\u0000])/g, (_, a, u) => a + link(u, keep(u)))
    .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/(^|[^\w*])\*([^\s*][^*]*?)\*(?!\w)/g, "$1<i>$2</i>").replace(/(^|[^\w])_([^\s_][^_]*?)_(?!\w)/g, "$1<i>$2</i>");
  return s.replace(/\u0000(\d+)\u0000/g, (_, i) => kept[i] ?? "");
}
const cells = l => l.trim().replace(/^\||\|$/g, "").split(/(?<!\\)\|/).map(c => c.trim().replace(/\\\|/g, "|"));
const ITEM = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/;

export function markdown(text) {
  const L = String(text ?? "").replace(/\u0000/g, "").replace(/\r\n?/g, "\n").split("\n"), out = [];
  let i = 0;
  const list = depth => { /* one list and the lists inside it */
    const m = L[i].match(ITEM), ordered = /\d/.test(m[2]), from = m[1].length, tag = ordered ? "ol" : "ul";
    let html = `<${tag}${ordered && parseInt(m[2], 10) !== 1 ? ` start="${parseInt(m[2], 10)}"` : ""}>`;
    while (i < L.length) {
      const n = L[i].match(ITEM);
      if (!n || n[1].length < from || n[1].length > from + 1 || /\d/.test(n[2]) !== ordered) break;
      i++;
      let body = n[3], inner = "";
      while (i < L.length) {
        const k = L[i].match(ITEM);
        if (k && k[1].length > from + 1 && depth < 8) inner += list(depth + 1);
        else if (!k && /^\s+\S/.test(L[i])) body += "\n" + L[i++].trim();
        else if (!L[i].trim() && /^\s+\S/.test(L[i + 1] || "") ) i++;
        else break;
      }
      const box = body.match(/^\[([ xX])\]\s+/);
      html += `<li${box ? ' class="box"' : ""}>${box ? (box[1] === " " ? "☐ " : "☑ ") : ""}${inline(box ? body.slice(box[0].length) : body).replace(/\n/g, "<br>")}${inner}</li>`;
      while (i < L.length && !L[i].trim() && ITEM.test(L[i + 1] || "") && L[i + 1].match(ITEM)[1].length === from) i++;
    }
    return html + `</${tag}>`;
  };
  while (i < L.length) {
    const l = L[i];
    if (!l.trim()) { i++; continue; }
    const fence = l.match(/^\s*(```+|~~~+)/);
    if (fence) {
      const from = ++i; while (i < L.length && !L[i].trim().startsWith(fence[1])) i++;
      out.push(`<pre>${esc(L.slice(from, i++).join("\n"))}</pre>`); continue;
    }
    const h = l.match(/^(#{1,6})\s+(.*?)\s*#*$/);
    if (h) { out.push(`<h${h[1].length}>${inline(h[2])}</h${h[1].length}>`); i++; continue; }
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(l)) { out.push("<hr>"); i++; continue; }
    if (/^\s*>/.test(l)) {
      const q = []; while (i < L.length && /^\s*>/.test(L[i])) q.push(L[i++].replace(/^\s*>\s?/, ""));
      out.push(`<blockquote>${q.map(inline).join("<br>")}</blockquote>`); continue;
    }
    if (l.includes("|") && /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/.test(L[i + 1] || "")) {
      const head = cells(l), rows = []; i += 2;
      while (i < L.length && L[i].includes("|") && L[i].trim()) rows.push(cells(L[i++]));
      out.push(`<div class="scroll"><table><thead><tr>${head.map(c => `<th>${inline(c)}</th>`).join("")}</tr></thead><tbody>${rows.map(r => `<tr>${head.map((_, k) => `<td>${inline(r[k] || "")}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`); continue;
    }
    if (ITEM.test(l)) { out.push(list(0)); continue; }
    const p = [l]; i++;
    while (i < L.length && L[i].trim() && !/^\s*(#{1,6}\s|>|```|~~~)/.test(L[i]) && !ITEM.test(L[i])) p.push(L[i++]);
    out.push(`<p>${p.map(x => inline(x.trim())).join(/^[A-Z][\w ]{1,20}: /.test(l) ? "<br>" : " ")}</p>`);
  }
  return out.join("\n");
}
