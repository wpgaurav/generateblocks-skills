#!/usr/bin/env python3
"""Rendered page -> GenerateBlocks V2 markup with per-block local styles.

Input is a capture from capture.py (DOM + every matching CSS rule with its
conditions). The cascade is resolved per element and per condition (base,
@media/@container, :hover/:focus states, ancestor states, pseudo-elements),
then each winning declaration is written to the block that owns the element.
Rules that hit every element go once on the root as `& *`.

Optional inputs refine the result:
  --live-capture  extra captures at other widths (computed values for reverts)
  --theme         theme_measure.py output for a rendered draft, per width
                  (raises declarations that tie with theme rules; reverts
                  theme-only properties whose computed value differs)

See references/rendered-page-conversion.md for the workflow and its limits.
"""
import argparse, html as H, json, re, sys, urllib.request, hashlib
from collections import defaultdict, OrderedDict
from pathlib import Path

ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
ap.add_argument("--capture", required=True, help="capture.py output at the primary (desktop) width")
ap.add_argument("--live-capture", action="append", default=[], help="capture.py output at another width (repeatable)")
ap.add_argument("--theme", action="append", default=[], help="theme_measure.py output (repeatable, one per width)")
ap.add_argument("--scope", type=int, required=True, help="block-ID scope: the real post ID, or a four-digit fallback")
ap.add_argument("--origin", required=True, help="site origin used to make root-relative hrefs absolute, e.g. https://example.com")
ap.add_argument("--root-name", default="page", help="uniqueId section name for blocks outside named sections")
ap.add_argument("--root-tag", default="div", help="tag for the root element (default div; templates usually provide <main>)")
ap.add_argument("--section-name", action="append", default=[], metavar="ID=NAME",
                help="name uniqueIds inside the element with this id (default: a slug of each section/top-level id)")
ap.add_argument("--shortcode", action="append", default=[], metavar="CLASS=TEMPLATE",
                help="replace a rendered widget whose class list contains CLASS with a core/shortcode block; "
                     "{attr} reads the element's attributes, e.g. 'my-form=[my_form id=\"{data-id}\"]'")
ap.add_argument("--state-capture", action="append", default=[], metavar="FILE=SELECTOR",
                help="capture taken in another page state (theme mode etc.); rules that match only there become "
                     "&:is(SELECTOR *) branches, e.g. 'cap-dark.json=html[data-theme=\"dark\"]'")
ap.add_argument("--state-base", help="light/default capture taken the same way as the --state-capture files "
                "(same URL and login state); defaults to --capture")
ap.add_argument("--extra-style", action="append", default=[], metavar="CLASS=DECLS",
                help="deliberate addition for source elements with this class, e.g. 'more-link=margin-top:32px'")
ap.add_argument("--open-capture", help="capture.py --open-details output: [open] rules become accordion open states")
ap.add_argument("--align-full", action="store_true", help="give the root align:full (lifts editor width caps)")
ap.add_argument("--reverts-state", help="JSON file that keeps revert decisions across runs")
ap.add_argument("--no-revert", action="store_true", help="skip theme reverts (use for the measurement build)")
ap.add_argument("--icon-cache", default=".gb-convert-icons", help="folder for fetched mask-icon SVGs")
ap.add_argument("--out", required=True, help="output block markup file")
ap.add_argument("--targets-out", help="write element->selector map for theme_measure.py")
ARGS = ap.parse_args()

CAP = json.loads(Path(ARGS.capture).read_text())
N = CAP["nodes"]
RULES = CAP["rules"]
KEYFRAMES = set(CAP["keyframes"])
SITE = ARGS.origin.rstrip("/")

RT_ALLOWED = {"a", "strong", "em", "b", "i", "br", "span", "sup", "sub", "code"}
RT_TO_SPAN = {"small", "mark", "kbd", "abbr", "time", "s", "u", "del", "ins", "q", "cite", "dfn", "var", "samp", "label", "data", "bdi", "bdo", "wbr"}
TEXT_TAGS = {"p", "span", "div", "h1", "h2", "h3", "h4", "h5", "h6", "a", "button", "figcaption", "li"}
EL_TAGS = {"div", "section", "article", "aside", "header", "footer", "nav", "main", "figure", "a", "ul", "ol", "li", "dl", "dt", "dd"}
SKIP = {"script", "style", "noscript", "template", "link", "meta"}
INLINE_DEFAULT = {"span", "a", "b", "strong", "em", "i", "small", "time", "s", "label", "cite", "code", "mark", "kbd", "abbr", "sup", "sub", "q", "u", "picture", "img", "svg", "button", "input"}
UA = {  # tag -> UA declarations lost when the tag changes
    "small": [("font-size", "smaller")],
    "s": [("text-decoration", "line-through")], "del": [("text-decoration", "line-through")],
    "u": [("text-decoration", "underline")], "ins": [("text-decoration", "underline")],
    "mark": [("background-color", "mark"), ("color", "marktext")],
    "kbd": [("font-family", "monospace")], "samp": [("font-family", "monospace")],
    "cite": [("font-style", "italic")], "dfn": [("font-style", "italic")], "var": [("font-style", "italic")],
    "blockquote": [("margin", "1em 40px")],
    "fieldset": [("margin", "0 2px"), ("padding", "0.35em 0.75em 0.625em"), ("border", "2px groove ThreeDFace")],
    "label": [("cursor", "default")],
    "figure": [], "form": [],
    "input": [("font", "inherit"), ("padding", "1px 2px"), ("border", "2px inset"), ("background-color", "Field"), ("color", "FieldText")],
}
INHERITED = set("""color font font-family font-size font-style font-weight font-variant font-stretch line-height letter-spacing word-spacing
text-align text-indent text-transform white-space visibility cursor list-style list-style-type list-style-position list-style-image
direction quotes -webkit-font-smoothing -moz-osx-font-smoothing text-rendering font-feature-settings font-variation-settings
font-optical-sizing hyphens overflow-wrap word-break tab-size text-wrap text-wrap-style caret-color accent-color color-scheme
text-underline-offset text-underline-position text-decoration-skip-ink text-shadow -webkit-text-size-adjust text-size-adjust
font-kerning font-synthesis paint-order fill stroke""".split())

stats = defaultdict(int)
notes = []

# ---------------------------------------------------------------- icons
ICON_CACHE = Path(ARGS.icon_cache); ICON_CACHE.mkdir(parents=True, exist_ok=True)
SVG_EL = {"svg", "g", "path", "circle", "ellipse", "line", "polyline", "polygon", "rect", "defs", "clippath", "mask", "lineargradient", "radialgradient", "stop", "title", "desc", "text", "tspan"}
SVG_AT = set("aria-hidden aria-label aria-labelledby class clip-path clip-rule color cx cy d fill fill-opacity fill-rule font-family font-size font-style font-weight fx fy gradienttransform gradientunits height id mask offset opacity pathlength points preserveaspectratio r rx ry spreadmethod stop-color stop-opacity stroke stroke-dasharray stroke-dashoffset stroke-linecap stroke-linejoin stroke-miterlimit stroke-opacity stroke-width tabindex text-anchor transform viewbox width x x1 x2 xmlns y y1 y2".split())

def fetch_svg(url):
    f = ICON_CACHE / (hashlib.md5(url.encode()).hexdigest() + ".svg")
    if not f.exists():
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; gb-convert)"})
        f.write_bytes(urllib.request.urlopen(req, timeout=30).read())
    return f.read_text()

