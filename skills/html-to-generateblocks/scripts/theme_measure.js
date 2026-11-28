// Runs in the rendered draft (theme_measure.py). For each converted block: the non-GenerateBlocks
// rules that match it (max specificity per property) and computed values for comparison.
(args) => {
  const [targets, CVPROPS] = args;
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


  const parseDecls = (text) => splitTop(text, /;/).map(d => d.trim()).filter(Boolean).map(d => { const k = d.indexOf(':'); return k < 0 ? null : d.slice(0, k).trim(); }).filter(Boolean);
  const tmap = new Map();
  for (const [i, sel] of targets) { try { const e = document.querySelector(sel); if (e) tmap.set(e, i); } catch (_) {} }
  const out = {};
  const visit = (list, parent, media) => {
    for (const r of list) {
      if (r instanceof CSSMediaRule) { if (/^print$/.test(r.media.mediaText.trim())) continue; if (!matchMedia(r.media.mediaText).matches) continue; visit(r.cssRules, parent, r.media.mediaText); continue; }
      if (r.cssRules && !(r instanceof CSSStyleRule)) { visit(r.cssRules, parent, media); continue; }
      if (!(r instanceof CSSStyleRule)) continue;
      let selText = r.selectorText;
      if (parent) selText = splitTop(selText, /,/).map(s => s.trim()).map(s => s.includes('&') ? s.split('&').join(':is(' + parent + ')') : ':is(' + parent + ') ' + s).join(', ');
      if (r.cssRules && r.cssRules.length) visit(r.cssRules, selText, media);
      const props = parseDecls(r.style.cssText).filter(p => !p.startsWith('--'));
      if (!props.length) continue;
      for (const raw of splitTop(selText, /,/).map(s => s.trim()).filter(Boolean)) {
        for (const sel of expandStates(raw)) {
          const an = analyze(sel); if (!an) continue;
          if (an.slice(0, -1).some(c => c.states.length)) continue;
          const subj = an[an.length - 1];
          const stripped = an.map((c, i) => (i ? (c.comb === ' ' ? ' ' : ' ' + c.comb + ' ') : '') + c.base).join('');
          let els; try { els = document.querySelectorAll(stripped); } catch (_) { continue; }
          const sp = spec(sel);
          for (const e of els) {
            if (!tmap.has(e)) continue;
            const key = tmap.get(e) + '|' + subj.states.join('') + '|' + (subj.pe || '');
            const o = (out[key] = out[key] || {});
            for (const p of props) { const prev = o[p]; if (!prev || cmp(sp, prev[0]) > 0) o[p] = [sp, sel.slice(0, 80)]; }
          }
        }
      }
    }
  };
  for (const sh of document.styleSheets) {
    const own = sh.ownerNode; const id = (own && own.id) || ''; const href = sh.href || '';
    if (/generateblocks/.test(id) || /generateblocks/.test(href) || /admin-bar/.test(id + href)) continue;
    let list; try { list = sh.cssRules; } catch (_) { continue; }
    visit(list, null, '');
  }
  const cv = {};
  for (const [e, i] of tmap) { const cs = getComputedStyle(e); const o = {}; for (const p of CVPROPS) o[p] = cs.getPropertyValue(p);
    for (const pe of ['::before', '::after']) { const ps = getComputedStyle(e, pe); o[pe + 'content'] = ps.content; o[pe + 'display'] = ps.display; } cv[i] = o; }
  return { rules: out, cv };
}