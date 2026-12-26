import { questionKey, questionItem } from '../../domain/question/ref.js';
/**
 * 题目库（features 页面，页面契约见 AI/frontend/architecture.md §3；页面说明见 AI/frontend/library.md）。
 * - 契约：page = { id, title, workbench, mount(root, ctx) → unmount, actions, keys }；动作命名空间与快捷键作用域都是 'questions'。
 * - 渲染：每次状态变化 paint() → morph(root, view(state, env))；之后 afterPaint() 补 DOM 属性（全选半选态、双滑块填充位置），
 *   画廊题面挂载点交给 domain 的 qvRender（与弹窗、反馈台同一套渲染与失效重绘），详情到齐后再重绘一次画上战绩带。
 * - 数据：题目列表、筛选语义、到期天数经 domain/items.js 读旧 core.js；写操作经 domain/question/ops.js；
 *   旧代码的 renderQ() / filterQ() 经过渡桥发 'questions:render'；仪表盘切页后发 'questions:preset' 套用预设，旧入口 questionsLoadPreset 同理。
 * - 快捷键走 core/keys.js；标记选择器（旧 labels.js 的浮层）打开时本页快捷键全部让位。
 */
import { morph } from '../../core/dom.js';
import { toast } from '../../ui/toast.js';
import { openMenu, closeMenu } from '../../ui/menu.js';
import { viewQ, qvSetContext, qvRender, qvRerenderAll, cachedDetail, mdLineBreakMode, setMdLineBreakMode } from '../../domain/question/index.js';
import { editQuestion, suspendQuestion, resumeQuestion, deleteQuestion, moveQuestion, batchSuspend, exportA4 } from '../../domain/question/ops.js';
import { allItems, filterAll, dueDays, facets, itemOf } from '../../domain/items.js';
import { editEntryDate, showsEntryDate } from '../../domain/entry-date.js';
import { listLabels, openLabelPicker, openLabelManager, pickerOpen } from '../../domain/labels/index.js';
import { askAi, provideAiContext, AI_MAX_REFS } from '../../domain/ai-context.js';
import * as S from './state.js';
import { view } from './view.js';
import { openBatchLabels, askViewName, manageViews } from './dialogs.js';

const s = S.state;
let ctl = null;
const storage = () => { try { return globalThis.localStorage; } catch (error) { return null; } };
const split = arg => { const text = String(arg || ''); const i = text.indexOf('|'); return i < 0 ? [text, ''] : [text.slice(0, i), text.slice(i + 1)]; };
const FIELD = { 'qlb-f-subject': 'subject', 'qlb-f-category': 'category', 'qlb-f-ktag': 'ktag' };

/** 过渡桥用：仪表盘「在题库查看」等旧入口的预设（键为旧元素 id），套用前先清空所有条件，只保留视图与列设置。 */
export function loadPreset(preset) {
  s.filters = S.filtersFromFields(preset || {}, []);
  s.dateDraft = null;
  s.quick = '';
  s.live = null;
}