def sanitize_svg(src, mask_icon=False):
    from html.parser import HTMLParser
    out = []
    class P(HTMLParser):
        def __init__(s): super().__init__(convert_charrefs=True); s.skip = 0
        def handle_starttag(s, tag, attrs, closed=False):
            t = tag.lower()
            if s.skip or t not in SVG_EL:
                if not closed: s.skip += 1
                return
            keep = []
            style = ""
            for k, v in attrs:
                k = k.lower(); v = v or ""
                if k == "style": style = v; continue
                if k.startswith("data-") or k in SVG_AT:
                    if mask_icon and k in ("fill", "stroke") and v.lower() not in ("none", "currentcolor", "transparent"):
                        v = "currentColor"
                    if "url(" in v and not v.startswith("url(#"): continue
                    keep.append((k, v))
            for decl in style.split(";"):
                if ":" in decl:
                    k, v = [x.strip() for x in decl.split(":", 1)]
                    if k in SVG_AT and "url(" not in v:
                        if mask_icon and k in ("fill", "stroke") and v.lower() not in ("none", "currentcolor"): v = "currentColor"
                        keep.append((k, v))
            if t == "svg":
                names = {k for k, _ in keep}
                if "aria-hidden" not in names: keep.append(("aria-hidden", "true"))
                # without xmlns the editor re-sanitizes the SVG on load (attribute order and
                # case change) and the post opens dirty
                if "xmlns" not in names: keep.insert(0, ("xmlns", "http://www.w3.org/2000/svg"))
                keep = [(k, v) for k, v in keep if k not in ("width", "height")] if mask_icon else keep
            a = "".join(f' {k}="{H.escape(v, quote=True)}"' for k, v in keep)
            out.append(f"<{t}{a}{' /' if closed else ''}>")
        def handle_startendtag(s, tag, attrs): s.handle_starttag(tag, attrs, closed=True)
        def handle_endtag(s, tag):
            t = tag.lower()
            if s.skip:
                s.skip -= 1; return
            if t in SVG_EL: out.append(f"</{t}>")
        def handle_data(s, d):
            if not s.skip and d.strip(): out.append(H.escape(d))
    P().feed(src)
    svg = "".join(out)
    if mask_icon and 'fill="' not in svg.split(">", 1)[0]:
        svg = svg.replace("<svg", '<svg fill="currentColor"', 1)
    return svg

# ---------------------------------------------------------------- tree conversion (skill rules)
_HERE = Path(__file__).resolve().parent
for _cand in (_HERE.parent.parent / "generateblocks-layouts" / "scripts",            # installed sibling skill
              _HERE.parent / "references" / "generateblocks-layouts" / "scripts"):  # standalone bundle copy
    if (_cand / "gb_serialize.py").exists():
        sys.path.insert(0, str(_cand)); break
else:
    raise SystemExit("gb_serialize.py not found: install the generateblocks-layouts skill next to this one")
from gb_serialize import make_unique_id

SCOPE = ARGS.scope

def _slug(s):
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:20].strip("-")
    return s if s and s[0].isalpha() else ("s-" + s if s else "s")

SECTION_NAME = {}
_root_kids = [v for k, v in N[0]["kids"] if k == "e"]
for _i, _n in enumerate(N):
    _id = _n["attrs"].get("id")
    if _id and _i != 0 and (_n["tag"] == "section" or _i in _root_kids):
        SECTION_NAME[_id] = _slug(_id)
for _pair in ARGS.section_name:
    _k, _, _v = _pair.partition("=")
    SECTION_NAME[_k] = _slug(_v)
SHORTCODES = [tuple(p.split("=", 1)) for p in ARGS.shortcode]
SEQ = defaultdict(int)
SEC = [_slug(ARGS.root_name)]

def kids(i): return N[i]["kids"]
def tag(i): return N[i]["tag"]
def attrs(i): return N[i]["attrs"]
def is_icon(i): return bool(N[i].get("mask")) and tag(i) in ("i", "span", "b", "em")
def skip(i):
    t = tag(i); a = attrs(i)
    if t in SKIP: return True
    if "hidden" in a and a.get("role") != "tabpanel": return True
    return False
def ekids(i): return [v for k, v in kids(i) if k == "e" and not skip(v)]
def sig(i): return [x for x in kids(i) if not (x[0] == "t" and not x[1].strip()) and not (x[0] == "e" and skip(x[1]))]

def text_like(i, allow=()):
    for k, v in kids(i):
        if k == "t" or skip(v) or v in allow: continue
        t = tag(v)
        if t == "br": continue
        if is_icon(v) or t in ("svg", "img", "input", "button", "form"): return False
        if t not in RT_ALLOWED and t not in RT_TO_SPAN: return False
        if not text_like(v): return False
    return True

def has_text(i, excl=()):
    for k, v in kids(i):
        if k == "t" and v.strip(): return True
        if k == "e" and v not in excl and not skip(v) and (tag(v) == "br" or has_text(v)): return True
    return False

def edge_icon(i):
    s = sig(i)
    if not s: return None
    cands = [x[1] for x in (s[0], s[-1]) if x[0] == "e" and (is_icon(x[1]) or tag(x[1]) == "svg")]
    if not cands: return None
    v = cands[0]
    others = [x for x in s if x != ["e", v]]
    if any(x[0] == "e" and (is_icon(x[1]) or tag(x[1]) in ("svg", "img")) for x in others): return None
    if not text_like(i, allow=(v,)) or not has_text(i, excl=(v,)): return None
    return v, ("before" if s[0] == ["e", v] else "after")

TARGET = {}   # dom idx -> (block, [relative selector steps])
BLOCKS = []
UA_EXTRA = {}
EXCLUDE = defaultdict(set)
ICON_BOX = []
SHAPE_CONTENTS = []
TABS = []
ACC_ICONS = []    # accordion toggle icons converted from decorative summary spans
OPEN = ".gb-accordion__item-open"
ACC_PLUS = '<svg viewBox="0 0 10 10" aria-hidden="true"><path d="M5 0v10M0 5h10" stroke="currentColor" stroke-width="2" fill="none"></path></svg>'
ACC_MINUS = '<svg viewBox="0 0 10 10" aria-hidden="true"><path d="M0 5h10" stroke="currentColor" stroke-width="2" fill="none"></path></svg>'
BUTTON_RESET = [("font", "inherit"), ("color", "inherit"), ("background", "none"), ("border", "0"), ("border-radius", "0"),
                ("margin", "0"), ("padding", "0"), ("text-align", "left"), ("width", "100%"), ("display", "block"),
                ("letter-spacing", "inherit"), ("text-transform", "inherit")]
MASK_PROPS = {"background", "background-color", "background-image", "mask", "mask-image", "-webkit-mask", "-webkit-mask-image",
              "mask-size", "-webkit-mask-size", "mask-position", "-webkit-mask-position", "mask-repeat", "-webkit-mask-repeat"}
DROP_ATTRS = {"class", "style", "hidden", "data-ready"}

def mk(btype, dom=None, **kw):
    SEQ[SEC[-1]] += 1
    b = {"type": btype, "uid": make_unique_id(SEC[-1], SCOPE, SEQ[SEC[-1]]), "styles": OrderedDict(), **kw}
    b["_dom"] = dom
    BLOCKS.append(b)
    return b

def absu(u):
    return SITE + u if isinstance(u, str) and u.startswith("/") and not u.startswith("//") else u

def a_attrs(v):
    at = ""
    for an in ("href", "target", "rel", "download", "title"):
        if an in attrs(v): at += f' {an}="{H.escape(absu(attrs(v)[an]) if an == "href" else attrs(v)[an], quote=True)}"'
    return at

def ser_inline(i, prefix, block, excl=()):
    parts = []; counts = defaultdict(int)
    for k, v in kids(i):
        if k == "t": parts.append(H.escape(v, quote=False)); continue
        if skip(v) or v in excl: continue
        t = tag(v)
        if t == "br": parts.append("<br>"); continue
        ot = t if t in RT_ALLOWED else "span"
        counts[ot] += 1
        step = f"{ot}:nth-of-type({counts[ot]})"
        TARGET[v] = (block, prefix + [step])
        if t in RT_TO_SPAN and UA.get(t): UA_EXTRA[v] = UA[t]
        parts.append(f"<{ot}{a_attrs(v) if ot == 'a' else ''}>{ser_inline(v, prefix + [step], block)}</{ot}>")
    return "".join(parts)

def clean_inline(s): return re.sub(r"\s+", " ", s).strip()

def html_attrs(i, drop=()):
    res = OrderedDict()
    for k, v in attrs(i).items():
        if k in DROP_ATTRS or k in drop or k.startswith("on"): continue
        if v == "" and k not in ("alt",): continue
        res[k] = absu(v) if k == "href" else v
    return res

def icon_svg(v):
    if tag(v) == "svg": return sanitize_svg(N[v]["svg"]), False
    m = re.search(r'url\("?([^")]+)"?\)', N[v]["mask"])
    return sanitize_svg(fetch_svg(m.group(1)), mask_icon=True), True

def retag_ua(i, t, ot):
    if ot == t: return
    ua = list(UA.get(t, []))
    if t in INLINE_DEFAULT and ot == "div": ua.append(("display", "inline"))
    if ua: UA_EXTRA[i] = ua
    stats[f"retag {t}->{ot}"] += 1

