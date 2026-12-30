"""What becomes of a job's text on the page. Needs node; without it these are skipped."""
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import unittest
from html.parser import HTMLParser

from base import ROOT
import serve

BAD = ["[x](https://a(https://b/onmouseover=location='javascript:alert(1)'//)", "<script>alert(1)</script>", "<img src=x onerror=alert(1)>", "[x](javascript:alert(1))",
       "![x](https://a\"onerror=alert(1))", "https://a\"onmouseover=\"alert(1)", "`[x](https://a)` https://b/`c`", "**[a](https://b) https://c**", "[https://a](https://b)",
       "| a | b |\n|---|---|\n| <b onclick=1> | https://x\"y |", "> <svg onload=1>", "- [ ] <iframe src=x>", "```\n</pre><script>1</script>\n```", "# <a href=\"javascript:1\">x</a>",
       "\u00000\u0000 [x](https://a)", "_https://a_b_' onfocus='1_", "[`a`](https://b(https://c/onclick=1)", "[a [b](https://c)](https://d)"]


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.seen = []

    def handle_starttag(self, tag, attrs):
        self.seen.append((tag, dict(attrs)))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Markdown(unittest.TestCase):
    def turn(self, texts):
        def read(name):
            with open(os.path.join(ROOT, "dashboard", "js", name), encoding="utf-8") as f:
                return f.read()
        esc = re.search(r"^export const (esc = .*)$", read("common.js"), re.M).group(1)
        js = "const " + esc + "\n" + re.sub(r"^import .*$", "", read("markdown.js"), flags=re.M).replace("export function", "function") + "\nconsole.log(JSON.stringify(%s.map(markdown)))" % json.dumps(texts)
        p = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=20)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def test_nothing_in_a_text_becomes_a_script(self):
        for text, html in zip(BAD, self.turn(BAD)):
            t = Tags()
            t.feed(html)
            for tag, attrs in t.seen:
                self.assertIn(tag, {"p", "a", "b", "i", "code", "pre", "ul", "ol", "li", "blockquote", "div", "table", "thead", "tbody", "tr", "th", "td", "br", "hr", "h1", "h2", "h3"}, text)
                self.assertLessEqual(set(attrs), {"href", "target", "rel"} if tag == "a" else {"class", "start"}, "%s -> %s" % (text, html))
                self.assertTrue(tag != "a" or attrs["href"].startswith(("https://", "http://")), text)
            self.assertNotIn("\u0000", html)

    def test_it_reads_as_it_should(self):
        self.assertEqual(self.turn(["See `a.ts` and [this](https://x.y/z), or https://q.r/s."]),
                         ['<p>See <code>a.ts</code> and <a href="https://x.y/z" target="_blank" rel="noopener noreferrer">this</a>, or <a href="https://q.r/s" target="_blank" rel="noopener noreferrer">https://q.r/s</a>.</p>'])


class Policy(unittest.TestCase):
    def test_pages_run_only_their_own_scripts(self):
        for n in ("index", "board", "backlog", "metrics", "view"):
            with open(os.path.join(ROOT, "dashboard", n + ".html"), "rb") as f:
                page = f.read()
            policy = serve.own_policy(page)
            scripts = re.search(r"script-src ([^;]*)", policy).group(1)
            self.assertNotIn("unsafe", scripts)
            for s in re.findall(rb"<script>(.*?)</script>", page, re.S):
                self.assertIn(base64.b64encode(hashlib.sha256(s).digest()).decode(), scripts)
            self.assertIsNone(re.search(rb"<[^>]+\son\w+=", page), n)


if __name__ == "__main__":
    unittest.main()
