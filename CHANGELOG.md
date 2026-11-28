# Changelog

Notable changes to GenerateBlocks Skills. Entries describe this repository, not
releases of the GenerateBlocks plugins themselves.

## [2026.11.28.3] - 2026-11-28

Dark mode for rendered-page conversions. The converted page from 2026.11.28.2
kept light-mode colours in a dark theme; after this change it matched its
source in light, `data-theme="dark"` and system dark mode (no text or
background colour differences across 172 text runs).

### Added

- `html-to-generateblocks` 2.3.0: `convert.py --state-capture FILE=SELECTOR`
  turns rules that match only in another page state into `&:is(SELECTOR *)`
  branches on the affected blocks, so theme-mode colour tokens survive.
  `--state-base FILE` names the default-state capture to compare against when
  the state captures come from a different URL or login state.
- `convert.py --extra-style CLASS=DECLS` for deliberate additions to source
  elements with a class (ranked above source rules, below inline styles).
- `capture.py --html-attr NAME=VALUE` (set or remove an `<html>` attribute such
  as `data-theme` before capturing), `--color-scheme light|dark`
  (`prefers-color-scheme` emulation), and `--html FILE` (serve saved HTML under
  `--url`, e.g. a logged-in draft preview when the original page is gone).

### Fixed

- The root no longer gets the computed `color` inherited from outside the
  converted element. That value froze one theme mode's text colour; inherited
  context now carries typography only.

### Documentation

- `rendered-page-conversion.md`: the new options and a "Theme modes and
  colours" section on capturing each mode.

## [2026.11.28.2] - 2026-11-28

Findings from converting a second production page (about 600 elements with a
`<details>` FAQ), verified in the native editor (all blocks valid, post not
dirty, byte-identical re-serialization) and against the source at 1440px and
390px.

### Added

- `html-to-generateblocks` 2.2.0: `<details>` lists convert to a Pro Accordion
  with "Keep multiple items open". `summary` becomes the toggle button with
  browser button defaults reset; an empty decorative span in it becomes the
  toggle icon (plus/minus SVGs coloured from the source's `::before`/`::after`
  bars); the answer sits inside an unstyled accordion-content.
- `capture.py --open-details` and `convert.py --open-capture`: rules that match
  only while `<details>` are open become `gb-accordion__item-open` states.
- Preflight warns about Shape SVGs without `xmlns`. One new test.

### Fixed

- The editor re-sanitizes a Shape SVG that has no `xmlns` (reversed attribute
  order, `viewBox` case), so the post opened dirty. The converter now adds
  `xmlns`, and `examples/svg/icons.html` carries it.
- Converted accordions now include the toggle and content `id`s the editor adds
  on load (`gb-accordion-toggle-{id}`, `gb-accordion-content-{id}`).

### Documentation

- Pro Accordion (`pro-interactive.md`): saved classes, editor-added ids, the
  multiple-open attribute, why the content block must stay unstyled (the
  plugin clips it with `max-height:0`), and open-state selectors.
- `block-types.md` and the authoring contract: `xmlns` keeps a Shape SVG as
  written; the old "observed reorder" note was the symptom of a missing `xmlns`.

## [2026.11.28] - 2026-11-28

Findings from converting a long production homepage (about 1,400 elements,
tabs, a shortcode form, mask icons) into native GenerateBlocks with per-block
local styles, verified in the native editor and against the source at 1440px
and 390px (GB 2.5 / Pro 2.8, WordPress 7.1).

### Added

- **Rendered-page conversion** in `html-to-generateblocks` (2.1.0):
  `references/rendered-page-conversion.md` plus `scripts/` — `capture.py`
  (DOM, every matching CSS rule with media/state/ancestor-state/pseudo-element
  conditions, computed values), `convert.py` (per-element cascade resolution,
  per-block local styles, Pro Tabs, mask icons to Shape, `--shortcode` for
  rendered widgets, theme-collision boosts and sticky reverts),
  `theme_measure.py` and `posdiff.py` (text-position drift per section).
  Output is deterministic and every site value is an argument.
- `generateblocks-layouts/scripts/check_editor.js`: reports invalid blocks, the
  dirty flag and the first block whose editor re-serialization differs.
- Preflight checks: sibling blocks without a blank line, empty-valued
  `htmlAttributes`, `#id` selectors in style branches, single quotes inside
  `data:` URIs, and mixed logical/physical side properties. Five new tests.

### Fixed