def text_block(i, ot, icon=None, drop=()):
    b = mk("text", i, tag=ot)
    TARGET[i] = (b, [])
    ha = html_attrs(i, drop)
    if ha: b["attrs"] = ha
    if icon:
        v, loc = icon
        svg, is_mask = icon_svg(v)
        b["icon"] = svg; b["iconLocation"] = loc
        b["content"] = clean_inline(ser_inline(i, ["__TEXT__"], b, excl=(v,)))
        if is_mask:
            TARGET[v] = (b, ["__ICON__"]); EXCLUDE[v] |= MASK_PROPS; ICON_BOX.append((b, "text"))
        else:
            TARGET[v] = (b, ["__ICONSVG__"]); SHAPE_CONTENTS.append((b, "text"))
        stats["text+icon"] += 1
    else:
        b["content"] = clean_inline(ser_inline(i, [], b))
    return b

def leaf_tag(t):
    if t in TEXT_TAGS and t != "a": return t
    if t in INLINE_DEFAULT or t in RT_TO_SPAN or t in RT_ALLOWED: return "span"
    return "div"

def flexish(i): return any(x in N[i].get("display", "block") for x in ("flex", "grid"))

def inline_run_block(run):
    tb = mk("text", None, tag="span")
    parts = []; counts = defaultdict(int)
    for k, v in run:
        if k == "t": parts.append(H.escape(v, quote=False)); continue
        tt = tag(v)
        if tt == "br": parts.append("<br>"); continue
        o2 = tt if tt in RT_ALLOWED else "span"
        counts[o2] += 1
        step = f"{o2}:nth-of-type({counts[o2]})"
        TARGET[v] = (tb, [step])
        if tt in RT_TO_SPAN and UA.get(tt): UA_EXTRA[v] = UA[tt]
        parts.append(f"<{o2}{a_attrs(v) if o2 == 'a' else ''}>{ser_inline(v, [step], tb)}</{o2}>")
    tb["content"] = clean_inline("".join(parts))
    return tb if tb["content"] else None

def container_children(i, parent):
    fx = flexish(i)
    children = []; run = []
    def flush():
        nonlocal run
        if run and any((k == "t" and v.strip()) or (k == "e" and (has_text(v) or tag(v) == "br")) for k, v in run):
            tb = inline_run_block(run)
            if tb: children.append(tb); stats["wrapped_inline_run"] += 1
        run = []
    for k, v in kids(i):
        if k == "t":
            if fx:
                if v.strip():
                    children.append(mk("text", None, tag="span", content=clean_inline(H.escape(v, quote=False))))
                    stats["wrapped_text_node"] += 1
            else: run.append((k, v))
            continue
        if skip(v): continue
        inlineish = (tag(v) in RT_ALLOWED or tag(v) in RT_TO_SPAN) and text_like(v) and not is_icon(v)
        if inlineish and not fx and N[v].get("display", "inline").startswith("inline"):
            run.append((k, v)); continue
        flush()
        children.extend(conv(v, parent))
    flush()
    return children

# ---- form internals: addressed from the wrapper block by class/structural selectors
def form_targets(form_i, wrapper):
    nodes = []
    def walk(x):
        nodes.append(x)
        for v in ekids(x): walk(v)
    walk(form_i)
    clsc = defaultdict(int)
    for x in nodes:
        for c in (attrs(x).get("class") or "").split(): clsc[c] += 1
    sels = {}
    def sel_of(x):
        if x in sels: return sels[x]
        cls = [c for c in (attrs(x).get("class") or "").split() if clsc[c] == 1 and not re.search(r"\d{3,}", c)]
        if x == form_i: s = "form"
        elif cls: s = "." + cls[0]
        else:
            par = next(p for p in nodes if x in ekids(p))
            sib = [y for y in ekids(par) if tag(y) == tag(x)]
            s = sel_of(par) + " > " + tag(x) + (f":nth-of-type({sib.index(x) + 1})" if len(sib) > 1 else "")
        sels[x] = s
        return s
    for x in nodes:
        TARGET[x] = (wrapper, ["__FORM__" + sel_of(x)])

def tabs_parts(i):
    ek = ekids(i)
    tl = [v for v in ek if attrs(v).get("role") == "tablist"]
    st = [v for v in ek if any(attrs(x).get("role") == "tabpanel" for x in ekids(v))]
    return (tl[0], st[0]) if tl and st else None

TAB_STATE_ATTRS = {"aria-selected", "aria-controls", "aria-labelledby", "tabindex", "data-brief-tab", "type"}

def details_list(i):
    ek = ekids(i)
    return bool(ek) and all(tag(v) == "details" for v in ek)

def build_acc_item(d):
    it = mk("accordion-item", d, tag="div")
    if "open" in attrs(d): it["openByDefault"] = True
    ha = html_attrs(d, {"open"})
    if ha: it["attrs"] = ha
    TARGET[d] = (it, [])
    summ = next((v for v in ekids(d) if tag(v) == "summary"), None)
    children = []
    if summ is not None:
        tg = mk("accordion-toggle", summ, tag="button")
        ha = html_attrs(summ)
        ha.setdefault("id", f"gb-accordion-toggle-{tg['uid']}")   # the editor adds this id on load
        tg["attrs"] = ha
        TARGET[summ] = (tg, [])
        UA_EXTRA[summ] = BUTTON_RESET
        icon_dom = next((v for v in ekids(summ) if tag(v) in ("span", "i", "b") and not has_text(v) and not ekids(v)), None)
        out, run = [], []
        def flush():
            nonlocal run
            if run and any((k == "t" and v.strip()) or (k == "e" and has_text(v)) for k, v in run):
                tb = inline_run_block(run)
                if tb: out.append(tb)
            run = []
        for k, v in kids(summ):
            if k == "e" and v == icon_dom:
                flush()
                ic = mk("accordion-toggle-icon", v, tag="span", openIcon=ACC_PLUS, closeIcon=ACC_MINUS)
                TARGET[v] = (ic, [])
                UA_EXTRA[v] = [("display", "inline-flex"), ("align-items", "center"), ("justify-content", "center")]
                ACC_ICONS.append(ic); out.append(ic); continue
            if k == "e" and skip(v): continue
            if k == "e" and not (text_like(v) and (tag(v) in RT_ALLOWED or tag(v) in RT_TO_SPAN)):
                flush(); out.extend(conv(v, tg)); continue
            run.append((k, v))
        flush()
        tg["children"] = out
        children.append(tg)
    content = mk("accordion-content", None, tag="div")   # unstyled: the plugin clips it with max-height
    content["attrs"] = OrderedDict([("id", f"gb-accordion-content-{content['uid']}")])  # added by the editor on load
    content["children"] = [c for v in ekids(d) if v != summ for c in conv(v, content)]
    children.append(content)
    it["children"] = children
    stats["accordion items"] += 1
    return it

def build_accordion(i, items):
    acc_tag = tag(i) if i is not None and tag(i) in ("div", "section", "aside", "nav", "ul", "ol", "li") else "div"
    acc = mk("accordion", i, tag=acc_tag)
    ha = html_attrs(i) if i is not None else OrderedDict()
    ha["data-accordion-multiple-open"] = True   # <details> open independently; Pro's "Keep multiple items open"
    acc["attrs"] = ha
    if i is not None:
        TARGET[i] = (acc, [])
    acc["children"] = [build_acc_item(d) for d in items]
    return acc

def build_tabs(i, tl, st):
    buttons = [v for v in ekids(tl) if attrs(v).get("role") == "tab"]
    panels = [v for v in ekids(st) if attrs(v).get("role") == "tabpanel"]
    if len(buttons) != len(panels): return None
    sel = next((j for j, v in enumerate(buttons) if attrs(v).get("aria-selected") == "true"), 0)
    tb = mk("tabs", i, tag="div")
    TARGET[i] = (tb, [])
    tb["attrs"] = OrderedDict(html_attrs(i)); tb["attrs"]["data-opened-tab"] = str(sel + 1)
    kids_out = []
    for v in ekids(i):
        if v == tl:
            m = mk("tabs-menu", v, tag="div"); m["attrs"] = OrderedDict(html_attrs(v)); m["attrs"]["role"] = "tablist"
            TARGET[v] = (m, []); m["children"] = []
            for j, btn in enumerate(buttons):
                mi = mk("tab-menu-item", btn, tag="button")
                ha = html_attrs(btn, TAB_STATE_ATTRS); ha["role"] = "tab"; mi["attrs"] = ha
                if j == sel: mi["tabItemOpen"] = True
                TARGET[btn] = (mi, [])
                mi["children"] = container_children(btn, mi)
                m["children"].append(mi)
            kids_out.append(m)
        elif v == st:
            ti = mk("tab-items", v, tag="div")
            ha = html_attrs(v)
            if ha: ti["attrs"] = ha
            TARGET[v] = (ti, []); ti["children"] = []
            for x in ekids(v):
                if x in panels:
                    j = panels.index(x)
                    it = mk("tab-item", x, tag="div")
                    ha = html_attrs(x, TAB_STATE_ATTRS | {"hidden"}); ha["role"] = "tabpanel"; it["attrs"] = ha
                    if j == sel: it["tabItemOpen"] = True
                    TARGET[x] = (it, [])
                    it["children"] = container_children(x, it)
                    ti["children"].append(it)
                else:
                    ti["children"].extend(conv(x, ti))
            kids_out.append(ti)
        else:
            kids_out.extend(conv(v, tb))
    tb["children"] = kids_out
    TABS.append((buttons, panels, sel))
    stats["tabs"] += 1
    return tb

