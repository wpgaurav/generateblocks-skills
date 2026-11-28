---
title: Converting a rendered page to native GenerateBlocks
description: Capture a live page, resolve its CSS per element, emit GenerateBlocks blocks with local styles, then measure and fix theme collisions. Tools in this skill's scripts/.
---

# Converting a rendered page

Use this when an existing page (hand-written HTML/CSS, a page builder, a
custom block) must become native GenerateBlocks blocks that look the same and
stay editable in the block editor. Authoring rules still come from the companion
`generateblocks-layouts` skill (`authoring-contract.md`); the other reference
files named below live there too. This file covers the conversion pipeline.
Commands run from this skill's folder, with the companion installed beside it.

Verified 2026-11-28 on free 2.5 / Pro 2.8: a ~1,400-element page became 1,207
blocks; all blocks valid, the post not dirty on load, and text positions
matching the source at 1440px and 390px.

## Why the rendered page, not the source files

The source of truth is what the browser applied: the final DOM after scripts
ran, every rule that matched each element, and the cascade outcome. Capture it
in a headless browser and resolve the cascade yourself. Converting stylesheet
text rule by rule misses specificity, order, inheritance and media overlaps.

## Pipeline

Requires Python 3 and Playwright (`pip install playwright && playwright install chromium`).

```bash
# 1. Capture the source at desktop and mobile widths
python3 scripts/capture.py --url https://example.com/ --root "main#content" --width 1440 --out cap-1440.json
python3 scripts/capture.py --url https://example.com/ --root "main#content" --width 390  --out cap-390.json
#    pages with <details>: one more capture with every item opened
python3 scripts/capture.py --url https://example.com/ --root "main#content" --width 1440 --open-details --out cap-open-1440.json

# 2. Measurement build: no theme reverts yet
python3 scripts/convert.py --capture cap-1440.json --scope POST_ID --origin https://example.com \
    --align-full --no-revert --out page.html --targets-out targets.json
python3 ../generateblocks-layouts/scripts/preflight.py page.html --id-scope POST_ID
#    write page.html to a draft (mcp-publishing.md), then save the rendered preview HTML as draft.html

# 3. Measure theme CSS that reaches the converted blocks, per width
python3 scripts/theme_measure.py --html draft.html --url https://example.com/preview-path/ \
    --targets targets.json --width 1440 --out theme-1440.json
python3 scripts/theme_measure.py --html draft.html --url https://example.com/preview-path/ \
    --targets targets.json --width 390 --out theme-390.json

# 4. Final build with collisions resolved; keep revert decisions across runs
python3 scripts/convert.py --capture cap-1440.json --live-capture cap-390.json \
    --theme theme-1440.json --theme theme-390.json --reverts-state reverts.json \
    --open-capture cap-open-1440.json \
    --scope POST_ID --origin https://example.com --align-full --out page.html
python3 ../generateblocks-layouts/scripts/preflight.py page.html --id-scope POST_ID
#    write, read back, verify_roundtrip.py, save the new preview as draft.html

# 5. Verify
python3 scripts/posdiff.py --live https://example.com/ --html draft.html \
    --url https://example.com/preview-path/ --sections hero,features,faq --width 1440
#    then run ../generateblocks-layouts/scripts/check_editor.js in the block editor: invalid=[], dirty=false, identical=true
```

`--url` in steps 3 and 5 only needs the site's origin so stylesheets, fonts and
images load as on the real page; the saved HTML is served under it.

Useful options of `convert.py`:

| Option | Use |
|---|---|
| `--section-name ID=NAME` | Name uniqueIds inside the element with that id (default: a slug of each section or top-level id) |
| `--state-capture FILE=SELECTOR` | A capture taken in another page state, e.g. `capture.py --html-attr data-theme=dark`. Rules that match only there become `&:is(SELECTOR *)` branches on the affected blocks, so theme modes keep working. For system dark mode, capture with `--html-attr data-theme= --color-scheme dark` and pass `'html:not([data-theme]),html[data-theme="auto"]'` |
| `--state-base FILE` | The default-state capture taken the same way as the state captures (same URL, same login state); rule numbering must match |
| `--extra-style CLASS=DECLS` | A deliberate addition for source elements with that class, e.g. `more-link=margin-top:32px`; ranks above source rules |
| `--open-capture FILE` | A capture taken with `--open-details`. Rules that match only when `<details>` are open (`details[open] summary`) become `gb-accordion__item-open` states |
| `--shortcode CLASS=TEMPLATE` | Replace a rendered widget (a form, an embed) whose class list contains CLASS with a core Shortcode block; `{attr}` fills from the element, e.g. `my-form=[my_form id="{data-id}"]`. Its internal elements are styled from the wrapper block (`& .field`) |
| `--align-full` | Root gets `align:full`, which lifts the editor's width cap on GB's root wrapper (troubleshooting.md) |
| `--root-tag div` | Templates already provide `<main>`; do not nest a second one |
| `--reverts-state FILE` | Keeps revert decisions sticky; without it, a build measured after reverts drops them again |

