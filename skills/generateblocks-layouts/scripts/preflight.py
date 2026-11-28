#!/usr/bin/env python3
"""
preflight — validate hand-authored GenerateBlocks markup before delivery.

Implements the recovery-rules.md §7 checklist as executable assertions, plus the
field-notes.md and design-quality.md deltas. Catches the failures that are
invisible on inspection: no-op escape tables, misordered keys, CSS cache branches
missing from styles, class-list drift, and thick rounded surfaces.

    python3 preflight.py section.html --post-id 42
    python3 preflight.py page.html --links 62      # also assert internal link count

Exit 0 = clean, 1 = failures. Warnings never fail the run.
"""
import re, json, sys, argparse, collections
from html.parser import HTMLParser

_BS = chr(92)
_U = lambda c: _BS + 'u' + c

def unsub(s):
    """Reverse the WordPress comment escapes so the JSON can be parsed."""
    s = s.replace(_U('002d') + _U('002d'), '--')
    s = s.replace(_U('003c'), '<').replace(_U('003e'), '>')
    s = s.replace(_U('0026'), chr(38))
    return s.replace(_U('0022'), _BS + chr(34))

ORDER = {
    'element': ['uniqueId','tagName','styles','css','globalClasses','htmlAttributes','align','className'],
    'text':    ['uniqueId','tagName','content','styles','css','globalClasses','htmlAttributes',
                'icon','iconLocation','iconOnly','className'],
    'media':   ['uniqueId','tagName','styles','css','globalClasses','htmlAttributes',
                'mediaId','linkHtmlAttributes','className'],
    'shape':   ['uniqueId','html','styles','css','globalClasses','htmlAttributes','className'],
    'query':   ['uniqueId','tagName','styles','css','globalClasses','htmlAttributes',
                'queryType','paginationType','query','inheritQuery','showTemplateSelector','className'],
    'looper':  ['uniqueId','tagName','styles','css','globalClasses','htmlAttributes','className'],
    'loop-item': ['uniqueId','tagName','styles','css','globalClasses','htmlAttributes','className'],
    'query-no-results': ['uniqueId','tagName','styles','css','globalClasses','htmlAttributes','className'],
    'query-page-numbers': ['uniqueId','tagName','styles','css','globalClasses',
                           'htmlAttributes','midSize','className'],
}

# GenerateBlocks Pro injects these into every block; native output puts them before className.
PRO_INJECTED = ('gbBlockCondition', 'gbBlockConditionInvert')


def key_order(kind):
    return [k for k in ORDER[kind] if k != 'className'] + list(PRO_INJECTED) + ['className']

SUPPORTED_AT_RULES = ('@media', '@supports', '@container')


class _IconMarkup(HTMLParser):
    """Small DOM projection for Text icon checks, not a Gutenberg parser."""
    VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input',
            'link', 'meta', 'param', 'source', 'track', 'wbr'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = {'tag': None, 'attrs': {}, 'children': []}
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = {'tag': tag, 'attrs': dict(attrs), 'children': []}
        self.stack[-1]['children'].append(node)
        if tag not in self.VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i]['tag'] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        self.stack[-1]['children'].append(data)


def text_icon_issues(source):
    """Catch the observed V2 native icon wrapper failures in leaf Text blocks.

    HTML-sourced icons can be absent from comment JSON. Empty/icon-only blocks
    legitimately have no label. Legacy Headline and standalone Shape blocks are
    outside this check; native editor validation remains authoritative.
    """
    def has_class(node, name):
        return isinstance(node, dict) and name in (node['attrs'].get('class') or '').split()

    def walk(node):
        yield node
        for child in node['children']:
            if isinstance(child, dict):
                yield from walk(child)

    failures = []
    pattern = r'<!-- wp:generateblocks/text(?: (\{.*?\}))? -->\s*(.*?)\s*<!-- /wp:generateblocks/text -->'
    for match in re.finditer(pattern, source, re.S):
        try:
            attrs = json.loads(unsub(match[1] or '{}'))
        except (ValueError, TypeError):
            continue  # The existing JSON check reports this failure.
        label = f"generateblocks/text {attrs.get('uniqueId', '?')}"
        parser = _IconMarkup()
        parser.feed(match[2])
        roots = [n for n in parser.root['children'] if isinstance(n, dict)]
        if len(roots) != 1:
            continue  # Leave general HTML validity to the native validator.
        root = roots[0]
        icons = [n for n in walk(root) if has_class(n, 'gb-shape')]
        if not icons:
            if attrs.get('icon'):
                failures.append(f'{label}: icon must be present in the saved HTML')
            continue
        if has_class(root, 'gb-text'):
            failures.append(f'{label}: outer gb-text class captures the icon as label content')
        children = [n for n in root['children'] if isinstance(n, dict) or n.strip()]
        if len(icons) != 1 or icons[0]['tag'] != 'span' or not any(n is icons[0] for n in children):
            failures.append(f'{label}: expected one direct span.gb-shape icon wrapper')
            continue
        others = [n for n in children if n is not icons[0]]
        if attrs.get('iconOnly') and others:
            failures.append(f'{label}: iconOnly must not render label content')
        elif others and not (len(others) == 1 and has_class(others[0], 'gb-text') and others[0]['tag'] == 'span'):
            failures.append(f'{label}: icon label requires a direct span.gb-text wrapper')
        location = attrs.get('iconLocation', 'before')
        if location not in ('before', 'after') or icons[0] is not children[0 if location == 'before' else -1]:
            failures.append(f'{label}: saved icon order does not match iconLocation')
    return failures