- Examples: sibling blocks in four files were joined by one newline; native
  serialization uses a blank line, so the editor marked those posts dirty.
- Preflight's class-order check no longer reports the native icon Text outer
  tag (ID class only) or its plain `gb-shape` span as mixed order.

### Documentation

- Authoring contract: blank line between siblings; omit empty-valued attributes
  (except `alt`); never style through `htmlAttributes.id` (the editor does not
  print it); "valid and not dirty" as the editor check; the compiler's
  alphabetical declaration order and logical/physical conflicts; repeating the
  base class for declarations that tie with theme rules, moved as a whole
  property family across every branch.
- Troubleshooting: GB's editor-only `gb-is-root-block` wrapper capped at
  reading width, fixed with a root `align:full`, and the theme `.alignfull`
  side effects that follow; a new "Theme content styles win on the frontend"
  section with the boost/revert method.
- Pro Tabs: saved class pattern, `gb-block-is-current` / `gb-tabs__item-open`
  state styling, why a panel's base style must not set `display`, and
  normalizing scripted tab widgets.
- Publishing: an open editor tab autosaves its stale copy over a scripted draft
  write; writing pages larger than 1 MB.
- Site-specific details in older notes (site names, post IDs, theme file paths,
  live settings) are now generic; the technical findings are unchanged.

## [2026.10.27.2] - 2026-10-27

Findings from rebuilding gauravtiwari.org's Black Friday deals page in native
GenerateBlocks with Pro conditions (GB 2.5.0 / Pro 2.8.0, WordPress 7.1.3).

### Fixed

- `conditions.md`: stored condition types use underscores (`post_meta`,
  `date_time`); hyphenated types always evaluated false. `gbBlockCondition` is a
  string; integer IDs were silently dropped by the editor. Added the stored rule
  shape, `meta_key|value` custom rules, and the loop-context pattern for
  conditioning a card on another record.
- `gb_serialize.ordered()` dropped Pro's injected `gbBlockCondition` and
  `gbBlockConditionInvert`; it now keeps them in native order (before
  `className`) and stringifies the ID. Preflight accepts that order and fails
  integer condition IDs.

### Documentation

- Multi-layer backgrounds: native recompiling drops per-layer size and position,
  so use the `background` shorthand.
- Element `span` and text `dt`/`dd` fail validation (symptoms documented).
- OR'd `meta_query` clauses can make a Query Loop take minutes; time them first.
- gauravtiwari.org template traps: the PBB canvas prints no GB CSS, and the
  `.format` typography margins need a root reset.
- Site Agent: what happens when Application Passwords are disabled, and the
  SSH + WP-CLI fallback for writes.
- Editor vs frontend layout: how to diagnose theme editor CSS that overrides
  block widths in the editor only (gauravtiwari.org's builder-template
  `.wp-block[data-type]{max-width:1920px}`), the `--mw` guard pattern and its two
  traps (inheritance into breakout children, self-reference), and the expected
  differences (conditions show every variant, no `id` on editor wrappers). The
  authoring contract now asks for an editor-vs-frontend layout comparison.

## [2026.10.27] - 2026-10-27

GenerateBlocks 2.5.0 and Pro 2.8.0 stable, verified live through Site Agent.

### Fixed

- `build_css()` now reproduces the native 2.5 Styles Builder byte for byte
  (1,453 generated style objects checked in the live editor, 800 of them from an
  untuned seed). Before, it diverged in four ways:
  - custom properties were lowercased (`--myAccent` became `--my-accent`, broken CSS);
  - `@media` blocks kept authored order instead of merging and sorting mobile-first
    after `@supports`/`@container`;
  - selector branches kept authored order instead of key order;
  - bare `:hover`, `.child` and `[attr]` keys were attached instead of compiled as
    descendants.
  It also now matches native declaration order (shorthand-aware, vendor-prefix
  aware, custom properties kept in place), border/border-radius longhand merging,
  `url('…')` quoting, selector minification and comma-list expansion.
- Recompiled five example blocks whose stored `css` used the pre-2.5 rule order.

### Changed

- Reference source updated to GenerateBlocks 2.5.0 (wordpress.org checksums
  verified); local Pro reference is 2.8.0. Version notes across the skills now
  say 2.5.0 / Pro 2.8.0 instead of the beta pair.
- Documented 2.5 behavior: inline-only local CSS with the removed filters, the
  `generateblocks_default_at_rules` preset filter, the 50-post editor Query
  Loop preview cap, the toolbar Pattern Library entry, escaped-JSON save-gate
  detection, and the fixed compiled at-rule order.