function createController(root, ctx) {
  let last = null;
  let frame = 0;

  function env() {
    const all = allItems();
    const targetRecall = ctx.store.get().data?.review_alert?.plan?.target_recall;
    const itemFilters = S.toItemFilters(s.filters);
    const rows = S.postFilter(filterAll(all, { ...itemFilters, targetRecall }), s.quick);
    const uids = rows.map(item => item.uid);
    const liveFilters = S.withLive(s.filters, s.live);
    const liveCount = s.live ? S.postFilter(filterAll(all, { ...S.toItemFilters(liveFilters), targetRecall }), s.quick).length : rows.length;
    const views = S.readViews(storage());
    const names = Object.keys(views);
    return {
      rows, uids, keys: rows.map(questionKey), total: all.length, prefs: s.prefs, columns: S.columnList(s.prefs.columns), selected: s.selected, cursor: s.cursor,
      sel: S.selectionOf(s.selected, rows.map(questionKey)), counts: S.countsOf(all, targetRecall), active: S.activeFilters(itemFilters),
      filterCount: S.filterCount(itemFilters), liveFilters, liveCount, facets: facets(all), labels: listLabels(), showEntryDate: showsEntryDate(s.filters),
      views: names, viewName: names.length ? S.currentViewName(views, s.filters) : '', mdMode: mdLineBreakMode(),
      dueDays, detailOf: cachedDetail, loading: !ctx.store.get().data,
    };
  }

  function paint() {
    if (frame) { cancelAnimationFrame(frame); frame = 0; }
    last = env();
    qvSetContext('q', last.uids);
    morph(root, view(s, last));
    afterPaint(last);
  }
  const schedule = () => { if (!frame) frame = requestAnimationFrame(() => { frame = 0; if (ctl) paint(); }); };

  function afterPaint(e) {
    const all = root.querySelector('#qlb-select-all');
    if (all) all.indeterminate = e.sel.some;
    root.querySelectorAll('.qlb-dual').forEach(el => {
      el.style.setProperty('--lo', `${el.dataset.lo}%`);
      el.style.setProperty('--hi', `${el.dataset.hi}%`);
    });
    if (e.prefs.view === 'gallery') hydrateGallery();
  }

  // 画廊题面只在卡片靠近可见范围时挂载；内层滚动容器的预取距离要用 scrollMargin，不支持的浏览器退为看到才取。
  const near = new Set();
  const watched = new WeakMap();   // 挂载点 → 登记时的 key，只在本控制器内有效；切页返回时沿用旧 DOM，未挂载的要重新登记
  let nearTimer = 0;
  const observer = typeof IntersectionObserver === 'undefined' ? null : new IntersectionObserver(entries => {
    entries.forEach(({ target, isIntersecting }) => { if (isIntersecting) near.add(target); else near.delete(target); });
    if ([...near].some(el => cachedDetail(el.dataset.uid))) mountNear(el => cachedDetail(el.dataset.uid));
    // 需要请求的每 80ms 合并一次，只取届时仍在范围内的卡片
    if (near.size && !nearTimer) nearTimer = setTimeout(() => { nearTimer = 0; if (ctl === api) mountNear(); }, 80);
  }, { rootMargin: '400px 0px', scrollMargin: '400px 0px' });

  function mountNear(pick = () => true) {
    const hosts = [...near].filter(pick);
    hosts.forEach(el => { near.delete(el); observer.unobserve(el); });
    mountPreviews(hosts.filter(el => el.isConnected));
  }

  // 挂载点 key 变了才重新登记；data-qv-for 只在真正挂载时写。
  function hydrateGallery() {
    const hosts = [...root.querySelectorAll('[data-qv-host]')]
      .filter(el => el.dataset.qvFor !== el.dataset.key && watched.get(el) !== el.dataset.key);
    if (!observer) { mountPreviews(hosts); return; }
    hosts.forEach(el => { watched.set(el, el.dataset.key); observer.observe(el); });
  }

  // 元数据开启时，首次拉到详情后补上战绩。
  function mountPreviews(hosts) {
    const opts = S.galleryCardOpts(s.prefs);
    const jobs = [];
    hosts.forEach(el => {
      el.dataset.qvFor = el.dataset.key;
      const uid = el.dataset.uid;
      const had = !!cachedDetail(uid);
      jobs.push(qvRender(el, uid, opts).then(detail => {
        if (detail && el.isConnected) el.dataset.previewReady = '1';
        el.classList.toggle('is-clipped', el.scrollHeight - el.clientHeight > 4);
        return !had && !!detail;
      }));
    });
    if (jobs.length) Promise.all(jobs).then(fresh => { if (ctl && s.prefs.galleryDetail && s.prefs.streak && fresh.some(Boolean)) schedule(); });
  }

  const savePrefs = () => S.writePrefs(storage(), s.prefs);
  const setPrefs = patch => { s.prefs = { ...s.prefs, ...patch }; savePrefs(); paint(); };
  const setFilters = (next, quick = '') => { s.filters = next; s.quick = quick; s.live = null; paint(); };
  const cursorUid = () => S.cursorOrFirst(last?.uids || [], s.cursor);

  const api = {
    paint,
    dispose() { observer?.disconnect(); clearTimeout(nearTimer); near.clear(); },
    search: value => setFilters({ ...s.filters, text: String(value || '') }, S.quickAfterEdit(s.quick)),
    sort: value => setFilters({ ...s.filters, sort: value }, S.quickAfterEdit(s.quick)),
    field(id, value) { if (FIELD[id]) setFilters({ ...s.filters, [FIELD[id]]: value || '' }, S.quickAfterEdit(s.quick)); },
    entryDate(arg, value) {
      const next = editEntryDate(s.filters, s.dateDraft, arg, value);
      s.dateDraft = next.draft;
      if (next.filters !== s.filters) setFilters(next.filters, s.quick);
      else paint();
    },
    seg(arg) { const [key, value] = split(arg); if (key in S.FILTER_DEFAULTS) setFilters({ ...s.filters, [key]: value }); },
    label: name => setFilters(S.toggleLabel(s.filters, name)),
    clear(arg) {
      const [kind, value] = split(arg);
      if (kind === 'entryDate' || kind === 'all') s.dateDraft = null;
      setFilters(S.clearFilter(s.filters, kind, value), kind === 'entryDate' ? s.quick : '');
    },
    clearAll() { s.dateDraft = null; setFilters(S.resetFilters(s.filters)); },
    quick(key) {
      const r = S.applyQuick(s.filters, s.quick, key);
      s.dateDraft = null;
      setFilters(r.filters, r.quick);
    },
    range(arg, value, commit) {
      const [kind, end] = split(arg);
      const r = S.RANGES[kind];
      if (!r) return;
      const cur = S.withLive(s.filters, s.live);
      const patch = S.rangeValues(kind, end === 'lo' ? value : cur[r.lo], end === 'hi' ? value : cur[r.hi], end);
      if (commit) { setFilters({ ...s.filters, ...patch }); return; }
      s.live = { ...(s.live || {}), ...patch };   // 拖动中只预览命中数与文案，松手（change）才重排列表
      paint();
    },
    view: v => { s.menu = false; setPrefs({ view: v === 'gallery' ? 'gallery' : 'table' }); },
    toggleView: () => api.view(s.prefs.view === 'table' ? 'gallery' : 'table'),
    drawer(arg) {
      s.drawer = arg === '0' ? false : arg === '1' ? true : !s.drawer;
      if (!s.drawer) s.dateDraft = null;
      s.menu = false;
      paint();
      if (s.drawer) root.querySelector('#qlb-drawer select')?.focus({ preventScroll: true });
      else root.querySelector('.qlb-filter-btn')?.focus({ preventScroll: true });
    },
    menu() { s.menu = !s.menu; paint(); if (s.menu) root.querySelector('#qlb-layout button, #qlb-layout input')?.focus({ preventScroll: true }); },
    closeMenu(refocus) { if (!s.menu) return false; s.menu = false; paint(); if (refocus) root.querySelector('#qlb-layout-btn')?.focus(); return true; },
    outside(event) {
      if (!s.menu) return;
      const path = event.composedPath ? event.composedPath() : [];
      if (!path.some(node => node.classList?.contains('qlb-menu-wrap'))) api.closeMenu(false);
    },
    column: (key, on) => setPrefs({ columns: S.toggleColumn(s.prefs.columns, key, on) }),
    density: v => setPrefs({ density: v === 'compact' ? 'compact' : 'comfortable' }),
    cols: v => setPrefs({ galleryCols: S.clampCols(v) }),
    stepCols(step) { if (s.prefs.view !== 'gallery') return false; api.cols(S.stepCols(s.prefs.galleryCols, step)); return true; },
    streak: on => setPrefs({ streak: !!on }),
    galleryDetail: on => setPrefs({ galleryDetail: !!on }),
    mdMode(v) { setMdLineBreakMode(v); qvRerenderAll(); paint(); },
    resetLayout() {
      s.prefs = S.resetLayout(s.prefs);
      savePrefs();
      setMdLineBreakMode('full');
      qvRerenderAll();
      paint();
      toast('显示设置已恢复默认', { kind: 'ok' });
    },
    select(uid, on) {
      const next = new Set(s.selected);
      if (on) next.add(uid); else next.delete(uid);
      s.selected = next; s.cursor = questionItem(uid)?.uid || s.cursor;
      paint();
    },
    selectAll(on) { s.selected = S.toggleAll(s.selected, last?.keys || [], on); paint(); },
    clearSelection() { if (!s.selected.size) return false; s.selected = new Set(); paint(); return true; },
    open(uid) { if (!uid) return false; s.cursor = uid; paint(); viewQ(uid, 'q', { returnFocus: api.focusRow }); return true; },
    // 题目弹窗关闭后：游标移到最后看的那一题（翻过页就是翻到的那题），焦点交给它的行（页面已卸载则交回弹窗自己的默认）
    focusRow(uid) {
      if (ctl !== api || !uid) return null;
      if (s.cursor !== uid) { s.cursor = uid; paint(); }
      const row = root.querySelector(`[data-q-row="${CSS.escape(uid)}"]`);
      row?.scrollIntoView?.({ block: 'nearest' });
      return row;
    },
    rowClick(event) {
      const row = event.target.closest?.('[data-q-row]');
      if (!row || !root.contains(row)) return;
      if (event.target.closest('button, input, label, a, select, summary, [data-lbl-target], [data-qv-act]')) return;
      api.open(row.dataset.qRow);
    },
    async more(uid, anchor) {
      const item = { ...itemOf(uid) };
      const value = await openMenu(anchor, S.rowMenuItems(item), { label: `${uid} 的操作` });
      if (value) setTimeout(() => { if (ctl) api.rowAction(value, item, anchor); }, 0);
    },
    rowAction(kind, item, anchor) {
      const uid = item.uid;
      const run = {
        view: () => api.open(uid),
        labels: () => openLabelPicker(item, anchor),
        edit: () => editQuestion(item),
        move: () => moveQuestion(item),
        suspend: () => suspendQuestion(item),
        resume: () => resumeQuestion(item),
        delete: () => deleteQuestion(item),
      }[kind];
      if (run) run();
    },
    async batchLabels() { if (!s.selected.size) return false; if (await openBatchLabels([...s.selected])) paint(); return true; },
    async batchSuspend() { if (s.selected.size && await batchSuspend([...s.selected])) { s.selected = new Set(); paint(); } },
    batchExport() { if (s.selected.size) exportA4([...s.selected]); },
    batchAi() {
      if (!s.selected.size) return false;
      const uids = [...s.selected].map(key => questionItem(key)?.uid || key);
      const more = uids.length > AI_MAX_REFS ? `（共选了 ${uids.length} 道，这里只附带前 ${AI_MAX_REFS} 道）` : '';
      askAi(`请帮我把这些题按错因或知识点归类${more}：先读题，再给出分组建议和每组建议的标记；需要写入时走整批打标记，等我确认后再执行。`,
        { refs: uids.slice(0, AI_MAX_REFS).map(id => ({ kind: 'question', id })), fresh: true });
      return true;
    },
    aiFilter() {
      const text = S.activeFilters(S.toItemFilters(s.filters)).map(f => f.label || f.chip).filter(Boolean).join('；');
      return text ? [{ kind: 'filter', id: text.slice(0, 200) }] : [];
    },
    async saveView() {
      s.menu = false; paint();
      const views = S.readViews(storage());
      const name = await askViewName(S.currentViewName(views, s.filters));
      if (!name) return;
      views[name] = S.snapshot(s.filters, s.prefs, mdLineBreakMode());
      if (!S.writeViews(storage(), views)) {
        toast('视图未能保存，本次筛选与选择已保留', { kind: 'warn' });
        paint();
        return;
      }
      paint();
      toast(`已保存视图「${name}」`, { kind: 'ok' });
    },
    applyView(name) {
      const saved = S.readViews(storage())[name];
      if (!saved) return;
      const r = S.applySnapshot(saved, s.prefs);
      s.dateDraft = null;
      s.prefs = r.prefs; savePrefs();
      if (r.mdMode && r.mdMode !== mdLineBreakMode()) { setMdLineBreakMode(r.mdMode); qvRerenderAll(); }
      setFilters(r.filters);
      toast(`已切换到视图「${name}」`, { kind: 'ok' });
    },
    async manageViews() {
      s.menu = false; paint();
      const views = S.readViews(storage());
      if (!Object.keys(views).length) { toast('还没有保存的视图', { kind: 'warn' }); return; }
      const pick = await manageViews(views, { onDelete: name => { const cur = S.readViews(storage()); delete cur[name]; S.writeViews(storage(), cur); } });
      if (pick) api.applyView(pick); else if (ctl) paint();
    },
    // ── 键盘 ──
    cursorMove(delta) {
      if (!last?.uids.length) return false;
      s.cursor = S.moveCursor(last.uids, s.cursor, delta);
      paint();
      root.querySelector('[data-cursor="1"]')?.scrollIntoView?.({ block: 'nearest' });
      return true;
    },
    cursorToggle() { const uid = cursorUid(); if (!uid) return false; api.select(questionKey(itemOf(uid)), !s.selected.has(questionKey(itemOf(uid)))); return true; },
    cursorOpen: () => api.open(cursorUid()),
    focusSearch() { const el = root.querySelector('#qlb-search'); if (!el) return false; el.focus(); el.select(); return true; },
    escape(event) {
      if (api.closeMenu(true)) return true;
      if (event.target?.id === 'qlb-search') {
        if (!event.target.value) { event.target.blur(); return true; }
        event.target.value = '';
        api.search('');
        return true;
      }
      if (event.target?.closest?.('input, textarea, select')) return false;
      return api.clearSelection() || (s.drawer ? (api.drawer('0'), true) : false);
    },
  };
  return api;
}

