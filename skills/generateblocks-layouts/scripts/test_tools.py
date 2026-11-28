#!/usr/bin/env python3
"""Focused tests for GenerateBlocks serialization and preflight tooling."""

from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest

from gb_serialize import (
    build_css,
    make_layout_id,
    make_unique_id,
    normalize_at_rule,
    ordered,
    serialize_attrs,
)


HERE = Path(__file__).resolve().parent
PREFLIGHT = HERE / 'preflight.py'
ICON_FIXTURES = json.loads((HERE / 'fixtures/text-icons.json').read_text())


class SerializerTests(unittest.TestCase):
    def test_layout_scope_uses_real_post_or_four_digit_fallback(self):
        self.assertEqual(make_layout_id(1234567), 1234567)
        scope = make_layout_id()
        self.assertTrue(1000 <= scope <= 9999)
        self.assertEqual(make_unique_id('hero', scope, 1), f'hero-{scope}-1')
        self.assertEqual(make_unique_id('faq', scope, 2), f'faq-{scope}-2')
        occupied = set(range(1000, 10000)) - {5824}
        self.assertEqual(make_layout_id(used_ids=occupied), 5824)
        with self.assertRaises(ValueError):
            make_layout_id(used_ids=range(1000, 10000))
        for invalid in (0, -1, True, '42'):
            with self.subTest(post_id=invalid), self.assertRaises(ValueError):
                make_layout_id(invalid)

    def test_post_scoped_id(self):
        self.assertEqual(make_unique_id('hero', 42, 3, 'a'), 'hero-42-3a')
        with self.assertRaises(ValueError):
            make_unique_id('hero', 42, 0)
        with self.assertRaises(ValueError):
            make_unique_id('Hero', 42, 1)

    def test_wordpress_string_substitutions(self):
        raw = serialize_attrs({
            'uniqueId': 'hero-42-1',
            'styles': {'color': 'var(--ink)'},
            'htmlAttributes': {'href': 'https://example.com/?a=1&b=2'},
            'content': '<span title="x">A</span>',
        })
        self.assertIn(r'\u002d\u002dink', raw)
        self.assertIn(r'\u0026b=2', raw)
        self.assertIn(r'\u003cspan', raw)
        self.assertIn(r'\u0022x\u0022', raw)
        self.assertNotIn('var(--ink)', raw)

    def test_css_mode_selector_and_at_rule_compile(self):
        styles = {
            'display': 'grid',
            'gap': '2rem',
            'gridTemplateColumns': 'repeat(3, minmax(0, 1fr))',
            'transition': 'background-color .2s ease',
            '&:hover': {'backgroundColor': '#fff'},
            '@media (max-width: 767px)': {
                'gap': '1rem',
                'gridTemplateColumns': '1fr',
                '&:focus-visible': {'outline': '2px solid currentColor'},
            },
        }
        css = build_css('.gb-element-grid-42-1', styles)
        self.assertEqual(
            css,
            '.gb-element-grid-42-1{display:grid;gap:2rem;grid-template-columns:repeat(3,minmax(0,1fr));transition:background-color .2s ease}'
            '.gb-element-grid-42-1:hover{background-color:#fff}'
            '@media (max-width:767px){.gb-element-grid-42-1{gap:1rem;grid-template-columns:1fr}.gb-element-grid-42-1:focus-visible{outline:2px solid currentColor}}',
        )

    def test_literal_backslashes_survive_wordpress_71_encoding(self):
        attrs = {'css': r'.icon::before{content:"\e9d9"}', 'path': r'C:\kit\file'}
        encoded = serialize_attrs(attrs)
        self.assertEqual(json.loads(encoded), attrs)
        self.assertIn(r'\u005c', encoded)
        self.assertNotIn(chr(92) * 2, encoded)

    def test_at_rule_inside_selector(self):
        css = build_css('.gb-element-card-42-1', {
            '&:hover': {
                'color': 'red',
                '@media (max-width:767px)': {'color': 'inherit'},
            },
        })
        self.assertEqual(
            css,
            '.gb-element-card-42-1:hover{color:red}'
            '@media (max-width:767px){.gb-element-card-42-1:hover{color:inherit}}',
        )

    def test_matches_native_2_5_compiler_fixture(self):
        fixture = json.loads((Path(__file__).parent / 'fixtures' / 'native_css_2_5_0.json').read_text(encoding='utf-8'))
        for case in fixture['cases']:
            with self.subTest(case=case['name']):
                self.assertEqual(build_css(case['selector'], case['styles']), case['css'])

    def test_native_2_5_ordering_rules(self):
        css = build_css('.gb-element-x', {
            '@media (max-width:767px)': {'gap': '1rem'},
            '@supports (display:grid)': {'display': 'grid'},
            '@media (min-width:1025px)': {'gap': '3rem'},
            '&:hover': {'color': 'red'},
            '&:focus-visible': {'color': 'navy'},
            '--brandAccent': '#c00',
            'color': 'var(--brandAccent)',
        })
        self.assertEqual(
            css,
            '.gb-element-x{--brandAccent:#c00;color:var(--brandAccent)}'
            '.gb-element-x:focus-visible{color:navy}.gb-element-x:hover{color:red}'
            '@supports (display:grid){.gb-element-x{display:grid}}'
            '@media (min-width:1025px){.gb-element-x{gap:3rem}}'
            '@media (max-width:767px){.gb-element-x{gap:1rem}}',
        )

    def test_pro_condition_attributes_keep_native_order_and_string_type(self):
        attrs = ordered('element', {'className': 'gb-element', 'gbBlockConditionInvert': True, 'gbBlockCondition': 1186935,
                                    'css': '', 'uniqueId': 'x-1234-1', 'tagName': 'div'})
        self.assertEqual(list(attrs), ['uniqueId', 'tagName', 'css', 'gbBlockCondition', 'gbBlockConditionInvert', 'className'])
        self.assertEqual(attrs['gbBlockCondition'], '1186935')

    def test_bare_selector_keys_are_descendants(self):
        css = build_css('.gb-text-x', {':hover': {'color': 'red'}, '.gb-shape svg': {'width': '1em'}})
        self.assertEqual(css, '.gb-text-x .gb-shape svg{width:1em}.gb-text-x :hover{color:red}')

    def test_rejects_unsupported_depth_and_at_rule(self):
        with self.assertRaises(ValueError):
            normalize_at_rule('@keyframes pulse')
        with self.assertRaises(ValueError):
            build_css('.gb-element-x', {'&:hover': {'> span': {'color': 'red'}}})


