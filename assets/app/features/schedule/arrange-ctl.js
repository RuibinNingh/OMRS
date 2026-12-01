import { questionKey, questionRefs } from '../../domain/question/ref.js';
/**
 * 复习调度 ·「安排复习」的控制器：拉推荐（后发先至只认最新）、筛选与选择、生成计划、画廊题面懒加载。
 * 由 index.js 在页面挂载时创建；状态在 arrange.js 的模块单例里（离开页面再回来，筛选与选择都还在，与旧页一致）。
 */
import { get, post } from '../../core/api.js';
import { toast } from '../../ui/toast.js';
import { itemsOf, facets, filterAll, dueDays } from '../../domain/items.js';
import { editEntryDate, showsEntryDate } from '../../domain/entry-date.js';
import { listLabels } from '../../domain/labels/index.js';
import { openSessions } from '../../domain/sessions.js';
import { ensureDetail, qvRender, qvSetContext, QV_CARD_OPTS } from '../../domain/question/index.js';
import * as A from './arrange.js';
import { createToday } from './today-ctl.js';
import { questionSnippet } from './today.js';

const a = A.arrange;
const storage = () => { try { return globalThis.localStorage; } catch (error) { return null; } };

export function createArrange({ ctx, root, paint, openPlan }) {
  if (!a.viewLoaded) { a.view = A.readView(storage()); a.viewLoaded = true; }
  let observer = null;
  let active = true;
  const filterProblem = () => A.filterError(A.sharedFilters(a.filters));
  const today = createToday({ root, paint, filters: () => a.filters, filterProblem, onSuspended: () => load(),
    onCapacity: () => ctx.router.go('settings?section=data&focus=weekday_capacity'), isSubmitting: () => a.submitting });
  const mounted = new WeakMap();   // 每个挂载点核对稳定身份与模式，晚到详情只更新原挂载点。

  function env() {
    const all = (a.data || []).filter(Boolean);
    const filtered = A.filterCandidates(all, a.filters, filterAll);
    const problem = filterProblem();
    const visible = a.onlySelected ? filtered.filter(i => a.selected.has(questionKey(i))) : filtered;
    const shown = A.candidateDisplayOrder(visible, today.state.error ? [] : today.state.data?.items);
    qvSetContext('schedule-pick', shown.map(i => i.uid));
    const items = itemsOf(ctx.store.get().data).filter(i => !i.suspended);
    return {
      facets: facets(items), labels: listLabels(), chips: A.chips(a.filters), dueDays, gallery: a.view === 'gallery', showEntryDate: showsEntryDate(a.filters),
      filtered, shown, problem, hidden: A.hiddenSelected(a.selected, filtered), minutes: A.estimateMinutes([...a.selected.values()]),
      empty: A.emptyState(a, problem, openSessions().length),
      today: today.state,
      confirmDisabled: !a.selected.size || a.loading || !!a.error || a.submitting,
    };
  }

  /** 画廊题面：进入视口（提前 240px）才挂 qview；不支持观察器时全部挂上。已挂过的不重复挂。 */
  function hydrate() {
    today.highlight();
    observer?.disconnect();
    const allHosts = [...root.querySelectorAll('[data-preview-uid]')];
    for (const el of allHosts) if (mounted.get(el)?.ready) el.dataset.previewReady = 'true';
    const hosts = allHosts.filter(el => !mounted.has(el));
    const mount = el => {
      if (!active || !el.isConnected || mounted.has(el)) return;
      const uid = el.dataset.previewUid, questionId = el.dataset.questionId || '', kind = el.dataset.previewKind || 'gallery';
      const identity = { uid, questionId, kind };
      mounted.set(el, identity);
      const current = () => active && el.isConnected && mounted.get(el) === identity && el.dataset.previewUid === uid
        && (el.dataset.questionId || '') === questionId && (el.dataset.previewKind || 'gallery') === kind;
      if (kind === 'snippet') {
        ensureDetail(uid, questionId).then(detail => {
          if (!current() || (questionId && detail?.question_id !== questionId)) return;
          el.textContent = questionSnippet(detail);
          el.title = el.textContent;
          identity.ready = true;
          el.dataset.previewReady = 'true';
        });
      } else {
        qvRender(el, uid, { ...QV_CARD_OPTS, clamp: kind === 'full' ? 0 : 8, question_id: questionId }).then(() => {
          if (current()) { identity.ready = true; el.dataset.previewReady = 'true'; }
        });
      }
    };
    if (typeof IntersectionObserver === 'undefined') { hosts.forEach(mount); return; }
    observer = new IntersectionObserver(entries => entries.forEach(e => { if (e.isIntersecting) { observer.unobserve(e.target); mount(e.target); } }), { rootMargin: '240px' });
    hosts.forEach(el => observer.observe(el));
  }

  async function loadCandidates() {
    if (!active) return;
    const mine = ++a.seq;
    a.loading = true;
    a.error = '';
    paint();
    const res = await get('/api/recommend?due_count=1000&prof_count=1000');
    if (mine !== a.seq) return;
    a.loading = false;
    if (res.ok) {
      const merged = A.mergeLoaded(res.data, a.selected);
      a.data = merged.data;
      a.selected = merged.selected;
      if (merged.removed) toast(`${merged.removed} 道已选题已不可安排，已移出选择。其余选择已保留。`, { kind: 'warn' });
    } else {
      a.error = res.error?.message || '未知错误';
    }
    paint();
  }

  function load() {
    return Promise.all([loadCandidates(), today.load()]);
  }

  async function submit(values, useToday = false) {
    if (a.submitting || !values.length) return;
    a.submitting = true;
    a.notice = '';
    paint();
    const subjects = new Set(values.map(i => i.subject));
    const selected = values.map(item => ({ ...questionRefs([item])[0], source: item._source }));
    const res = await post('/api/confirm-schedule', { selected, persist: true, subject: subjects.size === 1 ? [...subjects][0] : null });
    a.submitting = false;
    if (res.ok) {
      if (useToday) values.forEach(item => a.selected.delete(questionKey(item)));
      else a.selected = new Map();
      a.onlySelected = false;
      if (!active) return;
      await openPlan(res.data?.session_id);
      await load();
      toast(`已生成 ${res.data?.count ?? values.length} 题的复习计划`, { kind: 'ok' });
    } else if (active) {
      a.notice = `生成失败：${res.error?.message || '未知错误'}。选择已保留；若题目已被其他计划占用，请刷新推荐。`;
      if (useToday) toast(a.notice, { kind: 'error' });
      paint();
    }
  }

  function confirm() {
    if (!a.loading && !a.error) return submit([...a.selected.values()]);
  }

  const set = (fn) => { fn(); paint(); };
  const changeFilter = (fn, delay = 0) => {
    const old = a.filters;
    fn();
    if (a.filters !== old) today.load(delay);
    else paint();
  };
  const resetFilters = () => { a.filters = A.resetFilters(a.filters); a.dateDraft = null; };
  return {
    env, hydrate, load, confirm, today, generate: () => submit(today.items(), true),
    field: (key, value) => changeFilter(() => { a.filters = { ...a.filters, [key]: value ?? '' }; a.notice = ''; }, key === 'text' ? 250 : 0),
    entryDate: (key, value) => changeFilter(() => {
      const next = editEntryDate(a.filters, a.dateDraft, key, value);
      a.filters = next.filters;
      a.dateDraft = next.draft;
      a.notice = '';
    }),
    label: name => changeFilter(() => { const has = a.filters.labels.includes(name); a.filters = { ...a.filters, labels: has ? a.filters.labels.filter(n => n !== name) : [...a.filters.labels, name] }; }),
    clearField: key => changeFilter(() => {
      a.filters = A.clearField(a.filters, key);
      if (key === 'entryDate') a.dateDraft = null;
    }),
    resetFilters: () => changeFilter(() => { resetFilters(); a.onlySelected = false; }),
    showHidden: () => changeFilter(() => { resetFilters(); a.onlySelected = true; }),
    more: () => set(() => { a.more = !a.more; if (!a.more) a.dateDraft = null; }),
    manual: () => set(() => { a.manual = !a.manual; }),
    smart: () => {
      const items = today.items();
      if (!items.length) return;
      set(() => { a.selected = A.mergeSelection(a.selected, items); a.onlySelected = false; a.manual = true; });
      root.querySelector('#rec-summary-v2')?.scrollIntoView({ block: 'nearest' });
    },
    toggle: uid => set(() => { if (a.selected.has(uid)) a.selected.delete(uid); else { const item = (a.data || []).find(i => questionKey(i) === uid); if (item) a.selected.set(uid, item); } }),
    selectAll: () => set(() => { if (a.loading || a.error) return; env().filtered.forEach(i => a.selected.set(questionKey(i), i)); }),
    clearSelection: () => set(() => { a.selected = new Map(); a.onlySelected = false; }),
    onlySelected: () => set(() => { a.onlySelected = !a.onlySelected; }),
    view: v => set(() => { a.view = v === 'gallery' ? 'gallery' : 'list'; A.writeView(storage(), a.view); }),
    dispose: () => { active = false; observer?.disconnect(); today.dispose(); a.seq += 1; a.loading = false; a.dateDraft = null; },
  };
}
