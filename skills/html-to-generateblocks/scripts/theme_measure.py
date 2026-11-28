#!/usr/bin/env python3
"""Measure theme CSS that reaches converted blocks on a rendered draft page.

    python3 theme_measure.py --html draft.html --url https://example.com/draft-preview/ \
        --targets targets.json --width 1440 --out theme-1440.json

--html is the saved HTML of the rendered draft (for example a logged-in preview
fetched by your publishing route). It is served under --url so relative assets,
fonts and stylesheets load exactly as on the site. --targets comes from
convert.py --targets-out. Measure a build made with --no-revert.
"""
import argparse, json
from pathlib import Path
from playwright.sync_api import sync_playwright

ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
ap.add_argument("--html", required=True)
ap.add_argument("--url", required=True, help="URL to serve the saved HTML under (same origin as the site)")
ap.add_argument("--targets", required=True)
ap.add_argument("--width", type=int, default=1440)
ap.add_argument("--out", required=True)
a = ap.parse_args()

here = Path(__file__).parent
targets = json.loads(Path(a.targets).read_text())
html = Path(a.html).read_text()
cv = ["margin-top", "margin-right", "margin-bottom", "margin-left", "padding-top", "padding-right", "padding-bottom", "padding-left", "color", "background-color", "background-image", "border-top-width", "border-right-width", "border-bottom-width", "border-left-width", "border-top-style", "border-bottom-style", "border-left-style", "border-right-style", "border-top-color", "border-bottom-color", "border-top-left-radius", "border-bottom-right-radius", "box-shadow", "text-decoration-line", "text-decoration-color", "text-decoration-thickness", "text-underline-offset", "font-weight", "font-style", "font-size", "line-height", "letter-spacing", "text-transform", "list-style-type", "list-style-position", "vertical-align", "max-width", "min-height", "position", "opacity", "display", "outline-style", "box-sizing", "text-align", "white-space", "word-break", "overflow-wrap", "text-wrap-mode", "flex-grow", "flex-shrink", "gap", "font-family", "hyphens", "text-indent", "filter", "transform", "z-index", "width", "height", "border-top-right-radius", "border-bottom-left-radius", "object-fit"]
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": a.width, "height": 900})
    pg.route(a.url, lambda r: r.fulfill(status=200, content_type="text/html; charset=utf-8", body=html))
    pg.goto(a.url, wait_until="networkidle", timeout=120000)
    res = pg.evaluate((here / "theme_measure.js").read_text(), [targets, cv])
    b.close()
res["width"] = a.width
Path(a.out).write_text(json.dumps(res))
print("blocks with theme rules:", len({k.split("|")[0] for k in res["rules"]}))