def conv(i, parent=None):
    if skip(i): return []
    a = attrs(i)
    pushed = False
    if a.get("id") in SECTION_NAME:
        SEC.append(SECTION_NAME[a["id"]]); pushed = True
    try:
        return _conv(i, parent)
    finally:
        if pushed: SEC.pop()

def _conv(i, parent):
    t = tag(i); a = attrs(i); n = N[i]
    if t == "br": return []
    for _cls, _tpl in SHORTCODES:
        if _cls in (a.get("class") or "").split():
            text = re.sub(r"\{([\w-]+)\}", lambda m: a.get(m.group(1), ""), _tpl)
            sc = mk("shortcode", i, text=text)
            form_targets(i, parent)
            stats["shortcode widgets"] += 1
            return [sc]
    if t == "img":
        b = mk("media", i, tag="img")
        ha = OrderedDict()
        for k in ("src", "alt", "srcset", "sizes", "width", "height", "loading", "decoding", "fetchpriority", "id", "title"):
            if k in a: ha[k] = a[k]
        ha.setdefault("alt", "")
        b["attrs"] = ha
        TARGET[i] = (b, []); stats["img"] += 1
        return [b]
    if t == "svg":
        b = mk("shape", i, html=sanitize_svg(n["svg"]))
        TARGET[i] = (b, ["svg"]); SHAPE_CONTENTS.append((b, "shape")); stats["svg"] += 1
        return [b]
    if is_icon(i):
        try: svg, _ = icon_svg(i)
        except Exception as e:
            notes.append(f"icon fetch failed: {e}"); return []
        b = mk("shape", i, html=svg)
        ha = html_attrs(i)
        if ha: b["attrs"] = ha
        TARGET[i] = (b, []); EXCLUDE[i] |= MASK_PROPS; ICON_BOX.append((b, "shape")); stats["icon"] += 1
        return [b]
    if t == "a":
        el = mk("element", i, tag="a")
        TARGET[i] = (el, [])
        ha = html_attrs(i)
        if ha: el["attrs"] = ha
        if text_like(i) and not flexish(i):
            sp = mk("text", None, tag="span")
            sp["content"] = clean_inline(ser_inline(i, [], sp))
            el["children"] = [sp] if sp["content"] else []
            stats["link a+span"] += 1
        else:
            el["children"] = container_children(i, el)
            stats["link a+children"] += 1
        return [el]
    if t not in ("ul", "ol", "dl"):
        if text_like(i) and (has_text(i) or t in TEXT_TAGS or t in RT_ALLOWED or t in RT_TO_SPAN):
            if not (t in EL_TAGS and t not in TEXT_TAGS and has_text(i)):
                ot = leaf_tag(t)
                b = text_block(i, ot)
                retag_ua(i, t, ot)
                if t == "blockquote": UA_EXTRA[i] = UA["blockquote"]
                return [b]
        ic = None if (t in EL_TAGS) else edge_icon(i)
        if ic and (t in TEXT_TAGS or t in INLINE_DEFAULT or t in RT_TO_SPAN):
            ot = leaf_tag(t)
            b = text_block(i, ot, icon=ic)
            retag_ua(i, t, ot)
            return [b]
    if t == "button":
        b = text_block(i, "button", icon=edge_icon(i))
        stats["button"] += 1
        return [b]
    if t == "details":
        return [build_accordion(None, [i])]
    if details_list(i):
        return [build_accordion(i, ekids(i))]
    tp = tabs_parts(i)
    if tp:
        tb = build_tabs(i, *tp)
        if tb: return [tb]
    ot = t if t in EL_TAGS else "div"
    b = mk("element", i, tag=ot)
    TARGET[i] = (b, [])
    ha = html_attrs(i)
    if ha: b["attrs"] = ha
    retag_ua(i, t, ot)
    if t == "blockquote": UA_EXTRA[i] = UA["blockquote"]
    ch = container_children(i, b)
    if ch: b["children"] = ch
    return [b]

root_dom = 0
ROOT = conv(root_dom)[0]
ROOT["tag"] = ARGS.root_tag
ROOT.setdefault("attrs", OrderedDict()).pop("tabindex", None)
ROOT_SEL = "#" + ROOT["attrs"]["id"] if ROOT["attrs"].get("id") else None

# ---------------------------------------------------------------- cascade
DYN_STATES = (":hover", ":focus-visible", ":focus-within", ":focus", ":active", ":target")

def norm_states(s):
    toks = re.findall(r":[a-z-]+", s)
    return tuple(sorted(set(toks)))

class Entry:
    __slots__ = ("media", "cont", "self", "wit", "pe", "spec", "order", "imp_layer", "decls", "src")

entries = defaultdict(list)  # (target_dom, pe) -> [Entry]

def add_entry(tgt, pe, media, cont, selfst, wit, spec, order, layer, decls, src):
    e = Entry(); e.media = media; e.cont = cont; e.self = selfst; e.wit = wit; e.pe = pe
    e.spec = tuple(spec); e.order = order; e.imp_layer = layer; e.decls = decls; e.src = src
    entries[(tgt, pe)].append(e)

for r in RULES:
    for tgt, wits in r["hits"]:
        if tgt not in TARGET and tgt != root_dom: continue
        wit = tuple(sorted((w, norm_states(s)) for w, s in wits))
        if any(w not in TARGET for w, _ in wit): continue
        add_entry(tgt, r["pe"], r["media"], r["container"], norm_states(r["self"]), wit, r["spec"], r["o"], r["layer"], r["decls"], r["sel"])
    if r["outer"]:
        inh = [d for d in r["decls"] if d[0].startswith("--") or d[0] in INHERITED]
        if inh and not r["pe"] and not r["self"]:
            add_entry(root_dom, "", r["media"], r["container"], (), (), (-1, 0, 0), r["o"], r["layer"], inh, "outer:" + r["sel"])

# [open]-state rules from a capture taken with every <details> opened
if ARGS.open_capture:
    _OC = json.loads(Path(ARGS.open_capture).read_text())
    if len(_OC["nodes"]) != len(N):
        notes.append("open capture has a different node count; open states skipped")
    else:
        _closed = defaultdict(set)
        for r in RULES: _closed[(r["o"], r["sel"])] |= {t for t, _ in r["hits"]}
        _par = {}
        for _i, _n in enumerate(N):
            for _k, _v in _n["kids"]:
                if _k == "e": _par[_v] = _i
        def _details_of(t):
            while t is not None:
                if tag(t) == "details": return t
                t = _par.get(t)
            return None
        for r in _OC["rules"]:
            for tgt, wits in r["hits"]:
                if tgt in _closed.get((r["o"], r["sel"]), ()) or tgt not in TARGET: continue
                d = _details_of(tgt)
                if d is None or d not in TARGET: continue
                wit = tuple(sorted((w, norm_states(s)) for w, s in wits))
                if tgt == d:
                    add_entry(tgt, r["pe"], r["media"], r["container"], tuple(sorted(set(norm_states(r["self"])) | {OPEN})), wit,
                              r["spec"], r["o"], r["layer"], r["decls"], "open:" + r["sel"])
                else:
                    add_entry(tgt, r["pe"], r["media"], r["container"], norm_states(r["self"]), tuple(sorted(set(wit) | {(d, (OPEN,))})),
                              r["spec"], r["o"], r["layer"], r["decls"], "open:" + r["sel"])
                stats["open-state rule hits"] += 1

# rules that match only in another page state (theme mode): &:is(<outer> *) branches
def _split_top(sel):
    out, depth, cur = [], 0, ""
    for ch in sel:
        if ch in "([": depth += 1
        if ch in ")]": depth -= 1
        if ch == "," and depth == 0: out.append(cur.strip()); cur = ""; continue
        cur += ch
    return out + ([cur.strip()] if cur.strip() else [])