const onButton = event => !!event.target?.closest?.('button, a[href], [role="button"], [role="menuitem"], summary');
const ready = fn => (...args) => (ctl && !pickerOpen() ? fn(...args) : false);

export const page = {
  id: 'questions',
  title: '题目库',
  workbench: true,
  mount(root, ctx) {
    if (!s.loaded) { s.prefs = S.readPrefs(storage()); s.loaded = true; }
    ctl = createController(root, ctx);
    const onRootClick = event => ctl?.rowClick(event);
    const onDocClick = event => ctl?.outside(event);
    root.addEventListener('click', onRootClick);
    document.addEventListener('click', onDocClick);
    const offs = [
      ctx.bus.on('data', () => ctl?.paint()),
      ctx.bus.on('labels', () => ctl?.paint()),
      ctx.bus.on('questions:render', () => ctl?.paint()),
      ctx.bus.on('questions:preset', preset => { loadPreset(preset); ctl?.paint(); }),
      () => root.removeEventListener('click', onRootClick),
      () => document.removeEventListener('click', onDocClick),
      provideAiContext('questions', () => ctl?.aiFilter() || []),
    ];
    ctl.paint();
    return () => { offs.forEach(off => off()); ctl?.dispose(); closeMenu(); s.menu = false; s.dateDraft = null; ctl = null; };
  },
  actions: {
    search: ({ value }) => ctl?.search(value),
    sort: ({ event }) => ctl?.sort(event.target.value),
    field: ({ event }) => ctl?.field(event.target.id, event.target.value),
    entryDate: ({ arg, event }) => ctl?.entryDate(arg, event.target.value),
    seg: ({ arg }) => ctl?.seg(arg),
    label: ({ arg }) => ctl?.label(arg),
    clear: ({ arg }) => ctl?.clear(arg),
    clearAll: () => ctl?.clearAll(),
    quick: ({ arg }) => ctl?.quick(arg),
    range: ({ arg, value }) => ctl?.range(arg, value, false),
    rangeCommit: ({ arg, value }) => ctl?.range(arg, value, true),
    view: ({ arg }) => ctl?.view(arg),
    drawer: ({ arg }) => ctl?.drawer(arg),
    menu: () => ctl?.menu(),
    column: ({ el, arg }) => ctl?.column(arg, el.checked),
    density: ({ arg }) => ctl?.density(arg),
    cols: ({ arg }) => ctl?.cols(arg),
    streak: ({ el }) => ctl?.streak(el.checked),
    galleryDetail: ({ el }) => ctl?.galleryDetail(el.checked),
    mdMode: ({ arg }) => ctl?.mdMode(arg),
    resetLayout: () => ctl?.resetLayout(),
    select: ({ el, arg }) => ctl?.select(arg, el.checked),
    selectAll: ({ el }) => ctl?.selectAll(el.checked),
    clearSelection: () => ctl?.clearSelection(),
    more: ({ el, arg }) => ctl?.more(arg, el),
    batchLabels: () => ctl?.batchLabels(),
    batchSuspend: () => ctl?.batchSuspend(),
    batchExport: () => ctl?.batchExport(),
    batchAi: () => ctl?.batchAi(),
    saveView: () => ctl?.saveView(),
    applyView: ({ arg }) => ctl?.applyView(arg),
    manageViews: () => ctl?.manageViews(),
    manageLabels: () => openLabelManager(),
    goCreate: () => globalThis.__omrs?.router.go('create'),
  },
  keys: {
    '/': ready(() => ctl.focusSearch()),
    f: ready(() => { ctl.drawer(); return true; }),
    v: ready(() => { ctl.toggleView(); return true; }),
    '[': ready(() => ctl.stepCols(-1)),
    ']': ready(() => ctl.stepCols(1)),
    arrowdown: ready(() => ctl.cursorMove(1)),
    arrowup: ready(() => ctl.cursorMove(-1)),
    space: ready(event => (onButton(event) ? false : ctl.cursorToggle())),
    enter: ready(event => (onButton(event) ? false : ctl.cursorOpen())),
    l: ready(() => ctl.batchLabels()),
    escape: { inInput: true, handler: ready(event => ctl.escape(event)) },
  },
};
