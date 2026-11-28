---
title: Troubleshooting Guide
description: Debug recipes, chunking strategies, and error recovery for complex GenerateBlocks layouts.
---

# Troubleshooting Guide

For the **catalog of every recovery cause and its exact fix**, see
`recovery-rules.md`. This file is for debug strategies, chunking, and the
recipes you reach for after a failure.

## When you hit "Attempt Recovery"

1. **Re-read `recovery-rules.md`** — every known cause is in there. Walk
   the §7 pre-flight checklist against your output.
2. **Bisect.** Comment out the back half of the file, save, see if recovery
   still happens. Halve again. The fastest way to find the bad block.
3. **Look at the editor's "click to attempt recovery" diff.** When you click
   the button, the editor shows the block markup it expected vs what's in
   the post. The mismatch is your bug.
4. **Check the JSON `--` escapes first.** This is the most common silent
   failure.
5. **Check `styles`/`css` parity.** A transition, selector, or at-rule in the
   CSS cache needs an equivalent structured styles branch. Repair the pair;
   do not blindly strip valid CSS Mode selectors.
6. **Check selector/at-rule depth.** CSS Mode supports one selector level plus
   one `@media`, `@supports`, or `@container` level. Flatten deeper selectors.

### Solutions

**1. Simplify CSS Attribute**

Split complex CSS into multiple blocks instead of one massive string:

```css
/* Instead of this (500+ chars) */
.gb-element-id{prop1;prop2;prop3;...many more...}.gb-element-id:hover{...}.gb-element-id::before{...}@media{...}

/* Break into smaller chunks by nesting elements */
```

**2. Use Chunked Generation**

For sections with 20+ blocks, generate in chunks:

```
Chunk 1: Section wrapper + header (3-5 blocks)
Chunk 2: First row of cards (4-6 blocks)
Chunk 3: Second row of cards (4-6 blocks)
Chunk 4: Footer/CTA area (2-4 blocks)
```

**3. Escape Special Characters**

In `css` attribute, escape:
- Single quotes: Use `'` not `"`
- Content property: `content:''` or `content:'→'`
- URLs: Encode special characters

**4. Validate JSON Before Output**

Ensure:
- All quotes are properly escaped
- No trailing commas
- Brackets match

---

## Chunking Strategy for Complex Layouts

### Planning Phase

1. **Map the structure** - List all components before coding
2. **Identify nesting levels** - Max 4-5 levels deep
3. **Group related blocks** - Cards, stats, etc.
4. **Estimate block count** - Plan chunks if >20 blocks

### Example: Services Section (50+ blocks)

```
Section: Services
├── Container (sect001)
│   ├── Inner (sect002)
│   │   ├── Trust Block (trust001-trust010) → CHUNK 1
│   │   ├── Header (head001-head003) → CHUNK 2
│   │   └── Grid (grid001) → CHUNK 3 wrapper
│   │       ├── Featured Card (feat001-feat008) → CHUNK 4
│   │       ├── Cards 1-4 (card001-card016) → CHUNK 5
│   │       └── Cards 5-8 (card017-card032) → CHUNK 6
```

### Chunked Output Format

**Chunk 1: Trust Block**
```html
<!-- CHUNK 1: Trust Block -->
<!-- wp:generateblocks/element {"uniqueId":"trust1"...} -->
...
<!-- /wp:generateblocks/element -->
<!-- END CHUNK 1 -->
```

**Chunk 2: Header**
```html
<!-- CHUNK 2: Header -->
<!-- wp:generateblocks/element {"uniqueId":"head1"...} -->
...
<!-- /wp:generateblocks/element -->
<!-- END CHUNK 2 -->
```

### Assembly

After generating all chunks, combine in order with proper nesting.

---

## Common Syntax Errors

### Missing Closing Comments

```html
<!-- WRONG -->
<!-- wp:generateblocks/text {"uniqueId":"txt1"} -->
<p class="gb-text">Text</p>
<!-- Missing closing comment -->

<!-- CORRECT -->
<!-- wp:generateblocks/text {"uniqueId":"txt1"} -->
<p class="gb-text">Text</p>
<!-- /wp:generateblocks/text -->
```

### Mismatched Block Types

```html
<!-- WRONG -->
<!-- wp:generateblocks/element {"uniqueId":"elem1"} -->
<div>Content</div>
<!-- /wp:generateblocks/text -->  <!-- Wrong type -->

<!-- CORRECT -->
<!-- wp:generateblocks/element {"uniqueId":"elem1"} -->
<div>Content</div>
<!-- /wp:generateblocks/element -->
```

### Invalid JSON