def style_nodes(node):
    """Yield every styles mapping, including selector and at-rule branches."""
    if not isinstance(node, dict):
        return
    yield node
    for value in node.values():
        if isinstance(value, dict):
            yield from style_nodes(value)


def style_has_property(styles, prefix):
    prefix = prefix.lower()
    return any(
        isinstance(key, str) and key.lower().startswith(prefix)
        for node in style_nodes(styles)
        for key, value in node.items()
        if not isinstance(value, dict)
    )


def style_has_branch(styles, text):
    text = text.lower()
    return any(
        isinstance(key, str) and text in key.lower() and isinstance(value, dict)
        for node in style_nodes(styles)
        for key, value in node.items()
    )


def style_has_at_rule_family(styles, family):
    family = family.lower()
    return any(
        isinstance(key, str) and key.lower().startswith(family) and isinstance(value, dict)
        for node in style_nodes(styles)
        for key, value in node.items()
    )


def css_property(key):
    """camelCase styles key -> CSS property; custom and vendor properties pass through."""
    if key.startswith('-'):
        return key.lower()
    return re.sub(r'[A-Z]', lambda m: '-' + m.group(0).lower(), key)


def data_uri_has_single_quote(value):
    """True when a url() data URI contains ' inside its payload (outer quotes excluded)."""
    for m in re.finditer(r'url\(((?:"[^"]*"|\'[^\']*\'|[^)])*)\)', value):
        arg = m.group(1).strip()
        if arg[:1] in ('"', "'") and arg[-1:] == arg[:1]:
            arg = arg[1:-1]
        if arg.startswith('data:') and "'" in arg:
            return True
    return False


LOGICAL_SIDES = {}
for _base in ('margin', 'padding', 'scroll-margin', 'scroll-padding'):
    LOGICAL_SIDES.update({
        f'{_base}-block-start': f'{_base}-top', f'{_base}-block-end': f'{_base}-bottom',
        f'{_base}-inline-start': f'{_base}-left', f'{_base}-inline-end': f'{_base}-right',
    })
LOGICAL_SIDES.update({
    'inset-block-start': 'top', 'inset-block-end': 'bottom',
    'inset-inline-start': 'left', 'inset-inline-end': 'right',
})


BACKSLASH_PAIR = chr(92) * 2
BACKSLASH_ESCAPE = chr(92) + 'u005c'
assert BACKSLASH_PAIR != BACKSLASH_ESCAPE


def _length_px(value, require_unit=False):
    """Return the largest absolute px-equivalent length found in a CSS value.

    `require_unit` ignores bare numbers and percentages, which is what a
    border-width check wants: a width must carry a length unit, so the 88 in
    `1px solid color-mix(in srgb, var(--x) 88%, transparent)` is a colour stop,
    not an 88px border. The permissive form still counts percentages so a
    `border-radius: 50%` reads as rounded.
    """
    if not isinstance(value, str):
        value = str(value)
    found = []
    for number, unit in re.findall(r'(?<![\w.#-])(-?\d*\.?\d+)\s*(px|rem|em|%)?', value, re.I):
        unit = unit.lower()
        if require_unit and unit in {'', '%'}:
            continue
        amount = abs(float(number))
        found.append(amount * (16 if unit in {'rem', 'em'} else 1))
    return max(found, default=0)