## What the converter does

- **Blocks.** Layout tags become Element blocks; tags outside the Element enum
  become `div` with the browser default they lost (for example `display:inline`
  for a span-like wrapper, `margin:1em 40px` for a blockquote). Text-only
  elements become Text blocks with rich text; inline tags outside the rich-text
  allowlist become spans with their defaults restored. Standalone links become
  an Element `a` with child blocks. In flex/grid parents every text node and
  inline element becomes its own block so the item count is preserved.
- **Media.** `img` becomes Media with its src/srcset/sizes. Inline `svg`
  becomes Shape with `display:contents` on the wrapper so the svg stays the flex
  item. CSS mask icons (`mask:url(icon.svg)` on an empty element) are fetched,
  sanitized to the SVG allowlist, recoloured to `currentColor` and placed as Shape.
- **Interactions.** A list of `<details>` becomes a Pro Accordion with
  "Keep multiple items open" on: `summary` becomes the toggle button (browser
  button defaults reset), an empty decorative span in it becomes the toggle
  icon with plus/minus SVGs coloured from the source's `::before`/`::after`
  bars, and the answer goes inside an unstyled accordion-content. An ARIA
  tablist with matching tabpanels becomes Pro Tabs;
  the selected button's extra styles become a `gb-block-is-current` branch and
  hidden panels get the open panel's values (`pro-interactive.md`). Other
  scripted behaviour is not carried.
- **Styles.** Every matching rule is recorded with its media/container query,
  state pseudo-classes, ancestor-state witnesses (`.card:hover .icon`) and
  pseudo-element. Per element and condition the winning declaration is chosen
  by importance, layer, specificity and order, and emitted only where it changes
  the effective value. Base values go on the block, states as `&:hover`,
  ancestor states on the ancestor block (`&:hover .gb-text-{id}`), inline content
  as `& > span:nth-of-type(2)`. Rules that hit every element go once on the root
  as `& *`. Inherited context from outside the root (font, colour, line height,
  root custom properties) is set on the root.
- **Theme collisions** (steps 3-4). Declarations that tie with a theme rule are
  raised with a repeated base class, together with their whole property family
  and every branch; theme-only properties whose computed value differs from the
  source get `revert` (troubleshooting.md, "Theme content styles win").

## Theme modes and colours

The converter never freezes a computed colour: inherited context from outside the
root carries typography only, so text colour keeps following the site theme. Source
colour tokens that a theme mode overrides (`html[data-theme="dark"] .page{--ink:...}`)
need a state capture each; a light-only capture silently drops them. When the source
page has been replaced already, render the original content in a temporary draft and
capture its saved preview with `capture.py --html FILE --url URL`.

## CSSOM traps the capture handles

- `background:var(--x)` plus a longhand override serializes as empty longhands
  in `cssText`; recover the shorthand with `style.getPropertyValue()`.
- Native CSS nesting: child rules are relative (`&`); join them with the parent.
- `:is(:hover, :focus)` in a selector expands to one state rule each.
- `@supports` is evaluated in the capturing browser; `print` media is dropped;
  `:visited` rules are skipped.
- JS state such as `hidden`, `aria-selected` or reveal classes is captured as
  rendered after scrolling. Normalize state that the block runtime will manage.

## Values GenerateBlocks treats differently

- GB 2.5 rewrites every `url()` as `url('...')`. Percent-encode `'` and `"`
  inside data URIs first, or the CSS breaks.
- `@keyframes`, `@font-face` and `@import` cannot live in local styles;
  `animation*` declarations are dropped and marquees render static. Fonts must
  already be loaded by the theme or site.
- Mixed logical/physical longhands for one side resolve alphabetically inside a
  rule; the converter drops whichever loses the source cascade.

## Expect and report

- **Size.** Per-block local styles repeat what one stylesheet shared. Expect
  roughly ten times the source declaration count, 1-2 MB of block markup and a
  few hundred KB of inline CSS for a long page. Shared Global Styles reduce this
  only with the user's opt-in (`styling-scope.md`).
- **Static content.** Server-rendered lists (latest posts, products) become a
  snapshot; rebuild them with the Query block (`query-block.md`) if they must
  stay live. Time-limited sections render whatever was live at capture.
- **Not carried.** Animations, script behaviour other than Pro Tabs, form
  controls (use `--shortcode` or Pro forms), class-toggled dark modes
  (`prefers-color-scheme` media rules are kept).
- **Accessibility.** ARIA and `data-*` attributes are kept in `htmlAttributes`;
  check headings, landmarks and focus styles on the result.