```json
// WRONG - trailing comma
{"uniqueId":"id1","styles":{"padding":"1rem",}}

// CORRECT
{"uniqueId":"id1","styles":{"padding":"1rem"}}
```

```json
// WRONG - unescaped quotes in content
{"css":".class{content:"text"}"}

// CORRECT - use single quotes
{"css":".class{content:'text'}"}
```

---

## CSS Debugging

### CSS Not Applying

1. **Check unique ID matches** - Class must match `uniqueId`
2. **Verify minification** - No line breaks in `css` attribute
3. **Check selector format** - `.gb-{type}-{uniqueId}`

```css
/* Element block: */
.gb-element-elem1{...}

/* Text block: */
.gb-text-text1{...}

/* Media block: */
.gb-media-img1{...}

/* Shape block: */
.gb-shape-icon1{...}
```

### Editor layout differs from the frontend

GB compiles block CSS for the editor as `.editor-styles-wrapper .gb-element-x`
(specificity 0,2,0). A theme or plugin editor stylesheet that targets every
`.wp-block` with more specificity beats it there and nowhere else, because
frontend markup has no `.wp-block` class. Typical symptom: sections stretch full
width and headings sit hard left in the editor while the frontend is centered.

1. In the editor canvas iframe (`iframe[name=editor-canvas]`), compare the
   block's computed `max-width`/`margin` with the frontend, and list every rule
   that matches it (`el.matches(rule.selectorText)` across
   `document.styleSheets`).
2. Prefer fixing the source rule: scope a full-width-template rule to top-level
   blocks, e.g. `.is-root-container > .wp-block`, rather than every nested block.
3. When the theme can't change, add a guard on the layout's root element that
   ties the theme's specificity and loads later, and pass each block's own value
   through a custom property, for example
   `'& .wp-block[data-type]': {'maxWidth': 'var(--mw, none)'}` plus
   `'--mw': '<same value as maxWidth>'` on every block or branch that sets
   `maxWidth`. Custom properties inherit, so give a wider breakout child
   (such as a table inside a reading-width column) its own `--mw`, and never
   set `--mw` from a branch whose value already reads `var(--mw…)`; a
   self-reference makes every block's max-width `none`.

4. **The cap sits on GB's own editor wrapper.** In the editor, every top-level
   GenerateBlocks block is wrapped in `div.wp-block.gb-is-root-block`. A theme
   rule such as `.editor-styles-wrapper .wp-block{max-width:var(--content-width)}`
   caps that wrapper, so the whole layout renders at reading width in the editor
   only. Block styles cannot reach a parent, and the `--mw` guard above does not
   apply to it. Give the layout's root element `"align":"full"` with
   `"className":"gb-element alignfull"` (HTML class `gb-element-{id} gb-element
   alignfull`); the wrapper then becomes `alignfull` and spans the canvas. Then
   check the frontend for the theme's own `.alignfull` rules, which now apply to
   the root and everything inside it (see the next section).

Expected editor differences, not bugs: Pro Conditions are evaluated only at
render time, so the editor shows every conditional variant at once; and
`htmlAttributes.id` is not printed on the editor wrapper (find blocks by class
or text there).

### Theme content styles win on the frontend

Symptom: the editor looks right, but on the frontend paragraphs, list items or
headings gain bottom margins, images gain a radius, or spacing drifts a few
pixels per item. Themes style post content through a wrapper class, e.g.
`.content :where(p, ul, li)` or `.alignfull img`. A `:where()` rule weighs
(0,1,0), exactly like `.gb-text-{id}`, and the theme stylesheet usually loads
after GenerateBlocks' inline CSS, so the theme wins every tie.

1. Measure before fixing. On the rendered page, list the theme rules that match
   each block (`el.matches(rule.selectorText)` across non-GenerateBlocks sheets)
   and compare computed values with the source. The html-to-generateblocks
   skill's `scripts/theme_measure.py` does this for a whole page.
2. Declared by the block, lost to the theme: raise only those declarations with
   a branch that repeats the base class, `&.gb-element` / `&.gb-text` /
   `&.gb-media` / `&.gb-shape` (0,2,0). Move the full property family together
   (shorthand, longhands, logical equivalents) and repeat the boost in every
   `@media` and state branch that sets the same property; otherwise the boosted
   base outranks the responsive value.
3. Not declared by the block, added by the theme: set the property to `revert`
   in the block's (boosted) styles, so it falls back to the browser default as
   it did on the source page. Only revert properties whose computed value
   actually differs, and decide from a build that contains no reverts yet:
   once reverts are in place the difference disappears from the measurement,
   and a second pass would drop them again.