def _plain_styles(node):
    return {key: value for key, value in node.items() if not isinstance(value, dict)}


def _has_positive_radius(styles):
    return any(
        isinstance(key, str)
        and 'border' in key.lower()
        and 'radius' in key.lower()
        and _length_px(value) > 0
        for key, value in styles.items()
    )


def _has_thick_border(styles):
    for key, value in styles.items():
        low = key.lower() if isinstance(key, str) else ''
        if not low.startswith('border') or 'radius' in low or 'color' in low or 'style' in low:
            continue
        if _length_px(value, require_unit=True) >= 2:
            return True
    return False


def thick_rounded_scopes(styles, inherited_radius=False, inherited_border=False, scope='base'):
    """Find style branches where a rounded surface and thick border coexist."""
    if not isinstance(styles, dict):
        return []
    plain = _plain_styles(styles)
    radius = inherited_radius or _has_positive_radius(plain)
    border = inherited_border or _has_thick_border(plain)
    failures = [scope] if radius and border else []

    for key, value in styles.items():
        if not isinstance(value, dict):
            continue
        # At-rules and same-element states inherit the base surface. Child
        # selectors such as `svg` or `> .child` describe another element.
        same_surface = key.startswith('@') or bool(re.match(r'^&(?::|\.|\[)[^ >+~]*$', key))
        failures.extend(
            thick_rounded_scopes(
                value,
                radius if same_surface else False,
                border if same_surface else False,
                f'{scope} > {key}',
            )
        )
    return failures


def structured_style_issues(styles, context='root', scope='styles'):
    """Validate CSS Mode's one-selector/one-at-rule branch grammar."""
    if not isinstance(styles, dict):
        return [f'{scope} is not an object']
    issues = []
    for key, value in styles.items():
        if not isinstance(value, dict):
            continue
        is_at_rule = isinstance(key, str) and key.startswith('@')
        if is_at_rule and not key.startswith(SUPPORTED_AT_RULES):
            issues.append(f'{scope}: unsupported at-rule {key}')
            continue
        if context == 'root':
            next_context = 'at-rule' if is_at_rule else 'selector'
        elif context == 'selector':
            if not is_at_rule:
                issues.append(f'{scope}: selector nested inside selector ({key})')
                continue
            next_context = 'selector-at-rule'
        elif context == 'at-rule':
            if is_at_rule:
                issues.append(f'{scope}: at-rule nested inside at-rule ({key})')
                continue
            next_context = 'at-rule-selector'
        else:
            issues.append(f'{scope}: branch exceeds one selector + one at-rule ({key})')
            continue
        issues.extend(structured_style_issues(value, next_context, f'{scope} > {key}'))
    return issues