class PreflightTests(unittest.TestCase):
    def block_markup(self, border='1px solid #ddd'):
        uid = make_unique_id('card', 42, 1)
        styles = {
            'border': border,
            'borderRadius': '.75rem',
            'transition': 'border-color .2s ease',
            '&:hover': {'borderColor': '#111'},
            '@media (max-width:767px)': {'borderRadius': '.5rem'},
        }
        attrs = ordered('element', {
            'uniqueId': uid,
            'tagName': 'article',
            'styles': styles,
            'css': build_css(f'.gb-element-{uid}', styles),
            'className': 'gb-element',
        })
        return (
            '<!-- wp:generateblocks/element ' + serialize_attrs(attrs) + ' -->\n'
            f'<article class="gb-element-{uid} gb-element"></article>\n'
            '<!-- /wp:generateblocks/element -->\n'
        )

    def run_preflight(self, markup, *extra):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'section.html'
            target.write_text(markup, encoding='utf-8')
            return subprocess.run(
                [sys.executable, str(PREFLIGHT), str(target), '--post-id', '42', *extra],
                text=True,
                capture_output=True,
                check=False,
            )

    def test_pro_condition_reference_must_be_string(self):
        good = self.block_markup().replace('"className":"gb-element"', '"gbBlockCondition":"77","className":"gb-element"', 1)
        self.assertEqual(self.run_preflight(good).returncode, 0, self.run_preflight(good).stdout)
        bad = good.replace('"gbBlockCondition":"77"', '"gbBlockCondition":77')
        result = self.run_preflight(bad)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('gbBlockCondition stored as a string', result.stdout)

    def test_valid_css_mode_markup_passes(self):
        result = self.run_preflight(self.block_markup())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_native_text_icon_fixtures_pass(self):
        for case in ICON_FIXTURES['cases']:
            with self.subTest(case=case['name']):
                result = self.run_preflight(case['serialized'], '--id-scope', '4821')
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_broken_published_icon_example_is_rejected(self):
        result = self.run_preflight(ICON_FIXTURES['brokenExample'], '--id-scope', '4821')
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('icon label requires a direct span.gb-text wrapper', result.stdout)
        self.assertIn('outer gb-text class', result.stdout)

    def test_missing_icon_label_wrapper_is_rejected(self):
        source = ICON_FIXTURES['cases'][0]['serialized']
        broken = source.replace('<span class="gb-text">Fast delivery</span>', 'Fast delivery')
        self.assertNotEqual(source, broken)
        result = self.run_preflight(broken, '--id-scope', '4821')
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('icon label requires a direct span.gb-text wrapper', result.stdout)

    def test_incorrect_icon_order_is_rejected(self):
        source = ICON_FIXTURES['cases'][1]['serialized']
        broken = source.replace('"iconLocation":"after"', '"iconLocation":"before"')
        self.assertNotEqual(source, broken)
        result = self.run_preflight(broken, '--id-scope', '4821')
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('saved icon order does not match iconLocation', result.stdout)

    def test_icon_only_with_saved_label_is_rejected(self):
        source = ICON_FIXTURES['cases'][0]['serialized']
        end = source.index(' -->')
        start = source.index('{')
        attrs = json.loads(source[start:end])
        attrs['iconOnly'] = True
        broken = source[:start] + serialize_attrs(ordered('text', attrs)) + source[end:]
        result = self.run_preflight(broken, '--id-scope', '4821')
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('iconOnly must not render label content', result.stdout)

    def test_icon_in_json_cannot_replace_html_source(self):
        source = ICON_FIXTURES['cases'][-1]['serialized']
        end = source.index(' -->')
        start = source.index('{')
        attrs = json.loads(source[start:end])
        attrs['icon'] = '<svg viewBox="0 0 24 24"></svg>'
        broken = source[:start] + serialize_attrs(ordered('text', attrs)) + source[end:]
        result = self.run_preflight(broken, '--id-scope', '4821')
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('icon must be present in the saved HTML', result.stdout)

    def test_standalone_shape_and_legacy_headline_are_not_text_icons(self):
        from preflight import text_icon_issues
        source = '<!-- wp:generateblocks/shape {"uniqueId":"icon-4821-9"} --><span class="gb-shape"><svg></svg></span><!-- /wp:generateblocks/shape -->'
        source += '<!-- wp:generateblocks/headline {"uniqueId":"old"} --><h2 class="gb-headline"><span class="gb-icon">Icon</span>Label</h2><!-- /wp:generateblocks/headline -->'
        self.assertEqual(text_icon_issues(source), [])

    def test_preflight_accepts_fallback_layout_scope(self):
        scope = make_layout_id()
        markup = self.block_markup().replace('card-42-1', f'card-{scope}-1')
        result = self.run_preflight(markup, '--id-scope', str(scope))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_wrong_css_owner_is_caught_even_when_markup_is_valid(self):
        markup = self.block_markup()
        end = markup.index(' -->')
        # Reproduce an Element answer compiled with a Text selector. The saved
        # HTML class is still correct, so native block validation can pass.
        markup = markup[:end].replace('.gb-element-card-42-1', '.gb-text-card-42-1') + markup[end:]
        result = self.run_preflight(markup)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('compiled CSS block-type prefix mismatch', result.stdout)

    def test_css_can_target_a_child_with_another_block_type(self):
        attrs = ordered('element', {
            'uniqueId': 'card-42-1', 'tagName': 'div',
            'styles': {'& .gb-text-label-42-2': {'color': 'red'}},
            'css': '.gb-element-card-42-1 .gb-text-label-42-2{color:red}',
            'className': 'gb-element',
        })
        markup = '<!-- wp:generateblocks/element ' + serialize_attrs(attrs) + ' -->\n<div class="gb-element-card-42-1 gb-element"></div>\n<!-- /wp:generateblocks/element -->'
        result = self.run_preflight(markup)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_color_mix_percentage_is_not_a_border_width(self):
        result = self.run_preflight(self.block_markup('1px solid color-mix(in oklch, var(--ink) 88%, transparent)'))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_empty_attributes_are_caught_before_server_save(self):
        markup = self.block_markup().replace(',"className":', ',"htmlAttributes":{},"className":')
        result = self.run_preflight(markup)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('explicit empty htmlAttributes', result.stdout)

    def test_unused_styles_omitted_and_wrong_shapes_rejected(self):
        for value, expected in [(None, 0), ({}, 1), ([], 1)]:
            with self.subTest(styles=value):
                attrs = {'uniqueId': 'card-42-1', 'tagName': 'div', 'className': 'sample'}
                if value is not None:
                    attrs['styles'] = value
                markup = '<!-- wp:generateblocks/element ' + serialize_attrs(ordered('element', attrs)) + ' -->\n<div class="sample"></div>\n<!-- /wp:generateblocks/element -->'
                result = self.run_preflight(markup)
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                if value is not None:
                    self.assertIn('styles', result.stdout)

    def element_markup(self, styles, html_attributes=None, sequence=1):
        uid = make_unique_id('card', 42, sequence)
        values = {'uniqueId': uid, 'tagName': 'div', 'styles': styles,
                  'css': build_css(f'.gb-element-{uid}', styles)}
        attrs_html = ''
        if html_attributes:
            values['htmlAttributes'] = html_attributes
            attrs_html = ''.join(f' {k}="{v}"' for k, v in html_attributes.items())
        values['className'] = 'gb-element'
        attrs = ordered('element', values)
        return (
            '<!-- wp:generateblocks/element ' + serialize_attrs(attrs) + ' -->\n'
            f'<div class="gb-element-{uid} gb-element"{attrs_html}></div>\n'
            '<!-- /wp:generateblocks/element -->'
        )

    def test_sibling_blocks_need_a_blank_line(self):
        first = self.element_markup({'color': '#111'}, sequence=1)
        second = self.element_markup({'color': '#222'}, sequence=2)
        tight = self.run_preflight(first + '\n' + second + '\n')
        self.assertEqual(tight.returncode, 0, tight.stdout)
        self.assertIn('sibling block seams without one blank line', tight.stdout)
        native = self.run_preflight(first + '\n\n' + second + '\n')
        self.assertIn('sibling blocks separated by a blank line', native.stdout)

    def test_empty_valued_html_attribute_warns(self):
        result = self.run_preflight(self.element_markup({'color': '#111'}, {'inert': '', 'role': 'list'}) + '\n')
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('empty-valued htmlAttributes', result.stdout)

    def test_id_selector_branch_fails_but_not_boost(self):
        bad = self.run_preflight(self.element_markup({'#hero &': {'color': '#111'}, '& #intro': {'color': '#222'}}) + '\n')
        self.assertEqual(bad.returncode, 1, bad.stdout)
        self.assertIn('styles branches selecting by #id', bad.stdout)
        boost = self.run_preflight(self.element_markup({'&:not(#x)': {'color': '#111'}}) + '\n')
        self.assertNotIn('styles branches selecting by #id (want 0) ->', boost.stdout)

    def test_single_quote_inside_data_uri_fails(self):
        svg = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg'%3E%3C/svg%3E"
        bad = self.run_preflight(self.element_markup({'backgroundImage': f'url("{svg}")'}) + '\n')
        self.assertEqual(bad.returncode, 1, bad.stdout)
        self.assertIn('single quote inside a data: URI', bad.stdout)
        good = self.run_preflight(self.element_markup({'backgroundImage': 'url("' + svg.replace("'", '%27') + '")'}) + '\n')
        self.assertEqual(good.returncode, 0, good.stdout)

    def test_shape_svg_without_xmlns_warns(self):
        uid = make_unique_id('icon', 42, 1)
        attrs = ordered('shape', {'uniqueId': uid, 'className': 'gb-shape'})
        def shape(svg_open):
            return ('<!-- wp:generateblocks/shape ' + serialize_attrs(attrs) + ' -->\n'
                    f'<span class="gb-shape">{svg_open}<path d="M5 12h14"></path></svg></span>\n'
                    '<!-- /wp:generateblocks/shape -->\n')
        bare = self.run_preflight(shape('<svg viewBox="0 0 24 24">'))
        self.assertIn('Shape SVGs without xmlns', bare.stdout)
        good = self.run_preflight(shape('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'))
        self.assertIn('Shape SVGs carry xmlns', good.stdout)

    def test_mixed_logical_and_physical_sides_warn(self):
        result = self.run_preflight(self.element_markup({'marginBlockEnd': '1rem', 'marginBottom': '0'}) + '\n')
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('logical and physical properties for the same side', result.stdout)

    def test_thick_rounded_surface_fails_without_exception(self):
        result = self.run_preflight(self.block_markup('2px solid #111'))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('rounded surfaces with border >=2px', result.stdout)

        allowed = self.run_preflight(
            self.block_markup('2px solid #111'), '--allow-thick-rounded'
        )
        self.assertEqual(allowed.returncode, 0, allowed.stdout + allowed.stderr)


if __name__ == '__main__':
    unittest.main()
