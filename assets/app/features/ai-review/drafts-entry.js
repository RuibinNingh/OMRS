/** 自动录入草稿：读取候选与换候选任务；换候选进行中时轮询，完成后重读草稿。 */
import { get, post } from '../../core/api.js';
import { publishDraftChange } from '../../domain/drafts.js';

export function createDraftEntry(state, { isAlive, paint, loadDetail, showError }) {
  let timer = null, request = 0;
  const switching = rows => rows.some(item => item.kind === 'switch' && ['queued', 'running'].includes(item.status));
  async function load(id) {
    clearTimeout(timer);
    const mine = ++request;
    const [candidates, items] = await Promise.all([get(`/api/entry/candidates?draft_id=${encodeURIComponent(id)}`), get(`/api/entry/items?draft_id=${encodeURIComponent(id)}`)]);
    if (!isAlive() || mine !== request || state.draft?.id !== id) return;
    const before = state.entry?.draftId === id && switching(state.entry.items);
    const rows = items.ok ? items.data.items : [];
    state.entry = { draftId: id, revision: state.draft.revision, candidates: candidates.ok ? candidates.data.candidates : [],
      current: candidates.ok ? candidates.data.current : state.draft.entry?.candidate_index, items: rows };
    paint();
    if (switching(rows)) timer = setTimeout(() => void load(id), 1500);
    else if (before) {
      publishDraftChange([id]);
      if (!state.dirty && !state.busy) await loadDetail(id, { force: true });
    }
  }
  async function change(index) {
    const draft = state.draft;
    if (!draft || draft.source_channel !== 'entry' || state.busy || ['done', 'discarded'].includes(draft.status)) return false;
    if (state.dirty) { state.message = '请先保存或放弃本地修改，再换作业帮结果。'; paint(); return false; }
    state.busy = true; paint();
    try {
      const result = await post('/api/entry/switch', { draft_id: draft.id, expected_revision: draft.revision, candidate_index: Number(index) });
      if (!isAlive()) return false;
      if (!result.ok) return showError(result, '换候选');
      state.message = '已开始换成新的结果，完成后自动刷新草稿。';
    } finally { state.busy = false; }
    await load(draft.id);
    return true;
  }
  return { change, stop: () => clearTimeout(timer),
    sync(draft) {
      if (draft?.source_channel !== 'entry') { state.entry = null; clearTimeout(timer); }
      else if (state.entry?.draftId !== draft.id || state.entry.revision !== draft.revision) void load(draft.id);
    },
    refresh() { if (state.draft?.source_channel === 'entry') void load(state.draft.id); } };
}
