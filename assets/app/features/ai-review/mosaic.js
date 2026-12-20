/** 批量页只读本屏的详情。摘要不代替同意前的版本复核。 */
import { fetchReviewDetail } from '../../domain/ai-review.js';
import { visualOrder } from './queue-groups.js';

export const pageSize = 12;
export const newMosaic = () => ({ mode: 'grid', page: 0, focus: '', cache: new Map(), labelPages: new Map(), previous: '' });
export function mosaicRows(s) {
  const start = s.batch.page * pageSize;
  // 先分页再分组，加载下一批时新读到的草稿不会挤进早先看过的页面。
  return visualOrder(s.items.slice(start, start + pageSize), 'pending');
}

const entry = row => row.kind === 'draft' || row.tool === 'commit_draft';
const weight = row => entry(row) ? 4 : ({ session: 3, feedback: 3, label_plan: 3, question: 2 })[row.type] || 1;

/** 每行 24 格。首题跨两行时给邻块分配余宽；窄屏改两列，成对配平通栏项。 */
export function mosaicLayout(rows, first) {
  const n = rows.length, layout = rows.map(() => ({ span: 0, tall: false, wide: false }));
  if (!n) return layout;
  const blocks = first?.draft?.blocks || first?.preview?.blocks || [];
  const lead = entry(rows[0]) && blocks.some(block => block.section === '题目' && (block.kind === 'svg' || block.kind === 'image' && block.box));
  if (n % 2 || lead) layout[0].wide = true;
  if (lead && n % 2 === 0) {
    let at = n - 1;
    for (let i = at - 2; i > 0; i -= 2) if (weight(rows[i]) > weight(rows[at])) at = i;
    // 通栏前后均须有偶数个半宽项。
    layout[at].wide = true;
  }
  let i = 0;
  if (lead && n >= 3) {
    const head = n === 3 ? [12, 12, 12] : n === 4 ? [10, 14, 7, 7]
      : n === 6 ? [10, 14, 14] : [8, 9, 7, 7, 9];
    layout[0].tall = true;
    for (const span of head) layout[i++].span = span;
  }
  while (i < n) {
    const count = n - i === 4 ? 2 : Math.min(3, n - i);
    const weights = rows.slice(i, i + count).map(weight);
    const max = Math.max(...weights), varied = max !== Math.min(...weights);
    const extra = weights.indexOf(max);
    for (let j = 0; j < count; j++) {
      layout[i++].span = !varied ? 24 / count : count === 2 ? (j === extra ? 14 : 10) : (j === extra ? 10 : 7);
    }
  }
  return layout;
}

const signature = item => JSON.stringify([item.kind, item.revision, item.status, item.updated_at]);
export function cachedDetail(b, row) {
  const slot = b.cache.get(row.id);
  return slot?.key === signature(row) ? slot : null;
}

/** 队列重排、版本变化、离开页面时丢弃过期响应；同版失败交给用户重试，轮询不反复发请求。 */
export function createMosaicLoader({ state: s, paint, alive, detail = fetchReviewDetail }) {
  const b = s.batch;
  let running = 0;
  const visible = () => alive() && b.explicit && b.stage === 'idle';
  async function read(row, slot) {
    running++;
    try {
      const out = await detail(row.id);
      if (!out.ok) slot.error = out.error || '读取失败';
      else if (out.item?.id !== row.id || out.item.kind !== row.kind || out.item.revision !== row.revision || out.item.status !== row.status)
        slot.error = '提案已变化，请刷新队列';
      else slot.item = out.item;
    } catch (error) { slot.error = error.message || '读取失败'; }
    finally {
      running--;
      if (visible() && b.cache.get(row.id) === slot) paint();
      else if (visible()) sync();
    }
  }
  function sync() {
    if (!alive() || !b.explicit || b.stage === 'running') { b.cache.clear(); return; }
    // 来回核对时保留当前页尺寸和阅读位置。核对与执行独立重读，不使用这个缓存。
    if (!visible()) return;
    b.page = Math.max(0, Math.min(b.page, Math.ceil(s.items.length / pageSize) - 1));
    const focus = b.focus && s.items.find(row => row.id === b.focus);
    if (focus) b.page = Math.floor(s.items.indexOf(focus) / pageSize);
    else b.focus = '';
    const rows = mosaicRows(s);
    for (const id of b.cache.keys()) if (!rows.some(row => row.id === id)) b.cache.delete(id);
    for (const row of focus ? [focus, ...rows] : rows) {
      if (running >= 3) break;
      if (cachedDetail(b, row)) continue;
      const slot = { key: signature(row) };
      b.cache.set(row.id, slot);
      void read(row, slot);
    }
  }
  return sync;
}
