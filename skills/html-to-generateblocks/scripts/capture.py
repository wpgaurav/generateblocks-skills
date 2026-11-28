#!/usr/bin/env python3
"""Capture a rendered page for convert.py: DOM, matching CSS rules, computed values.

Pages with <details> also need a second capture with --open-details, passed to
convert.py as --open-capture, so [open]-state rules become accordion open states.
Theme modes need one capture per state, e.g. --html-attr data-theme=dark, passed to
convert.py as --state-capture FILE='html[data-theme="dark"]'.

    python3 capture.py --url https://example.com/ --root "main#content" --width 1440 --out capture-1440.json

The page is scrolled to the end first so scroll-triggered reveals settle.
Pass --storage-state (a Playwright storage state file) for pages that need a login.
"""
import argparse, json, time
from pathlib import Path
from playwright.sync_api import sync_playwright

CVPROPS = ["margin-top", "margin-right", "margin-bottom", "margin-left", "padding-top", "padding-right", "padding-bottom", "padding-left", "color", "background-color", "background-image", "border-top-width", "border-right-width", "border-bottom-width", "border-left-width", "border-top-style", "border-bottom-style", "border-left-style", "border-right-style", "border-top-color", "border-bottom-color", "border-top-left-radius", "border-bottom-right-radius", "box-shadow", "text-decoration-line", "text-decoration-color", "text-decoration-thickness", "text-underline-offset", "font-weight", "font-style", "font-size", "line-height", "letter-spacing", "text-transform", "list-style-type", "list-style-position", "vertical-align", "max-width", "min-height", "position", "opacity", "display", "outline-style", "box-sizing", "text-align", "white-space", "word-break", "overflow-wrap", "text-wrap-mode", "flex-grow", "flex-shrink", "gap", "font-family", "hyphens", "text-indent", "filter", "transform", "z-index", "width", "height", "border-top-right-radius", "border-bottom-left-radius", "object-fit"]

ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
ap.add_argument("--url", required=True, help="page URL; with --html, the URL to serve that HTML under")
ap.add_argument("--html", help="saved HTML of the page (e.g. a logged-in draft preview) served under --url")
ap.add_argument("--root", required=True, help="CSS selector of the element to convert")
ap.add_argument("--width", type=int, default=1440)
ap.add_argument("--out", required=True)
ap.add_argument("--storage-state", help="Playwright storage state JSON for logged-in pages")
ap.add_argument("--open-details", action="store_true", help="open every <details> first (for convert.py --open-capture)")
ap.add_argument("--html-attr", action="append", default=[], metavar="NAME=VALUE",
                help="set an attribute on <html> before capturing (empty VALUE removes it), e.g. data-theme=dark")
ap.add_argument("--color-scheme", choices=["light", "dark"], help="emulate prefers-color-scheme")
a = ap.parse_args()

js = (Path(__file__).parent / "extract.js").read_text()
with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": a.width, "height": 900}, storage_state=a.storage_state)
    pg = ctx.new_page()
    if a.color_scheme: pg.emulate_media(color_scheme=a.color_scheme)
    if a.html:
        _body = Path(a.html).read_text()
        pg.route(a.url, lambda r: r.fulfill(status=200, content_type="text/html; charset=utf-8", body=_body))
    pg.goto(a.url, wait_until="networkidle", timeout=120000)
    h = pg.evaluate("document.body.scrollHeight")
    for y in range(0, h + 900, 600):
        pg.evaluate(f"window.scrollTo(0,{y})"); time.sleep(0.08)
    pg.evaluate("window.scrollTo(0,0)"); time.sleep(1.0)
    for _pair in a.html_attr:
        _n, _, _v = _pair.partition("=")
        pg.evaluate("([n, v]) => v === '' ? document.documentElement.removeAttribute(n) : document.documentElement.setAttribute(n, v)", [_n, _v])
    if a.html_attr: time.sleep(0.5)
    if a.open_details:
        pg.evaluate("document.querySelectorAll('details').forEach(d => { d.open = true; })"); time.sleep(0.5)
    data = pg.evaluate(js, [a.root, CVPROPS])
    data["width"] = a.width
    Path(a.out).write_text(json.dumps(data))
    print("nodes", len(data["nodes"]), "matching rules", len(data["rules"]), "keyframes dropped later:", data["keyframes"][:10])
    if data["problems"]: print("problems", data["problems"][:20])
    b.close()