def top_keys(raw):
    """Depth-1 JSON keys in source order (no parsing — order must be preserved)."""
    d, i, out = 0, 0, []
    while i < len(raw):
        c = raw[i]
        if c == '{': d += 1
        elif c == '}': d -= 1
        elif c == '"' and d == 1:
            j = raw.index('"', i + 1)
            if raw[j+1:j+2] == ':': out.append(raw[i+1:j])
            i = j
        i += 1
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('file')
    ap.add_argument('--post-id', '--id-scope', dest='post_id', type=int,
                    help='require this numeric block-ID scope: actual post ID or four-digit fallback')
    ap.add_argument('--links', type=int, help='expected count of unique internal hrefs')
    ap.add_argument('--allow-thick-rounded', action='store_true',
                    help='downgrade the thick-border + rounded-surface gate to a warning')
    a = ap.parse_args()
    if a.post_id is not None and a.post_id < 1:
        ap.error('--post-id/--id-scope must be a positive integer')
    src = open(a.file, encoding='utf-8').read()

    fails, warns, oks = [], [], []
    F, W, O = fails.append, warns.append, oks.append
    def chk(bad, msg): (F if bad else O)(msg)

    blocks = re.findall(r'<!-- wp:(generateblocks/[a-z-]+) (\{.*?\}) /?-->', src)
    print(f"{a.file}: {len(blocks)} GenerateBlocks blocks")

    # --- JSON validity -------------------------------------------------------
    bad = 0
    parsed_blocks = []
    for name, raw in blocks:
        try:
            attrs = json.loads(unsub(raw))
            parsed_blocks.append((name, raw, attrs))
        except Exception as e:
            bad += 1
            if bad <= 3: F(f"invalid JSON in {name}: {e}")
    chk(bad, f"JSON parses: {len(blocks)-bad}/{len(blocks)}")

    icon_issues = text_icon_issues(src)
    chk(icon_issues, f"native Text icon structure (want 0 issues){' -> '+str(icon_issues[:4]) if icon_issues else ''}")

    jsons = [r for _, r in blocks]
    # --- §1 the six substitutions ------------------------------------------
    chk([j for j in jsons if '--' in j], "literal '--' in block JSON (want 0)")
    chk([j for j in jsons if chr(38) in j], "literal '&' in block JSON (want 0)")
    chk([j for j in jsons if '<' in j or '>' in j], "literal '<'/'>' in block JSON (want 0)")
    chk(src.count(_BS + chr(34)), f"backslash-quote in JSON (want 0, use {_U('0022')})")

    # --- §2 structured styles / compiled css durability ---------------------
    css_values = []
    orphan_transition = []
    orphan_hover = []
    orphan_at_rules = []
    unsupported_css_at_rules = []
    wrong_css_owner = []
    style_structure = []
    thick_rounded = []

    for name, raw, attrs in parsed_blocks:
        uid = attrs.get('uniqueId', '?')
        if 'styles' in attrs and not isinstance(attrs['styles'], dict):
            style_structure.append(f'{name} {uid}: styles is not an object')
        elif 'styles' in attrs and attrs['styles'] == {}:
            style_structure.append(f'{name} {uid}: explicit empty styles; omit to avoid server object-to-array conversion')
        styles = attrs.get('styles') if isinstance(attrs.get('styles'), dict) else {}
        css_value = attrs.get('css') if isinstance(attrs.get('css'), str) else ''
        if css_value:
            css_values.append(css_value)
            kind = name.removeprefix('generateblocks/')
            if kind in {'element', 'text', 'media', 'shape'} and uid != '?':
                # Only inspect selector headers for this block's own ID. Rules
                # targeting a child with a different ID are legitimate.
                for selector in re.findall(r'([^{}]+)\{', css_value):
                    for prefix in re.findall(
                        r'\.gb-(element|text|media|shape)-' + re.escape(uid) + r'(?![\w-])',
                        selector,
                    ):
                        if prefix != kind:
                            wrong_css_owner.append(f'{name} {uid}: compiled as gb-{prefix}')
        style_structure.extend(
            f'{name} {uid}: {issue}' for issue in structured_style_issues(styles)
        )
        thick_rounded.extend(
            f'{name} {uid}: {scope}' for scope in thick_rounded_scopes(styles)
        )

        if re.search(r'\btransition(?:-[a-z-]+)?\s*:', css_value) and not style_has_property(styles, 'transition'):
            orphan_transition.append(f'{name} {uid}')
        if ':hover' in css_value and not style_has_branch(styles, ':hover'):
            orphan_hover.append(f'{name} {uid}')
        for family in SUPPORTED_AT_RULES:
            if family in css_value and not style_has_at_rule_family(styles, family):
                orphan_at_rules.append(f'{name} {uid}: {family}')
        for at_rule in re.findall(r'@(?!media\b|supports\b|container\b)([a-z-]+)', css_value, re.I):
            unsupported_css_at_rules.append(f'{name} {uid}: @{at_rule}')

    stray_backslash = [
        f'{name} {uid}'
        for name, raw, attrs in parsed_blocks
        for uid in [attrs.get('uniqueId', '?')]
        if BACKSLASH_PAIR in raw
    ]
    chk(stray_backslash,
        f"literal backslash in block JSON (want 0, use {BACKSLASH_ESCAPE})"
        + (' -> ' + str(stray_backslash[:3]) if stray_backslash else ''))

    chk(style_structure,
        f"structured styles exceed CSS Mode grammar (want 0){' -> '+str(style_structure[:3]) if style_structure else ''}")
    chk(wrong_css_owner,
        f"compiled CSS block-type prefix mismatch (want 0){' -> '+str(wrong_css_owner[:3]) if wrong_css_owner else ''}")
    chk(orphan_transition,
        f"transition in css without styles source (want 0){' -> '+str(orphan_transition[:3]) if orphan_transition else ''}")
    chk(orphan_hover,
        f"hover selector in css without styles source (want 0){' -> '+str(orphan_hover[:3]) if orphan_hover else ''}")
    chk(orphan_at_rules,
        f"at-rule in css without styles source (want 0){' -> '+str(orphan_at_rules[:3]) if orphan_at_rules else ''}")
    chk(unsupported_css_at_rules,
        f"unsupported at-rules in local css (want 0){' -> '+str(unsupported_css_at_rules[:3]) if unsupported_css_at_rules else ''}")

    comma_space = [c for c in css_values if re.search(r'\([^)]*,\s', c)]
    if comma_space:
        W(f"{len(comma_space)} css strings keep spaces after function commas; valid existing CSS, but build_css() emits compact new output")
    else:
        O("compiled css uses compact function commas")
    chk([c for c in css_values if '\n' in c], "multiline css strings (want 0)")
    bad_calc = [c for c in css_values if re.search(r'\d(?:rem|em|px|vw|vh|%)\+', c)]
    chk(bad_calc, "calc/clamp '+' without surrounding spaces (want 0 — silently invalid)")

    if thick_rounded:
        message = f"rounded surfaces with border >=2px -> {thick_rounded[:4]}"
        (W if a.allow_thick_rounded else F)(message)
    else:
        O("no thick rounded surfaces")

    # --- §3 html attributes / links -----------------------------------------
    chk(re.findall(r'"htmlAttributes":\[', src), "htmlAttributes as array (want 0)")
    empty_attributes = [
        name for name, raw, attrs in parsed_blocks
        if 'htmlAttributes' in attrs and attrs['htmlAttributes'] == {}
    ]
    chk(empty_attributes, "explicit empty htmlAttributes (omit to avoid server object-to-array conversion)")
    rel = re.findall(r'"href":"(?!https?://|#|mailto:|tel:|\{\{)([^"]*)"', src)
    chk(rel, f"relative hrefs in JSON (want 0){' -> '+str(rel[:3]) if rel else ''}")
    chk(re.findall(r'<a class="gb-element-[^"]*"[^>]*>\s*[^<\s][^<]*</a>', src),
        "element <a> containing raw text (want 0 — needs an inner block)")

    # --- editor round-trip hazards (post opens dirty / canvas unstyled) ------
    empty_values = [
        f"{name.split('/')[-1]} {attrs.get('uniqueId', '?')}: {k}"
        for name, raw, attrs in parsed_blocks
        if isinstance(attrs.get('htmlAttributes'), dict)
        for k, v in attrs['htmlAttributes'].items()
        if v == '' and k != 'alt'
    ]
    if empty_values:
        W(f"empty-valued htmlAttributes -> {empty_values[:4]} (the editor drops them on load and the post opens dirty; omit them)")
    else:
        O("no empty-valued htmlAttributes")

    seams = [m.group(1) for m in re.finditer(r'(?:<!-- /wp:[^>]*-->|/-->)(\s*)(?=<!-- wp:)', src)]
    tight = sum(1 for s in seams if s != '\n\n')
    if tight:
        W(f"{tight} sibling block seams without one blank line (native serialization uses '\\n\\n' between siblings; the post opens dirty)")
    else:
        O("sibling blocks separated by a blank line")

    shape_svgs = re.findall(r'<!-- wp:generateblocks/shape [^\n]*-->\n<span[^>]*>(<svg[^>]*>)', src)
    no_xmlns = sum(1 for tag_ in shape_svgs if 'xmlns=' not in tag_)
    if no_xmlns:
        W(f"{no_xmlns} Shape SVGs without xmlns (the editor re-sanitizes them on load and the post opens dirty)")
    elif shape_svgs:
        O("Shape SVGs carry xmlns")

    id_keys, data_quote, mixed_sides = [], [], []
    for name, raw, attrs in parsed_blocks:
        uid = attrs.get('uniqueId', '?')
        styles = attrs.get('styles') if isinstance(attrs.get('styles'), dict) else {}
        for node in style_nodes(styles):
            for key, value in node.items():
                if isinstance(value, dict) and not key.startswith('@'):
                    if '#' in re.sub(r':not\([^)]*\)', '', key):
                        id_keys.append(f'{uid}: {key[:40]}')
                elif isinstance(value, str) and data_uri_has_single_quote(value):
                    data_quote.append(f'{uid}: {key}')
            props = {css_property(k) for k, v in node.items() if not isinstance(v, dict)}
            for logical, physical in LOGICAL_SIDES.items():
                if logical in props and physical in props:
                    mixed_sides.append(f'{uid}: {logical}+{physical}')
    chk(id_keys, f"styles branches selecting by #id (want 0 — the editor does not print block IDs, so the canvas stays unstyled)"
        f"{' -> '+str(id_keys[:3]) if id_keys else ''}")
    chk(data_quote, f"single quote inside a data: URI (want 0 — GB re-quotes url() with single quotes; encode ' as %27)"
        f"{' -> '+str(data_quote[:3]) if data_quote else ''}")
    if mixed_sides:
        W(f"logical and physical properties for the same side in one rule -> {mixed_sides[:4]} (the compiler sorts them alphabetically; the physical one always wins)")
    else:
        O("no mixed logical/physical side properties")

    # --- stray comments ------------------------------------------------------
    stray = [c for c in re.findall(r'<!--(.*?)-->', src, re.S)
             if not c.strip().startswith(('wp:', '/wp:'))]
    chk(stray, "stray HTML comments (want 0)")

    # --- class-list convention ----------------------------------------------
    for kind in ('element', 'text', 'media', 'shape'):
        # A single class (unstyled base, or the ID-only outer tag of a native icon
        # Text block) carries no order information; compare multi-class lists only.
        cls = [c for c in re.findall(rf'class="(gb-{kind}[^"]*)"', src) if len(c.split()) > 1]
        if not cls: continue
        idf = sum(1 for c in cls if re.match(rf'gb-{kind}-\w+', c))
        basef = len(cls) - idf
        if idf and basef:
            W(f"{kind}: MIXED class order ({idf} id-first, {basef} base-first) — "
              f"pick one convention per block type")
        else:
            O(f"{kind} class order consistent ({'id-first' if idf else 'base-first'}, {len(cls)})")

    # --- text blocks: content / className ------------------------------------
    tblocks = [(raw, attrs) for n, raw, attrs in parsed_blocks if n.endswith('/text')]
    ct = [(raw, attrs) for raw, attrs in tblocks if 'content' in attrs]
    dynamic_ct = [
        attrs for raw, attrs in ct
        if isinstance(attrs.get('content'), str) and '{{' in attrs.get('content', '')
    ]
    static_ct = len(ct) - len(dynamic_ct)
    if static_ct:
        W(f"{static_ct}/{len(tblocks)} text blocks duplicate static `content`; preserve only when the measured target requires it")
    elif ct:
        O(f"text `content` is dynamic/intentional ({len(ct)})")
    else: O(f"text blocks omit `content` ({len(tblocks)})")

    # --- key order -----------------------------------------------------------
    bad = 0
    for name, raw in blocks:
        kind = name.split('/')[1]
        if kind not in ORDER: continue
        got = top_keys(raw)
        want = [k for k in key_order(kind) if k in got]
        if got != want:
            bad += 1
            if bad <= 3: F(f"key order {kind}: got {got} want {want}")
    chk(bad, f"attribute key order: {len(blocks)-bad}/{len(blocks)}")

    # --- Pro block conditions --------------------------------------------------
    int_conditions = len(re.findall(r'"gbBlockCondition":\d', src))
    chk(int_conditions, f"gbBlockCondition stored as a string ({int_conditions} integer IDs would be dropped by the editor)")

    # --- uniqueId collisions -------------------------------------------------
    ids = [attrs.get('uniqueId') for _, _, attrs in parsed_blocks]
    dupes = [k for k, v in collections.Counter(ids).items() if v > 1]
    chk(dupes, f"duplicate uniqueIds (want 0){' -> '+str(dupes[:4]) if dupes else ''}")
    if a.post_id is not None:
        namespace = re.compile(
            rf'^[a-z][a-z0-9-]*-{a.post_id}-[1-9][0-9]*[a-z]?$'
        )
        outside = [uid for uid in ids if not isinstance(uid, str) or not namespace.fullmatch(uid)]
        chk(outside, f"uniqueIds use numeric scope {a.post_id}"
                     f"{' -> '+str(outside[:4]) if outside else ''}")

    # --- link count ----------------------------------------------------------
    if a.links is not None:
        uniq = set(re.findall(r'"href":"(https?://[^"#]+)"', src))
        chk(len(uniq) != a.links, f"unique hrefs: {len(uniq)} (want {a.links})")

    # --- report --------------------------------------------------------------
    for m in oks:   print("  OK   ", m)
    for m in warns: print("  WARN ", m)
    for m in fails: print("  FAIL ", m)
    print("\nNO FAILURES" if not fails else f"\n{len(fails)} FAILURE(S)")
    return 1 if fails else 0

if __name__ == '__main__':
    sys.exit(main())
