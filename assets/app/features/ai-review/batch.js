/** 批量审核只编排现有 CAS 接口；选择冻结版本，逐项读取真实结果。 */
import { post } from '../../core/api.js';
import { imageValue } from '../../core/uploads.js';
import { cropDataUrl } from '../../domain/image-crop/crop.js';
import { fetchReviewDetail, fetchReviewItems, decideReview } from '../../domain/ai-review.js';
import { imageUrl } from './drafts-state.js';
import { itemLabel, reviewStatus } from './state.js';
import { batchUnavailable, destructive, targetKeys } from './operation-meta.js';
import { newMosaic } from './mosaic.js';

export const newBatchState = () => ({ ...newMosaic(), selected: [], stage: 'idle', entries: [], results: [], error: '', progress: 0, acknowledged: false, expanded: [], explicit: false });
export const batchBusy = b => ['selecting', 'preparing', 'running'].includes(b?.stage);
const freeze = item => ({ id: item.id, kind: item.kind, revision: item.revision, label: itemLabel(item),
  shortLabel: ({ question: '改题', draft: '新题', feedback: '反馈', session: '计划', label_plan: '标记', problem: '问题与错因' })[item.type] });
const completed = new Set(['applied', 'done', 'unchanged']);
const waiting = new Set(['approved', 'applying', 'running']);
const sameItem = (selected, item) => item?.id === selected.id && item.kind === selected.kind;

export function batchResult(selected, item, error = '') {
  const state = item?.status;
  return { ...selected, status: state || 'unknown', completed: completed.has(state), waiting: waiting.has(state),
    message: error || (item ? reviewStatus(item) : '结果暂时无法核实，请重新读取后处理') };
}
async function commitDraft(item) {
  const crops = {};
  for (const row of item.draft.blocks || []) {
    if (row.kind !== 'image' || !row.box) continue;
    const { x, y, w, h } = row.box;
    if (x === 0 && y === 0 && w === 1 && h === 1) continue;
    crops[row.id] = await imageValue(await cropDataUrl({ id: row.image_sha }, row.box, 'image/png', .92, imageUrl(row.image_sha)), 'draft');
  }
  const out = await post('/api/drafts/commit', { id: item.id, revision: item.revision, crops });
  return out.ok && out.data?.draft ? { ok: true, item: { ...item, status: out.data.draft.status, draft: out.data.draft } }
    : { ok: false, error: out.error?.message || '草稿入库结果不完整' };
}

