#!/usr/bin/env python3
"""Pair visible text runs between the source page and a converted draft; report drift.

    python3 posdiff.py --live https://example.com/ --html draft.html \
        --url https://example.com/draft-preview/ --sections hero,features,faq --width 1440

Positions are measured relative to each section (matched by id), so headers and
banners outside the layout do not count. A drift point is where the vertical or
horizontal offset changes, i.e. where a spacing difference starts.
"""
import argparse, time
from pathlib import Path
from playwright.sync_api import sync_playwright

ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
ap.add_argument("--live", required=True, help="source page URL")
ap.add_argument("--html", required=True, help="saved HTML of the rendered draft")
ap.add_argument("--url", required=True, help="URL to serve the draft HTML under")
ap.add_argument("--sections", required=True, help="comma-separated section ids present on both pages")
ap.add_argument("--width", type=int, default=1440)
ap.add_argument("--hide", default="#wpadminbar", help="selectors to hide before measuring")
a = ap.parse_args()
W = a.width
SECTIONS = [s for s in a.sections.split(",") if s]
draft_html = Path(a.html).read_text()
JS = """(secs) => {
  const out = [];
  const seen = {};
  for (const s of secs) {
    const sec = document.getElementById(s); if (!sec) continue;
    const st = sec.getBoundingClientRect();
    const w = document.createTreeWalker(sec, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = w.nextNode())) {
      const t = n.nodeValue.replace(/\\s+/g, ' ').trim();
      if (t.length < 3) continue;
      const el = n.parentElement;
      const cs = getComputedStyle(el);
      if (cs.visibility === 'hidden' || cs.display === 'none') continue;
      const r = document.createRange(); r.selectNodeContents(n);
      const b = r.getBoundingClientRect();
      if (!b.width) continue;
      const key = s + '|' + t.slice(0, 50);
      seen[key] = (seen[key] || 0) + 1;
      let path = [], e = el;
      for (let i = 0; i < 4 && e && e !== sec; i++, e = e.parentElement) path.push(e.tagName.toLowerCase() + (e.className && typeof e.className === 'string' ? '.' + e.className.split(' ').filter(c => !c.startsWith('gb-')).slice(0, 2).join('.') : '') + (e.id ? '#' + e.id : ''));
      out.push({ k: key + '#' + seen[key], x: Math.round(b.x - st.x), y: Math.round(b.y - st.y), w: Math.round(b.width), h: Math.round(b.height),
                 fs: cs.fontSize, lh: cs.lineHeight, fw: cs.fontWeight, ff: cs.fontFamily.split(',')[0], path: path.join(' < ') });
    }
  }
  return out;
}"""

def grab(b, name, url):
    ctx = b.new_context(viewport={"width": W, "height": 900})
    pg = ctx.new_page()
    if name == "copy":
        pg.route(url, lambda r: r.fulfill(status=200, content_type="text/html; charset=utf-8", body=draft_html))
    pg.goto(url, wait_until="networkidle", timeout=120000)
    pg.add_style_tag(content=a.hide + "{display:none!important} html{margin-top:0!important}")
    h = pg.evaluate("document.body.scrollHeight")
    for y in range(0, h + 900, 600): pg.evaluate(f"window.scrollTo(0,{y})"); time.sleep(0.05)
    pg.evaluate("window.scrollTo(0,0)"); time.sleep(1)
    d = pg.evaluate(JS, SECTIONS)
    ctx.close()
    return {x["k"]: x for x in d}

with sync_playwright() as p:
    b = p.chromium.launch()
    live = grab(b, "live", a.live)
    copy = grab(b, "copy", a.url)
    b.close()

only_live = [k for k in live if k not in copy]
only_copy = [k for k in copy if k not in live]
print(f"W={W} paired {len([k for k in live if k in copy])} only_live {len(only_live)} only_copy {len(only_copy)}")
for k in only_live[:12]: print("  missing in copy:", k[:80])
style_diffs = 0
for s in SECTIONS:
    rows = sorted([(live[k], copy[k]) for k in live if k in copy and k.startswith(s + "|")], key=lambda r: (r[0]["y"], r[0]["x"]))
    prev = (0, 0); jumps = []
    for a, c in rows:
        d = (c["y"] - a["y"], c["x"] - a["x"])
        if abs(d[0] - prev[0]) > 2 or abs(d[1] - prev[1]) > 3 or abs(c["w"] - a["w"]) > 4:
            jumps.append((a, c, d))
        prev = d
        for f in ("fs", "lh", "fw", "ff"):
            if a[f] != c[f]:
                style_diffs += 1
                if style_diffs <= 25: print(f"  STYLE {s} {a['k'][len(s)+1:][:40]!r} {f}: {a[f]} -> {c[f]}  [{a['path'][:90]}]")
    print(f"[{s}] {len(rows)} runs, {len(jumps)} drift points")
    for a, c, d in jumps[:10]:
        print(f"   dy={d[0]:+} dx={d[1]:+} w {a['w']}->{c['w']} y={a['y']} {a['k'][len(s)+1:][:45]!r} [{a['path'][:100]}]")
print("style diffs total", style_diffs)