4. A full-width root (`alignfull`) inherits the theme's `.alignfull` rules too,
   commonly `position:relative`, a high `z-index`, and an `.alignfull img`
   radius/width. Revert or override them on the root and on the images.

The layout-level reset in `field-notes.md` §7 (`--mbe`) is the lighter option
for a hand-built page with a few text blocks; per-declaration boosts suit
conversions where every block already carries resolved values.

### Hover Not Working

1. Put the transition in base `styles` and the state under `&:hover` or
   `&:focus-visible`.
2. Compile those same branches into `css`; a CSS-only hover is not durable.
3. Parent-hover, child, and pseudo-element behavior is valid when represented
   as one structured selector such as `&:hover > .child` or `&::after`.
4. Do not depend on hover for access to mobile content.

### Responsive Not Working

1. **Check breakpoint order** - Desktop first, then tablet, then mobile
2. **Verify the installed query** - native Mobile is `@media (max-width:767px)`
3. **Check both `styles` and `css`** - the at-rule belongs in both layers
4. **Inspect specificity before `!important`** - fix ownership/order first

---

## Dynamic Data Failures (2.4+ security model)

Free GB 2.4 added a capability-based security model for dynamic tags. Three
new failure recipes (full model: `dynamic-tags.md` §10):

### Every dynamic tag on a page renders empty

1. Check who last saved the post. If they lack `unfiltered_html` /
   `manage_options`, the post is taint-flagged
   (`_generateblocks_untrusted_dynamic_content` meta) and ALL its dynamic
   tags render empty on the frontend.
2. Fix: re-save the post from a trusted (admin) account — the flag clears.
3. To widen who counts as trusted, use the
   `generateblocks_user_can_author_dynamic_data` filter.

### Save rejected (403) when pasting markup with tags

The save gate blocks untrusted users from saving content that **adds**
dynamic tags. Paste and save with a trusted account; removing existing tags
is always allowed.

### Tag inside an event-handler attribute renders empty

2.4 strips dynamic tags from `on*` attributes (`onclick`, ...) and `srcdoc`.
Don't put tags there — move the logic to real attributes or CSS.

---

## Nesting Issues

### Maximum Nesting Depth

Keep nesting to 4-5 levels max:

```
section (1)
  └── container (2)
        └── grid (3)
              └── card (4)
                    └── content (5) ← MAX
```

### Breaking Deep Nesting

Instead of:
```html
<section>
  <div>
    <div>
      <div>
        <div>
          <div>Content</div>  <!-- Too deep -->
        </div>
      </div>
    </div>
  </div>
</section>
```

Flatten structure:
```html
<section>
  <div class="container">
    <div class="grid">
      <div class="card">Content</div>
    </div>
  </div>
</section>
```

---

## Performance Issues

### Too Many Blocks

**Symptoms:** Slow editor, lag when editing

**Solutions:**
1. Combine related text into single blocks
2. Use reusable patterns/synced patterns
3. Consider query loops for repeated content

### Large CSS Strings

**Symptoms:** Large page size, slow rendering

**Solutions:**
1. Remove redundant properties
2. Use shorthand CSS (`padding` instead of `padding-top/right/bottom/left`)
3. Extract common styles to global classes

---

## Validation Checklist

Before finalizing complex layouts:

- [ ] All blocks have unique IDs
- [ ] All opening comments have matching closings
- [ ] JSON is valid (no trailing commas, proper escaping)
- [ ] CSS selectors match unique IDs
- [ ] Media queries are in correct order
- [ ] Nesting depth ≤ 5 levels
- [ ] No orphaned blocks (all within containers)

---

## Quick Fixes

### Block Not Rendering

```html
<!-- Check: Is content between comments? -->
<!-- wp:generateblocks/text {"uniqueId":"txt1"} -->
<p class="gb-text gb-text-txt1">Content HERE</p>
<!-- /wp:generateblocks/text -->
```

### Styles Not Applying

```html
<!-- Check: Does class match uniqueId? -->
<!-- wp:generateblocks/element {"uniqueId":"box1","css":".gb-element-box1{...}"} -->
<div class="gb-element-box1 gb-element">...</div>  <!-- box001 matches -->
<!-- /wp:generateblocks/element -->
```

### Hover Breaking Layout

Hover states and transitions belong in the `styles` object and the compiled
`css` cache. CSS Mode supports pseudo-elements and parent/child selectors as
one-level structured branches. If the cache contains a state that `styles`
does not, the next editor save can remove it.

---

## Getting Help

If issues persist:

1. **Test single block** - Isolate the problematic block
2. **Validate JSON** - Use online JSON validator
3. **Check browser console** - Look for JS errors
4. **Compare with working example** - Use examples folder as reference