_base_hits = defaultdict(set)
_state_base = json.loads(Path(ARGS.state_base).read_text())["rules"] if ARGS.state_base else RULES
for r in _state_base: _base_hits[(r["o"], r["sel"])] |= {t for t, _ in r["hits"]}
for _spec in ARGS.state_capture:
    _file, _, _outer = _spec.partition("=")
    _SC = json.loads(Path(_file).read_text())
    if len(_SC["nodes"]) != len(N):
        notes.append(f"state capture {_file} has a different node count; skipped"); continue
    _token = ":is(" + ", ".join(p + " *" for p in _split_top(_outer)) + ")"
    for r in _SC["rules"]:
        for tgt, wits in r["hits"]:
            if tgt in _base_hits.get((r["o"], r["sel"]), ()) or (tgt not in TARGET and tgt != root_dom): continue
            wit = tuple(sorted((w, norm_states(s)) for w, s in wits))
            if any(w not in TARGET for w, _ in wit): continue
            add_entry(tgt, r["pe"], r["media"], r["container"], tuple(sorted(set(norm_states(r["self"])) | {_token})), wit,
                      r["spec"], r["o"], r["layer"], r["decls"], "state:" + r["sel"])
            stats["state-capture rule hits"] += 1

# deliberate additions (--extra-style): above source rules, below inline styles
for _spec in ARGS.extra_style:
    _cls, _, _decls = _spec.partition("=")
    _parsed = [[d.split(":", 1)[0].strip(), d.split(":", 1)[1].strip(), False] for d in _decls.split(";") if ":" in d]
    for i, n in enumerate(N):
        if _cls in (n["attrs"].get("class") or "").split() and i in TARGET:
            add_entry(i, "", "", "", (), (), (98, 0, 0), 10**7 - 1, False, _parsed, "extra-style")
            stats["extra-style targets"] += 1

# inline style attributes
for i, n in enumerate(N):
    if n.get("inline") and (i in TARGET or i == root_dom):
        add_entry(i, "", "", "", (), (), (99, 0, 0), 10**7 + i, False, n["inline"], "style-attr")
# UA compensation + inherited context
for i, ua in UA_EXTRA.items():
    if ua: add_entry(i, "", "", "", (), (), (-5, 0, 0), -1, False, [[p, v, False] for p, v in ua], "ua")
def _sides(pre, post=""):
    return {f"{pre}-{s}{post}" for s in ("top", "right", "bottom", "left")}
LOG_I = lambda p, post="": {f"{p}-inline{post}", f"{p}-inline-start{post}", f"{p}-inline-end{post}"}
LOG_B = lambda p, post="": {f"{p}-block{post}", f"{p}-block-start{post}", f"{p}-block-end{post}"}
SH = {}
for p in ("margin", "padding", "scroll-margin", "scroll-padding"):
    SH[p] = _sides(p) | LOG_I(p) | LOG_B(p)
    SH[p + "-inline"] = {f"{p}-left", f"{p}-right", f"{p}-inline-start", f"{p}-inline-end"}
    SH[p + "-block"] = {f"{p}-top", f"{p}-bottom", f"{p}-block-start", f"{p}-block-end"}
SH["inset"] = {"top", "right", "bottom", "left"} | LOG_I("inset") | LOG_B("inset")
SH["inset-inline"] = {"left", "right", "inset-inline-start", "inset-inline-end"}
SH["inset-block"] = {"top", "bottom", "inset-block-start", "inset-block-end"}
_bparts = ("-width", "-style", "-color")
SH["border"] = {"border-width", "border-style", "border-color", "border-image", "border-image-source", "border-image-slice",
                "border-image-width", "border-image-outset", "border-image-repeat"}
for side in ("top", "right", "bottom", "left", "inline", "block", "inline-start", "inline-end", "block-start", "block-end"):
    SH["border"] |= {f"border-{side}"} | {f"border-{side}{x}" for x in _bparts}
    SH[f"border-{side}"] = {f"border-{side}{x}" for x in _bparts}
for x in _bparts:
    SH[f"border{x}"] = {f"border-{s}{x}" for s in ("top", "right", "bottom", "left", "inline-start", "inline-end", "block-start", "block-end")} | {f"border-inline{x}", f"border-block{x}"}
SH["border-inline"] |= {f"border-{s}{x}" for s in ("left", "right") for x in _bparts} | {"border-left", "border-right"}
SH["border-block"] |= {f"border-{s}{x}" for s in ("top", "bottom") for x in _bparts} | {"border-top", "border-bottom"}
SH["border-radius"] = {f"border-{a}-{b}-radius" for a in ("top", "bottom") for b in ("left", "right")} | {f"border-{a}-{b}-radius" for a in ("start", "end") for b in ("start", "end")}
SH["background"] = {"background-color", "background-image", "background-position", "background-position-x", "background-position-y", "background-size",
                    "background-repeat", "background-attachment", "background-origin", "background-clip"}
SH["background-position"] = {"background-position-x", "background-position-y"}
SH["font"] = {"font-style", "font-variant", "font-weight", "font-stretch", "font-size", "line-height", "font-family", "font-variant-caps", "font-variant-numeric", "font-variant-ligatures", "font-variant-east-asian", "font-variant-position", "font-size-adjust", "font-kerning", "font-optical-sizing"}
SH["flex"] = {"flex-grow", "flex-shrink", "flex-basis"}
SH["flex-flow"] = {"flex-direction", "flex-wrap"}
SH["grid"] = {"grid-template-rows", "grid-template-columns", "grid-template-areas", "grid-auto-rows", "grid-auto-columns", "grid-auto-flow", "grid-template"}
SH["grid-template"] = {"grid-template-rows", "grid-template-columns", "grid-template-areas"}
SH["grid-area"] = {"grid-row-start", "grid-row-end", "grid-column-start", "grid-column-end", "grid-row", "grid-column"}
SH["grid-row"] = {"grid-row-start", "grid-row-end"}; SH["grid-column"] = {"grid-column-start", "grid-column-end"}
SH["gap"] = {"row-gap", "column-gap", "grid-row-gap", "grid-column-gap"}; SH["grid-gap"] = SH["gap"]
SH["place-items"] = {"align-items", "justify-items"}; SH["place-content"] = {"align-content", "justify-content"}; SH["place-self"] = {"align-self", "justify-self"}
SH["outline"] = {"outline-color", "outline-style", "outline-width"}
SH["overflow"] = {"overflow-x", "overflow-y", "overflow-inline", "overflow-block"}
SH["overscroll-behavior"] = {"overscroll-behavior-x", "overscroll-behavior-y"}
SH["list-style"] = {"list-style-type", "list-style-position", "list-style-image"}
SH["text-decoration"] = {"text-decoration-line", "text-decoration-style", "text-decoration-color", "text-decoration-thickness"}
SH["transition"] = {"transition-property", "transition-duration", "transition-timing-function", "transition-delay", "transition-behavior"}
SH["columns"] = {"column-width", "column-count"}
SH["column-rule"] = {"column-rule-width", "column-rule-style", "column-rule-color"}
SH["mask"] = {"mask-image", "mask-mode", "mask-position", "mask-size", "mask-repeat", "mask-origin", "mask-clip", "mask-composite"}
SH["-webkit-mask"] = {"-webkit-mask-image", "-webkit-mask-position", "-webkit-mask-size", "-webkit-mask-repeat", "-webkit-mask-origin", "-webkit-mask-clip"} | SH["mask"]
SH["container"] = {"container-name", "container-type"}
SH["contain-intrinsic-size"] = {"contain-intrinsic-width", "contain-intrinsic-height"}
SH["-webkit-text-stroke"] = {"-webkit-text-stroke-width", "-webkit-text-stroke-color"}
SH["text-wrap"] = {"text-wrap-mode", "text-wrap-style"}
SH["white-space"] = {"white-space-collapse", "text-wrap-mode"}
def covers(S, L):
    return L in SH.get(S, ())

# theme bleed: revert properties a theme rule sets and whose computed value differs from live
REVERTED = defaultdict(set)
_LIVE = {CAP.get("width"): CAP}
for _f in ARGS.live_capture:
    _c = json.loads(Path(_f).read_text()); _LIVE[_c.get("width")] = _c
