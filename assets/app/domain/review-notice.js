/** 其它页面上的新请求提示：只在待审数增加时出现，多项合并成一张卡片，进入审核中心后收起。 */
import { toast } from '../ui/toast.js';
import { fetchReviewItems, openReview } from './ai-review.js';

const STAY = 24 * 60 * 60 * 1000;   // 不自动消失，由用户关闭或处理完后收起
const short = text => { const line = String(text || '').replace(/\s+/g, ' ').trim(); return line.length > 48 ? `${line.slice(0, 48)}…` : line; };
/** 提示只写一句：一项说内容，多项说数量。 */
export function noticeText(items) {
  if (items.length !== 1) return `有 ${items.length} 项请求等你确认`;
  const [item] = items, body = short(item.excerpt || item.summary);
  return `${item.kind === 'draft' ? '有一道题等你确认' : `${item.label || '有一项请求'}，等你确认`}${body ? `：${body}` : ''}`;
}

export function installReviewNotice({ bus, router, doc = document, notify = toast, read = fetchReviewItems, open = openReview }) {
  let known = null, last = -1, shown = null, waiting = new Map(), turn = 0;
  const away = () => router.current() !== 'ai-review';
  // 对话里已经有确认卡片，不再重复提示。
  const chatting = () => router.current() === 'assistant' || doc.documentElement.dataset.dock === 'open';
  function clear() { turn++; waiting = new Map(); shown?.close(); shown = null; }
  async function update(counts) {
    if (!counts.pending) { known = new Set(); last = 0; clear(); return; }
    if (counts.pending === last) return;
    const mine = ++turn, out = await read({ view: 'pending', limit: 100 });
    if (mine !== turn || !out.ok) return;
    last = counts.pending;
    const items = out.items || [], first = known === null, seen = known || new Set();
    const fresh = items.filter(item => !seen.has(item.id));
    known = new Set(items.map(item => item.id));
    if (!away()) return;
    const before = [...waiting.keys()].join();
    for (const id of [...waiting.keys()]) if (!known.has(id)) waiting.delete(id);
    if (!first) for (const item of fresh) if (!(item.source === 'agent' && chatting())) waiting.set(item.id, item);
    if ([...waiting.keys()].join() === before) return;
    shown?.close(); shown = null;
    const list = [...waiting.values()];
    if (list.length) shown = notify(noticeText(list), { duration: STAY, actions: [{ label: '去看看', onClick() {
      const only = list.length === 1 ? list[0] : null;
      clear(); void open(only?.id || '', { kind: only?.kind === 'draft' ? 'draft' : 'operation' });
    } }] });
  }
  const stops = [bus.on('ai-review:counts', counts => { void update(counts); }),
    bus.on('page:change', () => { if (!away()) clear(); })];
  return () => { stops.forEach(stop => stop()); clear(); };
}