export function createBatchReview({ state: s, paint, guard, alive, afterRun, filters,
  detail = fetchReviewDetail, list = fetchReviewItems, decide = decideReview, commit = commitDraft }) {
  const b = s.batch;
  let disposed = false;
  const active = () => !disposed && alive();
  function reset() { if (batchBusy(b)) return; Object.assign(b, newBatchState()); }
  function changed() { b.stage = 'idle'; b.entries = []; b.results = []; b.error = ''; b.acknowledged = false; paint(); }
  function toggle(id, checked) {
    if (b.stage !== 'idle') return;
    const item = s.items.find(row => row.id === id);
    if (checked && (!item || batchUnavailable(item) || b.selected.some(row => row.id === id))) return;
    b.selected = b.selected.filter(row => row.id !== id);
    if (checked) b.selected.push(freeze(item));
    changed();
  }
  function loaded(checked, rows = s.items) {
    if (b.stage !== 'idle') return;
    const items = rows.filter(item => !batchUnavailable(item) && !destructive(item));
    const ids = new Set(items.map(item => item.id));
    const existing = new Set(b.selected.map(row => row.id));
    if (checked) b.selected.push(...items.filter(row => !existing.has(row.id)).map(freeze));
    else b.selected = b.selected.filter(row => !ids.has(row.id));
    changed();
  }
  async function all() {
    if (b.stage !== 'idle' || !await guard() || !active() || batchBusy(b)) return;
    const captured = { ...filters(), view: 'pending', snapshot: 1 };
    b.stage = 'selecting'; b.error = ''; paint();
    const rows = new Map(b.selected.map(row => [row.id, row]));
    try {
      const out = await list(captured);
      if (!active()) return;
      if (!out.ok) { b.error = `读取全部筛选结果失败：${out.error}；原选择保留。`; return; }
      if (out.has_more || !Array.isArray(out.items)) throw new Error('选择快照不完整，原选择保留');
      for (const item of out.items) if (!batchUnavailable(item) && !destructive(item) && !rows.has(item.id)) rows.set(item.id, freeze(item));
      b.selected = [...rows.values()];
    } catch (error) { b.error = error.message || '读取队列失败，原选择保留。'; }
    finally { if (active()) { b.stage = 'idle'; paint(); } }
  }
  async function prepare() {
    if (b.stage !== 'idle' || !b.selected.length || !await guard() || !active() || batchBusy(b)) return;
    b.stage = 'preparing'; b.entries = []; b.results = []; b.error = ''; b.progress = 0; b.acknowledged = false; b.expanded = []; paint();
    try {
      for (const selected of [...b.selected]) {
        const out = await detail(selected.id);
        if (!active()) return;
        const item = out.ok && sameItem(selected, out.item) ? out.item : null;
        const error = !item ? out.error || '未读到所选提案，请重新核对' : item.revision !== selected.revision ? '提案版本已变化，请重新核对并勾选' : batchUnavailable(item, true);
        b.entries.push({ selected, item, error, dangerous: !!item && (destructive(item) || item.tool === 'suspend_question') });
        b.progress++; paint();
      }
      if (b.entries.length <= 6) b.expanded = b.entries.map(row => row.selected.id);
      b.stage = 'confirm';
    } catch (error) { b.stage = 'idle'; b.error = error.message || '核对失败，未执行任何写入。'; }
    paint();
  }
  async function run() {
    if (b.stage !== 'confirm' || s.dirty || !b.entries.some(row => !row.error)
      || b.entries.some(row => !row.error && row.dangerous) && !b.acknowledged) return;
    if (!await guard() || !active() || b.stage !== 'confirm') return;
    b.stage = 'running'; b.results = []; b.progress = 0; paint();
    const touched = new Set();
    try {
      for (const entry of b.entries) {
        if (!active()) break;
        const selected = entry.selected;
        let result;
        try {
          if (entry.error) result = batchResult(selected, null, entry.error);
          else if (targetKeys(entry.item).some(key => touched.has(key))) result = batchResult(selected, null, '与本批前项影响同一对象，请核对最新内容后处理');
          else {
            const current = await detail(selected.id);
            if (!active()) break;
            if (!current.ok || !sameItem(selected, current.item)) result = batchResult(selected, null, current.error || '未读到所选提案，未提交');
            else if (current.item.revision !== selected.revision) result = batchResult(selected, null, '提案版本已变化，未同意新版本');
            else if (batchUnavailable(current.item, true)) result = batchResult(selected, current.item, batchUnavailable(current.item, true));
            else {
              const out = current.item.kind === 'draft' ? await commit(current.item) : await decide(selected.id, selected.revision, 'approve');
              if (!active()) break;
              // 写响应丢失或尚未返回实际终态时只读核对，不自动重发批准。
              const verified = !out.ok || waiting.has(out.item?.status) ? await detail(selected.id) : out;
              const item = verified.ok ? verified.item : out.ok ? out.item : null;
              result = batchResult(selected, item, out.warning || (!item ? out.error || verified.error : ''));
              if (result.completed || result.waiting || !item) targetKeys(entry.item).forEach(key => touched.add(key));
            }
          }
        } catch (error) { result = batchResult(selected, null, `结果需核对：${error.message || error}`); targetKeys(entry.item || {}).forEach(key => touched.add(key)); }
        b.results.push(result); b.progress++;
        if (result.completed || result.waiting) b.selected = b.selected.filter(row => row.id !== selected.id);
        paint();
      }
    } finally { if (active()) { b.stage = 'results'; paint(); await afterRun(); } }
  }
  async function refreshResults() {
    if (batchBusy(b) || b.stage !== 'results') return;
    for (let i = 0; i < b.results.length; i++) {
      const row = b.results[i];
      if (!row.waiting) continue;
      const out = await detail(row.id);
      if (!active()) return;
      if (out.ok && b.results[i] === row) b.results[i] = batchResult(row, out.item);
    }
    paint();
  }
  return { toggle, loaded, all, prepare, run, reset, refreshResults,
    acknowledge(value) { if (b.stage === 'confirm') { b.acknowledged = value; paint(); } },
    cancel() { if (!batchBusy(b)) { b.focus = ''; changed(); } },
    clear() { if (!batchBusy(b)) { b.selected = []; changed(); } },
    dispose() { disposed = true; },
  };
}