THEMES = [json.loads(Path(_f).read_text()) for _f in ARGS.theme]
for tb in THEMES:
    if tb.get("width") not in _LIVE: notes.append(f"no live capture at width {tb.get('width')}; reverts skipped there"); continue
    lv = _LIVE[tb["width"]]["nodes"]
    if len(lv) != len(N): notes.append(f"capture at {tb['width']}px has a different node count; reverts skipped there"); continue
    for sidx, cvc in tb["cv"].items():
        i = int(sidx)
        if i not in TARGET and i != root_dom: continue
        cvl = lv[i].get("cv") or {}
        touched = set(tb["rules"].get(f"{i}||", []))
        for p, vc in cvc.items():
            vl = cvl.get(p)
            if vl is None or vl == vc: continue
            if p.startswith("::"):
                pe, prop = p[:8], p[8:]
                if prop == "content" and vl in ("none", "normal") and set(tb["rules"].get(f"{i}||{pe}", [])):
                    REVERTED[(i, pe)].add("content")
                continue
            if p in touched or any(covers(S, p) for S in touched):
                REVERTED[(i, "")].add(p)
LOGICAL = {}
for base in ("margin", "padding", "scroll-margin", "scroll-padding"):
    LOGICAL.update({f"{base}-block-start": f"{base}-top", f"{base}-block-end": f"{base}-bottom",
                    f"{base}-inline-start": f"{base}-left", f"{base}-inline-end": f"{base}-right"})
LOGICAL.update({"inset-block-start": "top", "inset-block-end": "bottom", "inset-inline-start": "left", "inset-inline-end": "right",
                "border-start-start-radius": "border-top-left-radius", "border-start-end-radius": "border-top-right-radius",
                "border-end-start-radius": "border-bottom-left-radius", "border-end-end-radius": "border-bottom-right-radius"})
for side, phys in (("block-start", "top"), ("block-end", "bottom"), ("inline-start", "left"), ("inline-end", "right")):
    for x in ("", "-width", "-style", "-color"):
        LOGICAL[f"border-{side}{x}"] = f"border-{phys}{x}"
def physical(p, depth=0):
    out = {LOGICAL.get(p, p)}
    for c in SH.get(p, ()):
        if depth < 3: out |= physical(c, depth + 1)
    return out
def covers2(S, L):
    if covers(S, L): return True
    if S.startswith("--") or L.startswith("--"): return False
    pS, pL = physical(S), physical(L)
    return pL <= pS and (len(pS) > len(pL) or LOGICAL.get(S) == L or LOGICAL.get(L) == S)
declared_phys = defaultdict(set)
for (i, pe), es in entries.items():
    for e in es:
        if e.media or e.cont or e.self or e.wit or e.spec[0] < 0: continue   # base declarations only
        for p, _, _ in e.decls: declared_phys[(i, pe)] |= physical(p)
for (i, pe), props in list(REVERTED.items()):
    keep = {p for p in props if not (physical(p) & declared_phys[(i, pe)])}
    stats["revert skipped (declared logical/shorthand)"] += len(props) - len(keep)
    REVERTED[(i, pe)] = keep
_sticky_f = Path(ARGS.reverts_state) if ARGS.reverts_state else None
_sticky = json.loads(_sticky_f.read_text()) if _sticky_f and _sticky_f.exists() else {}
if not ARGS.no_revert:
    for (i, pe), props in REVERTED.items():
        _sticky.setdefault(f"{i}|{pe}", [])
        _sticky[f"{i}|{pe}"] = sorted(set(_sticky[f"{i}|{pe}"]) | props)
    if _sticky_f: _sticky_f.write_text(json.dumps(_sticky))
    REVERTED = defaultdict(set, {(int(k.split("|")[0]), k.split("|")[1]): set(v) for k, v in _sticky.items()})
    for (i, pe), props in list(REVERTED.items()):
        REVERTED[(i, pe)] = {p for p in props if not (physical(p) & declared_phys[(i, pe)])}
else:
    REVERTED = defaultdict(set)
for (i, pe), props in REVERTED.items():
    if not props: continue
    add_entry(i, pe, "", "", (), (), (-6, 0, 0), -3, False, [[p, "revert", False] for p in sorted(props)], "theme-revert")
stats["theme reverts"] = sum(len(v) for v in REVERTED.values())
pc = CAP["parentComputed"]
# typography only: a computed colour would freeze one theme mode
ctx = [[p, pc[p], False] for p in ("font-family", "font-size", "line-height", "font-weight", "letter-spacing") if pc.get(p)]
add_entry(root_dom, "", "", "", (), (), (-9, 0, 0), -2, False, ctx, "parent-computed")

def cond_key(e): return (e.media, e.cont, e.self, e.wit)
def subset(a, b):
    return (a[0] in ("", b[0])) and (a[1] in ("", b[1])) and set(a[2]) <= set(b[2]) and set(a[3]) <= set(b[3])
def rank(k):
    st = (1 if k[2] else 0) + (2 if k[3] else 0)
    return (st, 1 if (k[0] or k[1]) else 0)
def prio(e, imp):
    # important beats normal; for normal unlayered beats layered (reverse for important)
    lay = (0 if e.imp_layer else 1) if not imp else (1 if e.imp_layer else 0)
    return (1 if imp else 0, lay, e.spec, e.order)

def bad_value(p, v):
    lv = v.lower()
    if any(x in lv for x in ("javascript:", "vbscript:", "expression(")): return "unsafe"
    if any(x in v for x in ("{", "}")): return "unsafe-char"
    return None

BOOST = set()

ANIM = {"animation", "animation-name"}
emits = []   # (target_dom, pe, key, prop, val, imp)
dropped = defaultdict(int)

for (tgt, pe), es in entries.items():
    keys = sorted({cond_key(e) for e in es}, key=lambda k: (rank(k), len(k[2]) + len(k[3]), repr(k)))
    props = OrderedDict()
    for e in es:
        for p, v, imp in e.decls: props.setdefault(p, None)
    emitted = {}  # (key, prop) -> value
    eprio = {}
    for k in keys:
        cands = [e for e in es if subset(cond_key(e), k)]
        own = list(dict.fromkeys(p for e in es if cond_key(e) == k for p, _, _ in e.decls))
        for p in own:
            best = None
            for e in cands:
                for pp, v, imp in e.decls:
                    if pp != p: continue
                    pr = prio(e, imp)
                    if best is None or pr >= best[0]: best = (pr, v, imp, cond_key(e))
            if best is None: continue
            # effective value my output would give at k without emitting here
            eff = None; effr = None
            for (k2, p2), val in emitted.items():
                if p2 == p and k2 != k and subset(k2, k):
                    if effr is None or rank(k2) >= effr: eff, effr = val, rank(k2)
            if best[3] == k or eff != (best[1], best[2]):
                if eff is None and best[3] != k and not any(subset(k2, k) and p2 == p for (k2, p2) in emitted):
                    pass
                emitted[(k, p)] = (best[1], best[2])
                eprio[(k, p)] = best[0]
    # shorthand / longhand interplay at the same condition
    for (k, L) in list(emitted):
        for (k2, S) in list(emitted):
            if k2 != k or S == L or not covers2(S, L) or (k, L) not in emitted: continue
            if eprio[(k, L)] > eprio[(k, S)]:
                BOOST.add((tgt, pe, L)); stats["longhand boosted"] += 1
            else:
                emitted.pop((k, L), None); stats["longhand dropped (shorthand wins)"] += 1
    for (k, p), (v, imp) in emitted.items():
        if p in EXCLUDE.get(tgt, ()): dropped["icon-mask/bg"] += 1; continue
        if tgt in EXCLUDE and p.startswith("--") and "url(" in v: dropped["icon url var"] += 1; continue
        if p in ANIM or p.startswith("animation"):
            dropped["animation"] += 1; continue
        why = bad_value(p, v)
        if why:
            dropped[f"{why}:{p}"] += 1; continue
        emits.append((tgt, pe, k, p, v, imp))



# ---------------------------------------------------------------- tabs post-processing
def subtree(i):
    out = [i]
    for v in ekids(i): out += subtree(v)
    return out

