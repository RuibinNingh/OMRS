/** 审核中心控制器：服务器拥有操作状态，本地表单独立保存并保护未提交修改。 */
import { morph } from '../../core/dom.js';
import { get, post } from '../../core/api.js';
import { activeEntry } from './entry-view.js';
import { requestId } from '../../core/request-id.js';
import { confirm, dialog } from '../../ui/dialog.js';
import { openMenu } from '../../ui/menu.js';
import { toast } from '../../ui/toast.js';
import { fetchReviewItems, fetchReviewDetail, updateReview, decideReview, openReview, currentReviewCounts, refreshReviewCounts } from '../../domain/ai-review.js';
import { reloadData } from '../../domain/data.js';
import { invalidateQuestions } from '../../domain/question/index.js';
import { viewQ } from '../../domain/question/modal.js';
import { refreshSessions } from '../../domain/sessions.js';
import { notifyHistoryChanged } from '../../domain/history.js';
import { selectedDraftId } from '../../domain/drafts.js';
import { createDrafts } from './drafts.js';
import { draftActions } from './draft-actions.js';
import { editableValues, editedValue, changedPatch, changesOf, mergePage, isPending } from './state.js';
import { editLabelPlan, isLabelPlan } from './label-plan-state.js';
import { labelRevertPreview, revertLabelPlan } from '../../domain/ai-review.js';
import { reviewView } from './view.js';
import { confirmDraftCleanup, requestDraftCleanup } from './maintenance.js';
import { reviewFilters, pendingDraftQueue } from './queue.js';
import { createBatchReview, newBatchState, batchBusy } from './batch.js';
import { mosaicActions, mosaicNavigation } from './mosaic-navigation.js';
import { visualOrder } from './queue-groups.js';
import { bindReviewKeys } from './keyboard.js';
import { loadQuestions } from './focus-context.js';
import { suggestion } from './change-view.js';
import { STATUS_LABELS } from './state.js';

