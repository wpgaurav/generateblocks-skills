// Run in the block editor's console (or via browser automation) after the post loads.
// Reports invalid blocks, the dirty flag, and the first block whose re-serialization
// differs from the stored content. Read-only: it changes nothing and saves nothing.
(() => {
  const ed = wp.data.select('core/editor');
  const be = wp.data.select('core/block-editor');
  const all = [];
  const walk = (bs) => bs.forEach((b) => { all.push(b); walk(b.innerBlocks); });
  walk(be.getBlocks());
  const raw = ed.getCurrentPostAttribute('content') || '';
  const now = ed.getEditedPostContent();
  const split = (s) => s.split(/(?=<!-- \/?wp:)/);
  const A = split(raw), B = split(now);
  let first = null, differing = 0;
  for (let i = 0; i < Math.min(A.length, B.length); i++) {
    if (A[i] === B[i]) continue;
    differing++;
    if (!first) {
      let k = 0; while (A[i][k] === B[i][k]) k++;
      first = { chunk: i, stored: A[i].slice(Math.max(0, k - 80), k + 120), editor: B[i].slice(Math.max(0, k - 80), k + 120) };
    }
  }
  return {
    blocks: all.length,
    invalid: all.filter((b) => b.isValid === false).map((b) => [b.name, b.attributes.uniqueId]).slice(0, 10),
    dirty: ed.isEditedPostDirty(),
    identical: raw === now,
    differingChunks: differing,
    first,
  };
})();