E = defaultdict(dict)
for tgt, pe, k, p, v, imp in emits: E[tgt][(pe, k, p)] = (v, imp)
CUR = ".gb-block-is-current"
for buttons, panels, sel in TABS:
    subs = [subtree(b) for b in buttons]
    if len({len(s) for s in subs}) != 1:
        notes.append("tab buttons differ in structure; selected-state styles left static")
    else:
        for q in range(len(subs[0])):
            X = [s[q] for s in subs]
            xs = X[sel]; others = [x for j, x in enumerate(X) if j != sel]
            keys = set(E[xs])
            for o in others: keys |= set(E[o])
            for key in sorted(keys, key=repr):
                ov = [E[o].get(key) for o in others]
                if any(val != ov[0] for val in ov): continue      # varies per tab: content, not state
                vs = E[xs].get(key)
                if vs == ov[0]: continue
                pe, k, p = key
                if ov[0] is None: E[xs].pop(key, None)
                else: E[xs][key] = ov[0]
                if vs is None: continue
                for j, x in enumerate(X):
                    if q == 0: k2 = (k[0], k[1], tuple(sorted(set(k[2]) | {CUR})), k[3])
                    else: k2 = (k[0], k[1], k[2], tuple(sorted(set(k[3]) | {(buttons[j], (CUR,))})))
                    E[x][(pe, k2, p)] = vs
                stats["tab-state decls"] += 1
    # hidden panels carried JS-only [hidden] styles; align them with the open panel
    psel = panels[sel]; pothers = [x for j, x in enumerate(panels) if j != sel]
    for key in sorted(set(E[psel]) | set().union(*[set(E[o]) for o in pothers]), key=repr):
        ov = [E[o].get(key) for o in pothers]
        if all(v == ov[0] for v in ov) and E[psel].get(key) != ov[0]:
            for o in pothers:
                if E[psel].get(key) is None: E[o].pop(key, None)
                else: E[o][key] = E[psel][key]
            stats["panel hidden-state decls aligned"] += 1
    for x in panels:
        for key in list(E[x]):
            pe, k, p = key
            if p == "display" and not pe and not k[2] and not k[3]:
                val = E[x].pop(key)
                E[x][(pe, (k[0], k[1], (".gb-tabs__item-open",), k[3]), p)] = val
emits = [(tgt, pe, k, p, v, imp) for tgt, d in E.items() for (pe, k, p), (v, imp) in d.items()]

# accordion icons: the source drew +/- with ::before/::after bars; the SVG icons take
# the bar colour as `color` and the bar length as their size
_icon_doms = {ic["_dom"]: ic for ic in ACC_ICONS}
_kept = []
for tgt, pe, k, p, v, imp in emits:
    if tgt in _icon_doms and pe in ("::before", "::after"):
        if p in ("background", "background-color"):
            _kept.append((tgt, "", k, "color", v, imp))
        elif p == "width" and not (k[0] or k[1] or k[2] or k[3]):
            _icon_doms[tgt]["_bar"] = v
        continue
    _kept.append((tgt, pe, k, p, v, imp))
emits = list(dict.fromkeys(_kept))

def prop_name(p):
    if p.startswith("--"): return p
    if p.startswith("-"):
        return p
    parts = p.split("-"); return parts[0] + "".join(x.capitalize() for x in parts[1:])

def atrule(k):
    if k[0] and k[1]: return None  # cannot nest both
    if k[0]: return "@media " + k[0]
    if k[1]: return k[1]
    return ""



# ---------------------------------------------------------------- per-block emission (skill rules)
from gb_serialize import build_css, serialize_attrs, ordered

PRO_BASE = {"accordion": "gb-accordion", "accordion-item": "gb-accordion__item", "accordion-toggle": "gb-accordion__toggle",
            "accordion-toggle-icon": "gb-accordion__toggle-icon", "accordion-content": "gb-accordion__content",
            "tabs": "gb-tabs", "tabs-menu": "gb-tabs__menu", "tab-menu-item": "gb-tabs__menu-item",
            "tab-items": "gb-tabs__items", "tab-item": "gb-tabs__item"}
FREE_PREFIX = {"element": "gb-element", "text": "gb-text", "media": "gb-media", "shape": "gb-shape"}

def id_class(b):
    if b["type"] in FREE_PREFIX: return f"{FREE_PREFIX[b['type']]}-{b['uid']}"
    return f"{PRO_BASE[b['type']]}-{b['uid']}"

def locate(tgt):
    b, steps = TARGET[tgt]
    rel = ""
    for s in steps:
        if s == "__TEXT__": rel += " > .gb-text"
        elif s == "__ICON__": rel += " > .gb-shape"
        elif s == "__ICONSVG__": rel += " > .gb-shape > svg"
        elif s.startswith("__FORM__"): rel += " " + s[8:]
        else: rel += " > " + s
    return b, rel

def fix_value(p, v):
    # GB 2.5 re-quotes url() with single quotes: keep data URIs safe
    def q(m):
        inner = m.group(1).strip()
        if inner[:1] in "\"'": inner = inner[1:-1]
        return 'url("' + inner.replace("'", "%27").replace('"', "%22") + '")'
    if "url(" in v:
        v = re.sub(r"url\(((?:\"[^\"]*\"|'[^']*'|[^)])*)\)", q, v)
    return v

def put(block, ar, key, prop, val):
    st = block["styles"]
    if ar:
        st = st.setdefault(ar, OrderedDict())
    if key == "&":
        st[prop] = val
    else:
        st.setdefault(key, OrderedDict())[prop] = val

ALLT = {t for t in TARGET if t != root_dom}
groups = OrderedDict()
for tgt, pe, k, p, v, imp in emits:
    ar = atrule(k)
    if ar is None: dropped["media+container"] += 1; continue
    val = fix_value(p, v) + (" !important" if imp else "")
    kind = ("wit", tuple(k[3])) if k[3] else ("self",)
    groups.setdefault((ar, "".join(k[2]), kind, pe, prop_name(p), val, p), set()).add(tgt)

THEME = defaultdict(dict)   # "idx|states|pe" -> {prop: spec}
for _tb in THEMES:
    if True:
        for key, props in _tb["rules"].items():
            for q, (sp, _sel) in props.items():
                if q not in THEME[key] or tuple(sp) > THEME[key][q]: THEME[key][q] = tuple(sp)

def sel_spec(sel):
    s = re.sub(r"\(.*?\)", "", sel.replace(":not(", " #NOT(").replace(":nth-of-type(", ":nth("))
    a = len(re.findall(r"#[\w-]+", sel))
    b = len(re.findall(r"\.[\w-]+", sel)) + len(re.findall(r"\[[^\]]+\]", sel)) + len(re.findall(r"(?<!:):(?!not\()[\w-]+", sel))
    c = len(re.findall(r"(?:^|[\s>+~(])([a-z][a-z0-9]*)", " " + sel)) + len(re.findall(r"::[\w-]+", sel))
    return (a, b, c)

BOOST_CLS = {"accordion": ".gb-accordion", "accordion-item": ".gb-accordion__item", "accordion-toggle": ".gb-accordion__toggle",
             "accordion-toggle-icon": ".gb-accordion__toggle-icon", "accordion-content": ".gb-accordion__content",
             "element": ".gb-element", "media": ".gb-media", "shape": ".gb-shape", "tabs": ".gb-tabs",
             "tabs-menu": ".gb-tabs__menu", "tab-menu-item": ".gb-tabs__menu-item", "tab-items": ".gb-tabs__items", "tab-item": ".gb-tabs__item"}
def boost_prefix(b):
    if b["type"] == "text": return "&:not(#gb)" if b.get("icon") else "&.gb-text"
    return "&" + BOOST_CLS.get(b["type"], ":not(#gb)")

def theme_conflict(tgt, selfst, pe, prop, our_sel):
    T = THEME.get(f"{tgt}|{selfst}|{pe}")
    if not T: return False
    ours = sel_spec(our_sel)
    pp = physical(prop)
    for q, sp in T.items():
        if q == prop or (physical(q) & pp):
            if sp >= ours: return True
    return False

PLACEMENTS = []
def place(b, ar, tgt, rel, selfst, pe, prop_k, prop, val):
    PLACEMENTS.append((b, ar, tgt, rel, selfst, pe, prop_k, prop, val))

def flush_placements():
    fam = defaultdict(set); hit = defaultdict(set)
    for b, ar, tgt, rel, selfst, pe, pk, prop, val in PLACEMENTS:
        k = (id(b), rel, pe)
        fam[k].add(pk)
        if tgt is not None and (theme_conflict(tgt, selfst, pe, pk, "." + id_class(b) + rel + selfst + pe)
                                or theme_conflict(tgt, "", pe, pk, "." + id_class(b) + rel + pe)):
            hit[k].add(pk)
    boosted = {}
    for k, props in fam.items():
        bs = set(hit.get(k, ()))
        changed = True
        while changed:
            changed = False
            phys = set().union(*[physical(p) for p in bs]) if bs else set()
            for p in props - bs:
                if physical(p) & phys: bs.add(p); changed = True
        boosted[k] = bs
    for b, ar, tgt, rel, selfst, pe, pk, prop, val in PLACEMENTS:
        if pk in boosted.get((id(b), rel, pe), ()):
            key = boost_prefix(b) + rel + selfst + pe; stats["theme-boosted decls"] += 1
        else:
            key = "&" + rel + selfst + pe
        put(b, ar, key, prop, val)

