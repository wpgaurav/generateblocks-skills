// Runs in the source page (capture.py). Returns the DOM under ROOT_SEL (indexed), every CSS
// rule that matches inside it with its state/pseudo/media conditions and ancestor-state
// witnesses, computed values for CVPROPS, and the inherited context outside the root.
([ROOT_SEL, CVPROPS]) => {
  const main = document.querySelector(ROOT_SEL);
  if (!main) throw new Error('root not found: ' + ROOT_SEL);
  const all = [main, ...main.querySelectorAll('*')];
  const idx = new Map(all.map((e, i) => [e, i]));

  // ---------- selector helpers ----------
  const splitTop = (s, sepRe) => {
    const out = []; let depth = 0, q = null, cur = '';
    for (let i = 0; i < s.length; i++) {
      const c = s[i];
      if (q) { cur += c; if (c === '\\') { cur += s[++i] || ''; continue; } if (c === q) q = null; continue; }
      if (c === '"' || c === "'") { q = c; cur += c; continue; }
      if (c === '(' || c === '[') depth++;
      if (c === ')' || c === ']') depth--;
      if (depth === 0 && sepRe.test(c)) { out.push(cur); cur = ''; continue; }
      cur += c;
    }
    out.push(cur);
    return out;
  };
  // complex selector -> [{comb, comp}] (comb before comp)
  const toCompounds = (sel) => {
    const res = []; let depth = 0, q = null, cur = '', comb = ' ', pendingComb = null;
    const flush = () => { if (cur.trim()) { res.push({ comb: pendingComb || ' ', comp: cur.trim() }); pendingComb = null; } cur = ''; };
    for (let i = 0; i < sel.length; i++) {
      const c = sel[i];
      if (q) { cur += c; if (c === '\\') { cur += sel[++i] || ''; continue; } if (c === q) q = null; continue; }
      if (c === '"' || c === "'") { q = c; cur += c; continue; }
      if (c === '(' || c === '[') { depth++; cur += c; continue; }
      if (c === ')' || c === ']') { depth--; cur += c; continue; }
      if (depth === 0 && (c === '>' || c === '+' || c === '~')) { flush(); pendingComb = c; continue; }
      if (depth === 0 && /\s/.test(c)) { if (cur.trim()) { flush(); } continue; }
      cur += c;
    }
    flush();
    if (res.length) res[0].comb = '';
    return res;
  };
  const DYN = [':hover', ':focus-visible', ':focus-within', ':focus', ':active', ':target'];
  const PE = /^::?(before|after|marker|placeholder|selection|first-letter|first-line|backdrop|file-selector-button|-webkit-[a-z-]+|-moz-[a-z-]+)$/;
  // split a compound into tokens: base parts and pseudo tokens (top level)
  const pseudoTokens = (comp) => {
    const toks = []; let i = 0, cur = '';
    while (i < comp.length) {
      const c = comp[i];
      if (c === ':' ) {
        if (cur) { toks.push(cur); cur = ''; }
        let j = i + 1; if (comp[j] === ':') j++;
        while (j < comp.length && /[a-zA-Z0-9_-]/.test(comp[j])) j++;
        if (comp[j] === '(') { let d = 0; for (; j < comp.length; j++) { if (comp[j] === '(') d++; else if (comp[j] === ')') { d--; if (d === 0) { j++; break; } } } }
        toks.push(comp.slice(i, j)); i = j; continue;
      }
      if (c === '[') { let j = comp.indexOf(']', i); cur += comp.slice(i, j + 1); i = j + 1; continue; }
      cur += c; i++;
    }
    if (cur) toks.push(cur);
    return toks;
  };
  // expand top-level :is(:hover,:focus) style alternations of pure dynamic pseudos
  const expandStates = (sel) => {
    const m = sel.match(/:(is|where)\(((?::[a-z-]+\s*,?\s*)+)\)/);
    if (!m) return [sel];
    const alts = m[2].split(',').map(s => s.trim()).filter(Boolean);
    if (!alts.every(a => DYN.includes(a))) return [sel];
    return alts.flatMap(a => expandStates(sel.replace(m[0], a)));
  };
  const analyze = (sel) => {
    const comps = toCompounds(sel);
    const out = comps.map(({ comb, comp }) => {
      const toks = pseudoTokens(comp);
      let base = '', states = [], pe = null;
      for (const t of toks) {
        if (t.startsWith(':')) {
          const name = t.replace(/\(.*$/, '');
          if (DYN.includes(name) && !t.includes('(')) { states.push(t); continue; }
          if (PE.test(t)) { pe = t.startsWith('::') ? t : ':' + t; continue; }
          if (t === ':visited') return null;
          base += t;
        } else base += t;
      }
      return { comb, base: base || '*', states, pe };
    });
    if (out.some(x => x === null)) return null;
    return out;
  };
  const joinStripped = (an, upto) => an.slice(0, upto + 1).map((c, i) => (i ? (c.comb === ' ' ? ' ' : ' ' + c.comb + ' ') : '') + c.base).join('');

  // specificity
  const spec = (sel) => {
    let a = 0, b = 0, c = 0;
    const walk = (s) => {
      for (const { comp } of toCompounds(s)) {
        for (const t of pseudoTokens(comp)) {
          if (t.startsWith('::')) { c++; continue; }
          if (t.startsWith(':')) {
            const name = t.replace(/\(.*$/, '');
            const arg = t.includes('(') ? t.slice(t.indexOf('(') + 1, -1) : '';
            if (name === ':where') continue;
            if (name === ':is' || name === ':not' || name === ':has' || name === ':matches') {
              let best = [0, 0, 0];
              for (const part of splitTop(arg, /,/)) { const s2 = spec(part.trim()); if (cmp(s2, best) > 0) best = s2; }
              a += best[0]; b += best[1]; c += best[2]; continue;
            }
            if (/^:(before|after|first-letter|first-line)$/.test(name)) { c++; continue; }
            b++; continue;
          }
          // base part: ids, classes, attrs, type
          const ids = (t.match(/#[\w-]+/g) || []).length;
          const cls = (t.match(/\.[\w-]+/g) || []).length + (t.match(/\[[^\]]+\]/g) || []).length;
          const typ = /^[a-zA-Z][\w-]*/.test(t) ? 1 : 0;
          a += ids; b += cls; c += typ;
        }
      }
    };
    walk(sel);
    return [a, b, c];
  };
  const cmp = (x, y) => (x[0] - y[0]) || (x[1] - y[1]) || (x[2] - y[2]);

  const parseDecls = (text) => splitTop(text, /;/).map(d => d.trim()).filter(Boolean).map(d => {
    const k = d.indexOf(':'); if (k < 0) return null;
    let prop = d.slice(0, k).trim(), val = d.slice(k + 1).trim(), imp = false;
    if (/!\s*important$/i.test(val)) { imp = true; val = val.replace(/!\s*important$/i, '').trim(); }
    return [prop, val, imp];
  }).filter(Boolean);

  // shorthands with var() serialize as empty longhands; recover the shorthand text
  const declsOf = (style) => {
    const raw = parseDecls(style.cssText);
    const empties = raw.filter(d => d[1] === '');
    if (!empties.length) return raw;
    const shorts = [];
    for (const [p] of empties) {
      const parts = p.split('-');
      for (let k = parts.length - 1; k >= 1; k--) {
        const c = parts.slice(0, k).join('-');
        if (!c) continue;
        const v = style.getPropertyValue(c);
        if (v) { if (!shorts.find(s => s[0] === c)) shorts.push([c, v.trim(), style.getPropertyPriority(c) === 'important']); break; }
      }
    }
    return [...shorts, ...raw.filter(d => d[1] !== '')];
  };
  // ---------- collect rules ----------
  const rules = []; const keyframes = new Set(); const fontFaces = []; const problems = [];
  let order = 0;
  const visit = (list, ctx) => {
    for (const r of list) {
      if (r instanceof CSSImportRule) { try { visit(r.styleSheet.cssRules, ctx); } catch (e) {} continue; }
      if (r instanceof CSSMediaRule) {
        const mt = r.media.mediaText;
        if (/^print$/i.test(mt.trim()) || /\bprint\b/.test(mt) && !/screen|all/.test(mt)) continue;
        visit(r.cssRules, { ...ctx, media: ctx.media ? ctx.media + ' and ' + mt : mt }); continue;
      }
      if (r instanceof CSSSupportsRule) { if (CSS.supports(r.conditionText)) visit(r.cssRules, ctx); continue; }
      if (window.CSSContainerRule && r instanceof CSSContainerRule) { visit(r.cssRules, { ...ctx, container: r.cssText.slice(0, r.cssText.indexOf('{')).trim() }); continue; }
      if (window.CSSLayerBlockRule && r instanceof CSSLayerBlockRule) { visit(r.cssRules, { ...ctx, layer: true }); continue; }
      if (r instanceof CSSKeyframesRule) { keyframes.add(r.name); continue; }
      if (r instanceof CSSFontFaceRule) { fontFaces.push(r.cssText); continue; }
      const isNestedDecls = window.CSSNestedDeclarations && r instanceof CSSNestedDeclarations;
      if (r instanceof CSSStyleRule || isNestedDecls) {
        const o = order++;
        let selText = isNestedDecls ? (ctx.parent || '') : r.selectorText;
        if (!isNestedDecls && ctx.parent) {
          const par = splitTop(ctx.parent, /,/).length > 1 ? ':is(' + ctx.parent + ')' : ctx.parent;
          selText = splitTop(r.selectorText, /,/).map(s => s.trim()).filter(Boolean)
            .map(s => s.includes('&') ? s.split('&').join(par) : par + ' ' + s).join(', ');
        }
        if (!isNestedDecls && r.cssRules && r.cssRules.length) visit(r.cssRules, { ...ctx, parent: selText });
        const decls = declsOf(r.style);
        if (!decls.length || !selText) continue;
        for (const rawSel of splitTop(selText, /,/).map(s => s.trim()).filter(Boolean)) {
          for (const sel of expandStates(rawSel)) {
            const an = analyze(sel);
            if (!an) continue;
            const stripped = joinStripped(an, an.length - 1);
            let matches = [];
            try { matches = [...(main.matches(stripped) ? [main] : []), ...main.querySelectorAll(stripped)].filter(e => idx.has(e)); } catch (e) { problems.push('bad selector: ' + stripped); continue; }
            // ancestors of main (inheritance context)
            let outer = [];
            try { let p = main.parentElement; while (p) { if (p.matches(stripped)) outer.push(p.tagName.toLowerCase()); p = p.parentElement; } } catch (e) {}
            if (!matches.length && !outer.length) continue;
            const subj = an[an.length - 1];
            const stateComps = an.map((c, i) => ({ i, c })).filter(x => x.i < an.length - 1 && x.c.states.length);
            const hits = [];
            for (const e of matches) {
              const witnesses = [];
              if (stateComps.length) {
                // find a witness chain
                const find = (el, k) => {
                  if (!el || !el.matches) return null;
                  let ok; try { ok = el.matches(joinStripped(an, k)); } catch (_) { ok = false; }
                  if (!ok) return null;
                  if (k === 0) return [el];
                  const comb = an[k].comb;
                  const tryEl = (x) => { const w = find(x, k - 1); return w ? [...w, el] : null; };
                  if (comb === '>' ) return tryEl(el.parentElement);
                  if (comb === '+') return tryEl(el.previousElementSibling);
                  if (comb === '~') { let s = el.previousElementSibling; while (s) { const w = tryEl(s); if (w) return w; s = s.previousElementSibling; } return null; }
                  let p = el.parentElement; while (p) { const w = tryEl(p); if (w) return w; p = p.parentElement; } return null;
                };
                const chain = find(e, an.length - 1);
                if (!chain) continue;
                let bad = false;
                for (const { i, c } of stateComps) { const w = chain[i]; if (!idx.has(w)) { bad = true; break; } witnesses.push([idx.get(w), c.states.join('')]); }
                if (bad) { problems.push('state witness outside main: ' + sel); continue; }
              }
              hits.push([idx.get(e), witnesses]);
            }
            rules.push({ o, sel, spec: spec(sel), media: ctx.media || '', container: ctx.container || '', layer: !!ctx.layer,
              self: subj.states.join(''), pe: subj.pe || '', decls, hits, outer });
          }
        }
      }
    }
  };
  for (const sh of document.styleSheets) {
    let list; try { list = sh.cssRules; } catch (e) { problems.push('cross-origin sheet ' + sh.href); continue; }
    const owner = sh.ownerNode;
    // skip header/footer-only styles? keep all; matching decides.
    visit(list, {});
  }

  // ---------- DOM snapshot ----------
  const nodes = all.map((e, i) => {
    const cs = getComputedStyle(e);
    const o = { i, tag: e.tagName.toLowerCase(), attrs: {}, kids: [], text: null };
    for (const a of e.attributes) o.attrs[a.name] = a.value;
    if (e.style && e.style.cssText) o.inline = declsOf(e.style);
    o.display = cs.display;
    o.cv = {}; for (const p of CVPROPS) o.cv[p] = cs.getPropertyValue(p);
    for (const pe of ['::before', '::after']) { const ps = getComputedStyle(e, pe); o.cv[pe + 'content'] = ps.content; o.cv[pe + 'display'] = ps.display; }
    o.cs = { opacity: cs.opacity, transform: cs.transform, visibility: cs.visibility, width: cs.width, height: cs.height, position: cs.position };
    const r = e.getBoundingClientRect(); o.box = [Math.round(r.x), Math.round(r.y + scrollY), Math.round(r.width), Math.round(r.height)];
    const mask = cs.webkitMaskImage || cs.maskImage;
    if (mask && mask.startsWith('url(')) o.mask = mask;
    if (o.tag === 'img') { o.cur = e.currentSrc; }
    if (o.tag === 'svg') { o.svg = e.outerHTML; }
    return o;
  });
  all.forEach((e, i) => {
    for (const ch of e.childNodes) {
      if (ch.nodeType === 1) { if (idx.has(ch)) nodes[i].kids.push(['e', idx.get(ch)]); }
      else if (ch.nodeType === 3) nodes[i].kids.push(['t', ch.nodeValue]);
    }
  });
  // computed inherited context on main's parent
  const pcs = getComputedStyle(main.parentElement);
  const ctxProps = ['font-family','font-size','line-height','color','font-weight','letter-spacing','-webkit-font-smoothing','text-rendering','font-feature-settings','font-variation-settings','font-optical-sizing','background-color'];
  const parentComputed = Object.fromEntries(ctxProps.map(p => [p, pcs.getPropertyValue(p)]));
  const bodyBg = getComputedStyle(document.body).backgroundColor;
  return { nodes, rules, keyframes: [...keyframes], fontFaces, problems: problems.slice(0, 80), parentComputed, bodyBg };
}