- `mcp-publishing.md` adds Site Agent as a server option with a tested
  read-splice-write-verify workflow, version gating from `site-context`, and the
  saving-account trust rule for dynamic tags.

### Validation

- Native regression fixture `scripts/fixtures/native_css_2_5_0.json` (93 cases)
  plus three new compiler tests; 25 tooling tests pass.
- A 59-block draft of every example saved byte-identical through Site Agent,
  reopened with 0 invalid blocks and no dirty state, and rendered through the
  `generateblocks-inline-css` tag with no per-page CSS file. The draft and
  temporary sessions were removed afterwards.

### Fixed (since 2026.09.20)

- Wrapped the migration guide's `wp_update_post()` and `update_post_meta()`
  calls in `wp_slash()`. Both functions unslash their input, so the documented
  migration, backup and rollback stripped the backslashes from escaped comment
  JSON and broke migrated blocks. The migration now keeps the first original as
  the rollback copy.
- Added the PHP unslash hazard to the MCP publishing guide's transport hazards.

## [2026.09.20] - 2026-09-20

### Fixed

- Corrected the native Text/Headline icon example: preserve separate icon and
  label wrappers, omit the outer plain `gb-text` class, and let HTML-sourced
  fields serialize from the body.
- Clarified inline, synced and registered pattern handling without inferring
  block versions from editor labels or changing shared sources implicitly.
- Added native before/after/icon-only fixtures and preflight regression checks
  for missing label wrappers, conflicting outer classes and incorrect icon order.

### Documentation and validation

- Published the wiki handbook and clarified installation guidance, including the
  released installer's legacy Codex output path.
- 22 tooling tests, seven native icon variants and an embedded-pattern round trip
  passed. The reported customer pattern has not yet been supplied for verification.

## [2026.09.18] - 2026-09-18

Changes since `v2026.09.12`.

### Added

- Guidance tested with GenerateBlocks 2.5.0-beta.1 and Pro 2.8.0-beta.1, covering
  Design Tokens, Style Book, expanded selectors and design-system imports.
- An optional Paper and Ink example kit with explicit opt-in for shared styles
  and tokens, plus local testing fixtures.
- A shared authoring contract and focused HTML, Elementor and Figma conversion
  references. Standalone converter bundles include the layout dependency.
- Random four-digit layout scopes when no WordPress post ID exists. Known post
  IDs remain preferred; fallback scopes never identify REST write targets.
- A preflight check for CSS compiled with the wrong free-block type prefix.
- README project-support links.

### Changed

- GenerateBlocks/Pro and appropriate core blocks are the default authoring
  boundary. External code and other builders require an explicit request.
- Local block styling is the default. Assistants prompt before introducing
  shared Global Styles or Design Tokens and require explicit opt-in.
- Routine supplied-design instructions decreased from 11,446 to 2,019 words
  (82.4%). This measures instruction text, not total token use, cost or latency.
- Detailed references load by task or failure instead of being mandatory for
  every layout. Native validation and stored-content checks remain required.
- Installers include validation scripts; bundles verify their contents against
  source files and provide matching `.zip` and `.skill` archives.
- The tracked free-plugin reference source was updated to GenerateBlocks 2.4.1.

### Fixed

- Guidance that moved supported styling outside GenerateBlocks or left rules
  only in compiled CSS instead of editable block styles.
- Native selector handling, including Pro child prefixes and tested relative
  ancestor-state selectors for the Pro 2.8 beta compiler.
- Missing question and answer padding in bordered accordions/Details. Checks
  cover expanded states, mobile spacing and theme overrides.
- Empty styles/attribute objects that could become arrays during server saves,
  plus literal-backslash serialization.
- Rich-text cloning and decorative markup guidance where valid blocks could
  still lose visible content.
- Border checks that mistook color-mix percentages for border widths.

### Validation

- 15 focused tooling tests pass, including the four-digit fallback and CSS
  owner mismatch regression.
- All four installed skills and standalone bundles match their source files.
- The native About-page test covered responsive styling, dark mode, tab keyboard
  behavior and FAQ disclosure. The later padding fix passed frontend checks;
  the editor canvas could not be inspected visually during that follow-up.

[2026.09.18]: https://github.com/wpgaurav/generateblocks-skills/compare/v2026.09.12...v2026.09.18

[2026.09.20]: https://github.com/wpgaurav/generateblocks-skills/compare/v2026.09.18...v2026.09.20