NEED_CLASS = set()
universal = 0
for (ar, selfst, kind, pe, prop, val, pk), tg in groups.items():
    if kind[0] == "self" and tg >= ALLT and selfst in ("", ":focus-visible", ":focus", ":focus-within"):
        put(ROOT, ar, "& *" + selfst + pe, prop, val); universal += 1
        if root_dom in tg: place(ROOT, ar, root_dom, "", selfst, pe, pk, prop, val)
        for tgt in tg:
            if tgt == root_dom: continue
            b, rel = locate(tgt)
            if b["type"] == "shortcode": continue
            if theme_conflict(tgt, selfst, pe, pk, "." + id_class(b) + rel + selfst + pe) or theme_conflict(tgt, selfst, pe, pk, ".x *"):
                place(b, ar, tgt, rel, selfst, pe, pk, prop, val); stats["universal exceptions"] += 1
        continue
    for tgt in tg:
        if kind[0] == "self":
            b, rel = locate(tgt) if tgt != root_dom else (ROOT, "")
            place(b, ar, tgt, rel, selfst, pe, pk, prop, val)
        else:
            wits = list(kind[1])
            w, wst = wits[-1]
            wb, wrel = locate(w)
            tb, trel = locate(tgt)
            outer = ""
            for w2, s2 in wits[:-1]:
                b2, r2 = locate(w2); NEED_CLASS.add(id(b2)); outer += f".{id_class(b2)}{r2}{''.join(s2)} "
            if tb is wb:
                if not trel.startswith(wrel): dropped["witness same-block mismatch"] += 1; continue
                key = "&" + wrel + "".join(wst) + trel[len(wrel):] + selfst + pe
            else:
                NEED_CLASS.add(id(tb))
                key = "&" + wrel + "".join(wst) + " " + f".{id_class(tb)}{trel}" + selfst + pe
            if outer:
                dropped["multi-witness simplified"] += 1
            put(wb, ar, key, prop, val)

flush_placements()

# shapes: svg wrappers neutral; mask icons fill their box
for b, kind in SHAPE_CONTENTS:
    put(b, "", "&" if kind == "shape" else "& > .gb-shape", "display", "contents")
for ic in ACC_ICONS:
    size = ic.get("_bar") or "10px"
    for p2, v2 in (("width", size), ("height", size), ("display", "block")):
        put(ic, "", "& svg", p2, v2)
for b, kind in ICON_BOX:
    key = "& svg" if kind == "shape" else "& > .gb-shape > svg"
    for p2, v2 in (("width", "100%"), ("height", "100%"), ("display", "block")):
        put(b, "", key, p2, v2)

# blocks referenced from another block's selector need their ID class: give them a style
for b in BLOCKS:
    if id(b) in NEED_CLASS and not b["styles"]:
        b["styles"]["--gb-ref"] = "1"; stats["ref-only styles"] += 1

def count_decl(o):
    return sum(count_decl(v) if isinstance(v, dict) else 1 for v in o.values())
stats["universal root rules"] = universal
stats["declarations"] = sum(count_decl(b["styles"]) for b in BLOCKS)
stats["styled blocks"] = sum(1 for b in BLOCKS if b["styles"])

# ---------------------------------------------------------------- serialize
def esc_attr(v): return H.escape(str(v), quote=True)

def html_attr_str(ha):
    return "".join(f' {k}="{esc_attr(str(v).lower() if isinstance(v, bool) else v)}"' for k, v in ha.items())

def sorted_styles(st):
    """Base props first (sorted at compile time anyway), then branches, then at-rules."""
    out = OrderedDict()
    for k, v in st.items():
        if not isinstance(v, dict): out[k] = v
    for k, v in st.items():
        if isinstance(v, dict) and not k.startswith("@"): out[k] = v
    for k, v in st.items():
        if isinstance(v, dict) and k.startswith("@"): out[k] = v
    return out

def ser(b):
    t = b["type"]
    if t == "shortcode":
        return f"<!-- wp:shortcode -->\n{b['text']}\n<!-- /wp:shortcode -->"
    st = sorted_styles(b["styles"]) if b["styles"] else None
    ha = b.get("attrs") or None
    kids_html = "\n\n".join(ser(c) for c in b.get("children", []))
    if t in PRO_BASE:
        base = PRO_BASE[t]
        a = OrderedDict([("uniqueId", b["uid"]), ("tagName", b["tag"])])
        if st: a["styles"] = st; a["css"] = build_css("." + id_class(b), st)
        if ha: a["htmlAttributes"] = ha
        if b.get("tabItemOpen"): a["tabItemOpen"] = True
        if b.get("openByDefault"): a["openByDefault"] = True
        cls = base + (f" {id_class(b)}" if st else "") + (" gb-accordion__item-open" if b.get("openByDefault") else "")
        name = f"generateblocks-pro/{t}"
        if t == "accordion-toggle-icon":
            kids_html = (f'<span class="gb-accordion__toggle-icon-open">{b["openIcon"]}</span>'
                         f'<span class="gb-accordion__toggle-icon-close">{b["closeIcon"]}</span>')
        return (f"<!-- wp:{name} {serialize_attrs(a)} -->\n<{b['tag']} class=\"{cls}\"{html_attr_str(ha or {})}>"
                f"{kids_html}</{b['tag']}>\n<!-- /wp:{name} -->")
    pre = FREE_PREFIX[t]
    a = {"uniqueId": b["uid"]}
    if t != "shape": a["tagName"] = b["tag"]
    if st: a["styles"] = st; a["css"] = build_css("." + id_class(b), st)
    if ha: a["htmlAttributes"] = ha
    if t == "text":
        if b.get("icon") and b.get("iconLocation") == "after": a["iconLocation"] = "after"
    if t in ("element", "media", "shape"): a["className"] = pre
    if b is ROOT and ARGS.align_full: a["align"] = "full"; a["className"] = "gb-element alignfull"
    a = ordered(t, a)
    name = f"generateblocks/{t}"
    attrs_s = html_attr_str(ha or {})
    if t == "element":
        cls = (f"{id_class(b)} " if st else "") + "gb-element" + (" alignfull" if b is ROOT and ARGS.align_full else "")
        body = f"<{b['tag']} class=\"{cls}\"{attrs_s}>{kids_html}</{b['tag']}>"
    elif t == "media":
        cls = (f"{id_class(b)} " if st else "") + "gb-media"
        body = f"<img class=\"{cls}\"{attrs_s}/>"
    elif t == "shape":
        cls = (f"{id_class(b)} " if st else "") + "gb-shape"
        body = f"<span class=\"{cls}\"{attrs_s}>{b['html']}</span>"
    else:  # text
        if b.get("icon"):
            icon = f"<span class=\"gb-shape\">{b['icon']}</span>"
            label = f"<span class=\"gb-text\">{b['content']}</span>" if b.get("content") else ""
            inner = icon + label if b.get("iconLocation", "before") == "before" else label + icon
            clsattr = f" class=\"{id_class(b)}\"" if st else ""
            body = f"<{b['tag']}{clsattr}{attrs_s}>{inner}</{b['tag']}>"
        else:
            cls = "gb-text" + (f" {id_class(b)}" if st else "")
            body = f"<{b['tag']} class=\"{cls}\"{attrs_s}>{b.get('content', '')}</{b['tag']}>"
    return f"<!-- wp:{name} {serialize_attrs(a)} -->\n{body}\n<!-- /wp:{name} -->"

OUT = ser(ROOT)
Path(ARGS.out).write_text(OUT)
print("blocks", len(BLOCKS), "bytes", len(OUT))
print("stats", dict(stats))
print("dropped", dict(sorted(dropped.items(), key=lambda x: -x[1])[:12]))
print("notes", sorted(set(notes))[:10])

# targets for theme measurement on the rendered draft (class-based, no ids)
_tg = [[0, ROOT_SEL]] if ROOT_SEL else []
for i in TARGET:
    if i == root_dom: continue
    b, rel = locate(i)
    if b["type"] == "shortcode": continue
    if b["styles"]:
        _tg.append([i, "." + id_class(b) + rel])
if ARGS.targets_out: Path(ARGS.targets_out).write_text(json.dumps(_tg))