let controller = null;
export function createReviewController(root, ctx, options = {}) {
  const query = new URLSearchParams(options.embedded ? '' : location.hash.split('?')[1] || '');
  const s = { view: 'pending', source: query.get('source') || '', type: query.get('type') || '', status: '',
    range: ['1', '7', '30'].includes(query.get('range')) ? query.get('range') : '', items: [], loaded: false,
    listError: '', hasMore: false, nextOffset: 0, loadingMore: false, selectedId: null, item: null,
    detailLoading: false, detailError: '', counts: currentReviewCounts(), original: {}, edited: {},
    labelPage: 0, revertPreview: null, revertRequest: null, editing: false, dirty: false, busy: false, error: '', note: '', mobileDetail: false, queueOpen: false, filtersOpen: false, questions: new Map(), embedded: !!options.embedded, batch: newBatchState(), fieldEditing: null };
  let alive = true, ready = false, listRequest = 0, detailRequest = 0, poll = null, draft = null;
  const settled = new Set();   // 刚处理完的编号；迟到的旧列表不能把它重新打开
  const order = () => visualOrder(s.items, s.view);
  const paint = () => {
    if (!alive) return;
    mosaic.sync();
    morph(root, reviewView(s));
    const selectAll = root.querySelector('[data-change="ai-review.batchVisible"]');
    if (selectAll) selectAll.indeterminate = selectAll.dataset.partial === 'true';
  };
  const syncTarget = () => {
    if (options.embedded) return;
    const query = new URLSearchParams();
    if (s.batch.explicit) query.set('batch', '1');
    for (const key of ['type', 'source', 'range']) if (s[key]) query.set(key, s[key]);
    if (s.selectedId) query.set(s.item?.kind === 'draft' ? 'draft' : 'operation', s.selectedId);
    ctx.router.replaceQuery?.(query.toString());
  };
  const batch = createBatchReview({ state: s, paint, guard, alive: () => alive, filters: () => reviewFilters(s),
    async afterRun() {
      if (!alive) return;
      await Promise.all([load(), refreshReviewCounts(), reloadData(), refreshSessions()]);
      invalidateQuestions(); notifyHistoryChanged('ai-review'); ctx.bus.emit('catalog:refresh');
      if (draft && !draft.state.dirty) await draft.reload();
      else if (s.selectedId && !s.dirty) await readDetail(s.selectedId, { refresh: true });
    } });
  const mosaic = mosaicNavigation({ root, state: s, batch, guard, paint, alive: () => alive, select, load, syncTarget, openNext,
    closeDetail() {
      detailRequest++; stopDraft(); s.selectedId = null; s.item = null; s.detailLoading = false; s.detailError = '';
      s.mobileDetail = false; s.editing = false; s.queueOpen = false; s.fieldEditing = null;
    } });
  function setItem(item) {
    const fresh = s.item?.id !== item.id || s.item.revision !== item.revision;
    if (s.item?.id !== item.id) { s.labelPage = 0; s.revertPreview = null; s.revertRequest = null; s.fieldEditing = null; }
    s.item = item; s.original = editableValues(item); s.edited = structuredClone(s.original);
    s.dirty = false; s.error = ''; s.note = ''; s.detailError = ''; s.detailLoading = false; paint();
    if (fresh && isPending(item)) {
      const into = s.questions = new Map();
      void loadQuestions(item, { into, paint, alive: () => alive && s.questions === into });
    }
  }
  function stopDraft() { draft?.dispose(); draft = null; }
  function schedule() {
    if (poll) clearTimeout(poll);
    if (!alive || document.hidden) return;
    poll = setTimeout(async () => {
      if (!alive) return;
      if (batchBusy(s.batch)) { schedule(); return; }
      await load();
      if (draft) { if (!draft.state.busy && !draft.state.job) await draft.reload({ changedIds: null }); }
      else if (s.item && !s.dirty && !s.busy) await readDetail(s.item.id, { refresh: true });
      await batch.refreshResults();
      schedule();
    }, 2500);
  }
  async function guard() {
    if (batchBusy(s.batch)) return false;
    if (draft) return draft.guard();
    if (s.busy) return false;
    if (!s.dirty) return true;
    let action = 'discard';
    const out = await dialog({ title: '提案有未保存修改', hint: '选择如何处理当前修订。',
      okText: '放弃修改并离开', cancelText: '留在当前', danger: true,
      onOk: async () => action !== 'save' || await save(),
      onOpen(el) {
        el.querySelector('[data-dialog-ok]')?.addEventListener('click', event => { if (event.isTrusted) action = 'discard'; });
        const button = document.createElement('button'); button.type = 'button'; button.className = 'ui-btn ui-btn--primary'; button.textContent = '保存并离开';
        button.addEventListener('click', () => { action = 'save'; el.querySelector('[data-dialog-ok]')?.click(); });
        el.querySelector('.ui-dialog__foot')?.prepend(button);
      } });
    if (out.ok && action === 'discard') { s.edited = structuredClone(s.original); s.dirty = false; }
    return out.ok;
  }
  async function load(more = false) {
    if (options.embedded) return true;
    if (more && (!s.hasMore || s.loadingMore)) return false;
    if (!more && s.loadingMore) return false;
    const mine = ++listRequest; s.loadingMore = more;
    const filters = reviewFilters(s);
    const target = more ? 30 : Math.max(30, s.items.length); let out, rows = [], offset = more ? s.nextOffset : 0;
    do {
      out = await fetchReviewItems({ ...filters, offset });
      if (!alive || mine !== listRequest) return false;
      if (!out.ok) break;
      rows = mergePage(rows, out.items || []); offset = out.next_offset || 0;
    } while (!more && out.has_more && rows.length < target && offset > 0);
    if (!alive || mine !== listRequest) return false;
    if (!more) {
      // 录入任务读取失败不影响审核队列；保留上次结果。
      const tasks = await get('/api/entry/items');
      if (!alive || mine !== listRequest) return false;
      if (tasks.ok) s.entryTasks = activeEntry(tasks.data?.items);
    }
    s.loaded = true; s.loadingMore = false;
    if (out.ok) { s.items = more ? mergePage(s.items, rows) : rows; s.total = out.total; s.hasMore = Boolean(out.has_more); s.nextOffset = out.next_offset || 0; s.listError = ''; }
    else s.listError = out.error;
    paint(); void openNext(); return out.ok;
  }
  /** 没有正在看的请求时，直接打开排在最前的一项；正在看的内容不会被新请求换掉。 */
  async function openNext() {
    // 处理完一项后草稿列表曾读取失败；恢复后接着打开下一项。
    if (draft && s.item?.id === null && !draft.state.listError && !draft.state.busy) { stopDraft(); s.item = null; }
    if (!alive || !ready || options.embedded || s.view !== 'pending' || s.batch.explicit || s.selectedId || s.item || s.busy || draft) return;
    const next = order().find(row => !settled.has(row.id));
    if (next) await select(next.id);
  }
  function release() {
    settled.add(s.selectedId); detailRequest++;
    s.selectedId = null; s.item = null; s.editing = false; s.error = ''; s.note = ''; syncTarget(); paint();
  }
  async function readDetail(id, { refresh = false } = {}) {
    const mine = ++detailRequest;
    if (!refresh) { s.detailLoading = true; s.detailError = ''; paint(); }
    const out = await fetchReviewDetail(id);
    if (!alive || mine !== detailRequest || s.selectedId !== id || refresh && (s.dirty || s.busy)) return false;
    if (!out.ok) {
      s.detailLoading = false;
      if (s.item) s.error = `详情刷新失败：${out.error}；保留当前内容。`; else s.detailError = out.error;
      paint(); return false;
    }
    if (out.item?.kind === 'draft' && ['done', 'discarded'].includes(out.item.status)
      && (s.view !== 'records' || s.status !== out.item.status)) {
      s.view = 'records'; s.status = out.item.status; void load();
    }
    setItem(out.item);
    if (out.item?.kind === 'draft' && !draft) {
      draft = createDrafts(root, ctx, { embedded: true, single: options.embedded, isActive: () => alive,
        filterQueue: () => pendingDraftQueue(reviewFilters(s)),
        onPendingQueue() { if (s.view !== 'pending') { s.view = 'pending'; s.status = ''; void load(); } },
        onQueueError() { s.selectedId = null; s.item = { kind: 'draft', id: null }; syncTarget(); paint(); },
        onSelection(value) {
          if (!alive) return;
          if (!value) { s.mobileDetail = false; stopDraft(); release(); void openNext(); return; }
          s.selectedId = value.id; s.item = { ...(s.items.find(row => row.id === value.id) || {}), id: value.id, kind: 'draft', draft: value, status: value.status }; syncTarget(); paint();
        } });
      await draft.enter(id);
    }
    return true;
  }
  async function select(id) {
    if (!id || s.batch.explicit) return;
    s.queueOpen = false;
    if (id === s.selectedId) {
      s.mobileDetail = true; paint();
      if (s.view === 'records' && matchMedia('(max-width: 760px)').matches) root.querySelector('.arv-mobile-back button')?.focus({ preventScroll: true });
      return;
    }
    if (!await guard()) { paint(); return; }
    stopDraft(); s.selectedId = id; s.item = null; s.editing = false; s.mobileDetail = true;
    await readDetail(id);
    if (!alive) return;
    syncTarget();
    if (options.embedded || !matchMedia('(max-width: 1160px)').matches) return;
    if (s.view === 'pending') window.scrollTo({ top: 0, behavior: 'instant' });
    else if (matchMedia('(max-width: 760px)').matches) root.querySelector('.arv-mobile-back button')?.focus({ preventScroll: true });
  }
  async function maintenance(anchor) {
    if (s.busy || draft?.state.busy) return;
    const action = await openMenu(anchor, [...(s.view === 'pending' ? [{ value: 'filter', label: s.filtersOpen ? '收起筛选' : '筛选' }] : []),
      { value: 'reload', label: '刷新' }, { value: 'cleanup', label: '清理过期草稿' }], { label: '更多操作' });
    if (!alive) return;
    if (action === 'filter') { s.filtersOpen = !s.filtersOpen; paint(); return; }
    if (action === 'reload') { await refresh(); return; }
    if (action !== 'cleanup' || !await confirmDraftCleanup()) return;
    s.busy = true; paint();
    try {
      const { result, summary } = await requestDraftCleanup();
      if (alive) toast(result.ok ? summary : `清理失败：${result.error?.message || result.data?.msg || '请求失败'}`, { kind: result.ok ? 'info' : 'error' });
    } finally { s.busy = false; paint(); }
  }
  async function filter(key, value) {
    if (s[key] === value || !await guard()) { paint(); return; }
    batch.reset(); stopDraft(); detailRequest++; s[key] = value; s.selectedId = null; s.item = null;
    s.editing = false; s.mobileDetail = false; s.queueOpen = false; s.loaded = false; s.items = []; syncTarget(); paint();
    await load();
  }
  async function clearFilters() { for (const key of ['source', 'type', 'range']) await filter(key, ''); }
  async function refresh() {
    if (batchBusy(s.batch)) return;
    await load(); await refreshReviewCounts();
    if (draft) await draft.reload(); else if (s.selectedId && !s.dirty) await readDetail(s.selectedId, { refresh: true });
  }
  function field(key, value) {
    if (!isPending(s.item) || s.busy || batchBusy(s.batch) || !Object.hasOwn(s.original, key)) return;
    const kind = changesOf(s.item).find(row => row.field === key)?.kind;
    s.edited[key] = editedValue(s.original[key], value, kind);
    s.dirty = Object.keys(changedPatch(s.original, s.edited)).length > 0; s.error = ''; s.note = ''; paint();
  }
  function labelField(kind, id, field, value) {
    if (!isPending(s.item) || !isLabelPlan(s.item) || s.busy) return;
    s.edited = editLabelPlan(s.edited, kind, id, field, value);
    s.dirty = Object.keys(changedPatch(s.original, s.edited)).length > 0; s.error = ''; paint();
  }
  async function labelCross(id, enabled) {
    if (s.dirty || s.busy) return;
    labelField('definition', id, 'enabled', enabled);
    if (await save()) { s.editing = true; paint(); }   // 还在「改一下」里，继续勾选其余项
  }
  async function labelRevert() {
    if (s.busy || !isLabelPlan(s.item)) return;
    s.busy = true; s.error = ''; paint();
    const out = await labelRevertPreview(s.item.id);
    if (!alive) return;
    s.busy = false;
    if (out.conflicts) { s.revertPreview = out; s.revertRequest = requestId(); }
    else s.error = out.error || '撤销预览读取失败';
    paint();
  }
  async function labelRevertConfirm() {
    if (s.busy || !s.revertPreview?.ok) return;
    s.busy = true; s.error = ''; paint();
    const out = await revertLabelPlan(s.item.id, s.revertPreview.inverse_digest, s.revertRequest);
    if (!alive) return;
    s.busy = false;
    if (out.ok) {
      s.revertPreview = { ok: false, conflicts: ['本批已整批撤销；原始历史保留。'] };
      s.note = '整批撤销已完成。';
      await reloadData(); invalidateQuestions(); notifyHistoryChanged('label-plan'); ctx.bus.emit('catalog:refresh');
    } else s.error = `撤销未执行：${out.error}。请重新预览。`;
    paint();
  }
  async function save() {
    if (!s.item || s.busy || batchBusy(s.batch) || !isPending(s.item)) return false;
    if (!s.dirty) return true;
    s.busy = true; s.error = ''; paint();
    const id = s.item.id, out = await updateReview(id, s.item.revision, changedPatch(s.original, s.edited));
    if (!alive || s.selectedId !== id) return false;
    s.busy = false;
    if (out.ok) { setItem(out.item); s.note = '修订已保存，请核对新的影响预览。'; s.editing = false; void load(); }
    else s.error = `保存失败：${out.error}；本地修改已保留。`;
    paint(); return out.ok;
  }
  async function decide(decision) {
    if (!isPending(s.item) || s.busy || batchBusy(s.batch) || s.detailError || s.error.startsWith('详情刷新失败')) return;
    if (decision === 'approve' && s.item.tool === 'create_question_workflow' && s.item.preview?.draft?.status === 'cropping') return;
    if (s.dirty && (decision !== 'approve' || isLabelPlan(s.item))) { s.error = '请先保存或放弃人工修订。'; paint(); return; }
    if (decision === 'reject' && !await confirm('拒绝这项写入提案？', { okText: '拒绝', danger: true })) return;
    // 有本地修订时先按 CAS 保存为新版本，只批准保存后服务端返回的版本。
    if (s.dirty && !await save()) return;
    const rows = order(), at = rows.findIndex(row => row.id === s.selectedId);
    const following = [...rows.slice(at + 1), ...rows.slice(0, Math.max(0, at)).reverse()].map(row => row.id);
    s.busy = true; s.error = ''; paint(); const id = s.item.id;
    const out = await decideReview(id, s.item.revision, decision);
    if (!alive || s.selectedId !== id) return;
    s.busy = false;
    if (out.ok) {
      setItem(out.item); s.note = decision === 'approve' ? '决定已送达，执行结果以当前状态为准。' : '已拒绝。';
      await Promise.all([load(), refreshReviewCounts(), reloadData(), refreshSessions()]);
      invalidateQuestions(); notifyHistoryChanged('ai-review'); ctx.bus.emit('catalog:refresh');
      // 正常结束才自动打开下一项；失败、部分成功等留在当前详情供核对。
      const finished = ['applied', 'success', 'approved', 'unchanged', 'rejected'].includes(out.item?.status);
      const next = following.find(value => s.items.some(row => row.id === value));
      if (finished && !options.embedded && alive && s.selectedId === id) {
        toast(`${out.item.label || '写操作'}：${STATUS_LABELS[out.item.status] || out.item.status}`, { kind: decision === 'approve' ? 'ok' : 'info' });
        if (next) { settled.add(id); await select(next); } else { release(); await openNext(); }
        return;
      }
    } else s.error = `未执行：${out.error}。请刷新详情后核对，原提案保留。`;
    paint();
  }
  async function workflowRefresh() {
    if (s.busy || s.dirty || !isPending(s.item) || s.item.tool !== 'create_question_workflow') return;
    const { id, revision } = s.item;
    s.busy = true; paint();
    const out = await updateReview(id, revision, { refresh_draft: true });
    if (!alive || s.selectedId !== id) return;
    s.busy = false;
    if (out.ok) setItem(out.item);
    else s.error = out.error;
    paint();
  }
  function fieldSet(key, value) {
    if (!isPending(s.item) || s.busy || batchBusy(s.batch) || !Object.hasOwn(s.original, key)) return;
    s.edited[key] = structuredClone(value);
    s.dirty = Object.keys(changedPatch(s.original, s.edited)).length > 0; s.error = ''; s.note = ''; paint();
  }
  async function step(delta) {
    if (s.batch.explicit) return mosaic.step(delta);
    const rows = order(), at = rows.findIndex(row => row.id === s.selectedId);
    const next = rows[at < 0 ? 0 : at + Number(delta)];
    if (next && !s.busy) await select(next.id);
  }
  function beforeUnload(event) { if (s.dirty || draft?.state.dirty || batchBusy(s.batch)) { event.preventDefault(); event.returnValue = ''; } }
  function disclosure(event) {
    const el = event.target;
    if (el.matches?.('.arv-trace')) s.traceOpen = el.open;
    if (!el.dataset?.batchEntry || !el.isConnected || s.batch.stage !== 'confirm') return;
    const id = el.dataset.batchEntry;
    if (s.batch.expanded.includes(id) === el.open) return;
    s.batch.expanded = s.batch.expanded.filter(value => value !== id);
    if (el.open) s.batch.expanded.push(id);
    paint();
  }
  const stops = [ctx.router.setLeaveGuard(guard), ctx.bus.on('ai-review:counts', counts => { s.counts = counts; paint(); }),
    ctx.bus.on('ai-review:changed', async () => { if (batchBusy(s.batch)) return; await load(); if (draft) { if (!draft.state.busy && !draft.state.job) await draft.reload(); } else if (s.item && !s.dirty && !s.busy) await readDetail(s.item.id, { refresh: true }); }),
    ctx.bus.on('drafts:counts', counts => { if (draft) { draft.state.counts = counts; draft.paint(); } })];
  function focus() { if (!document.hidden) { void load(); schedule(); } else if (poll) clearTimeout(poll); }
  window.addEventListener('focus', focus); document.addEventListener('visibilitychange', focus); window.addEventListener('beforeunload', beforeUnload);
  function outside(event) { if (s.queueOpen && !event.target.closest?.('.arv-focus-nav')) { s.queueOpen = false; paint(); } }
  root.addEventListener('toggle', disclosure, true); document.addEventListener('pointerdown', outside);
  const offKeys = options.embedded ? () => {} : bindReviewKeys({ step, decide, editor: () => draft, item: () => s.item, busy: () => s.busy || s.batch.explicit || batchBusy(s.batch),
    back: () => { if (s.queueOpen) { s.queueOpen = false; paint(); return true; } if (!s.batch.explicit || !s.batch.focus || s.batch.stage !== 'idle') return false; mosaic.focus(''); return true; } });
  if (query.get('batch') === '1' && !query.has('operation') && !query.has('draft')) s.batch.explicit = true;
  paint();
  void load().then(() => { if (!alive || s.batch.explicit) return; ready = true; const id = options.id || query.get('draft') || query.get('operation'); if (id) void select(id); else if (s.type === 'draft' && s.items.length) void select(s.items.find(row => row.id === selectedDraftId())?.id || s.items[0].id); else void openNext(); });
  schedule();
  return { state: s, toggleQueue() { s.queueOpen = !s.queueOpen; paint(); }, openPage: route => ctx.router.go(route), openDraft: id => options.embedded ? select(id) : openReview(id, { kind: 'draft' }), editor: () => draft, guard, select, filter, field, save, decide, maintenance, workflowRefresh,
    batch, mosaic,
    labelField, labelCross, labelRevert, labelRevertConfirm, labelPage(page) { s.labelPage = Math.max(0, Number(page) || 0); paint(); },
    refresh, clearFilters, next: async () => { if (s.busy || !await guard()) return; release(); await openNext(); },
    retry: () => { if (!s.dirty) void readDetail(s.selectedId, { refresh: Boolean(s.item) }); }, more: () => load(true),
    async entryTask(kind, id) {
      const out = await post(`/api/entry/${kind}`, { id });
      if (!alive) return;
      if (!out.ok) toast(`${kind === 'retry' ? '重试' : '忽略'}失败：${out.error?.message || '请求失败'}`, { kind: 'danger' });
      await load(); draft?.entryRefresh?.();
    },
    back() { s.mobileDetail = false; paint(); root.querySelector(`.arv-row[data-arg="${CSS.escape(s.selectedId || '')}"]`)?.focus(); },
    edit() { s.editing = !s.editing; paint(); },
    step, fieldEdit(key) { s.fieldEditing = s.fieldEditing === key ? null : key; paint(); root.querySelector(`.arv-change[data-field="${CSS.escape(key)}"] .arv-change-edit :is(textarea, input, select)`)?.focus(); },
    fieldReject(key) { const change = changesOf(s.item).find(row => row.field === key); if (change) fieldSet(key, change.before); },
    fieldRestore(key) { const value = suggestion(s.item, key); if (value !== undefined) fieldSet(key, value); },
    discardEdits() { s.edited = structuredClone(s.original); s.dirty = false; s.editing = false; s.fieldEditing = null; s.error = ''; paint(); },
    dispose() { alive = false; offKeys(); batch.dispose(); listRequest++; detailRequest++; clearTimeout(poll); stopDraft(); stops.forEach(stop => stop());
      root.removeEventListener('toggle', disclosure, true); document.removeEventListener('pointerdown', outside); window.removeEventListener('focus', focus); document.removeEventListener('visibilitychange', focus); window.removeEventListener('beforeunload', beforeUnload); },
  };
}
export function reviewActions(current) {
  return { ...draftActions(() => current()?.editor()), ...mosaicActions(current),
    batchToggle: ({ arg, el }) => current()?.batch.toggle(arg, el.checked), batchLoaded: ({ el }) => current()?.batch.loaded(el.checked),
    batchAll: () => current()?.batch.all(), batchClear: () => current()?.batch.clear(),
    batchRun: () => current()?.batch.run(), batchAcknowledge: ({ el }) => current()?.batch.acknowledge(el.checked),
    draftQueueMenu: ({ el }) => current()?.maintenance(el),
    refresh: () => current()?.refresh(), retry: () => current()?.retry(), open: ({ arg }) => current()?.select(arg),
    entryRetry: ({ arg }) => current()?.entryTask('retry', arg), entryDismiss: ({ arg }) => current()?.entryTask('dismiss', arg),
    next: () => current()?.next(), clearFilters: () => current()?.clearFilters(), toggleQueue: () => current()?.toggleQueue(),
    view: ({ arg }) => current()?.filter('view', arg), source: ({ value }) => current()?.filter('source', value),
    type: ({ value }) => current()?.filter('type', value), status: ({ value }) => current()?.filter('status', value), range: ({ value }) => current()?.filter('range', value),
    more: () => current()?.more(), back: () => current()?.back(), edit: () => current()?.edit(),
    step: ({ arg }) => current()?.step(arg), fieldEdit: ({ arg }) => current()?.fieldEdit(arg), fieldReject: ({ arg }) => current()?.fieldReject(arg),
    fieldRestore: ({ arg }) => current()?.fieldRestore(arg), discardEdits: () => current()?.discardEdits(),
    editField: ({ arg, value }) => current()?.field(arg, value), save: () => current()?.save(),
    workflowAction: ({ arg, el }) => current()?.field(arg, el.checked),
    workflowRefresh: () => current()?.workflowRefresh(),
    labelField: ({ arg, el, value }) => { const [kind, id, field] = JSON.parse(arg); current()?.labelField(kind, id, field, el.type === 'checkbox' ? el.checked : value); },
    labelChoice: ({ arg, el }) => { const [id, field, ref] = JSON.parse(arg); current()?.labelField('question', id, field, [ref, el.checked]); },
    labelCross: ({ arg, el }) => current()?.labelCross(arg, el.checked),
    labelPage: ({ arg }) => current()?.labelPage(arg), labelRevert: () => current()?.labelRevert(), labelRevertConfirm: () => current()?.labelRevertConfirm(),
    approve: ({ event } = {}) => { if (!(event?.detail > 1)) return current()?.decide('approve'); }, reject: () => current()?.decide('reject'),
    openDraft: ({ arg }) => current()?.openDraft(arg),
    openQuestion: ({ arg }) => viewQ(arg, [arg]),
    openProblem: ({ arg }) => current()?.openPage(`problems?problem=${encodeURIComponent(arg)}`),
    openSession: () => current()?.openPage('schedule'),
    openPractice: ({ arg }) => current()?.openPage(`instant?practice=${encodeURIComponent(arg)}`),
  };
}
export const page = {
  id: 'ai-review', title: '审核中心', workbench: true,
  mount(root, ctx) { controller = createReviewController(root, ctx); return () => { controller?.dispose(); controller = null; }; },
  actions: reviewActions(() => controller),
};
