// 题库页（assets/app/features/questions）：state.js 纯函数全覆盖 + 列表模板的关键约束。
// 由 tests/test_qtable_ui.js（3 个用例）与 question.test.mjs 里旧 questions.js 画廊脚注（2 个用例）迁入（P5 第 2 轮），用例只增不减。
import assert from 'node:assert/strict';
import test from 'node:test';
import * as S from '../../assets/app/features/questions/state.js';
import { filterItems } from '../../assets/app/domain/items.js';
import { masteryCell, valueCell, tableView, galleryView, streakFoot } from '../../assets/app/features/questions/list.js';

const base = { text: '', subject: '', category: '', tag: '', knowledgeTag: '', labels: [], labelMode: 'any',
  difficultyMin: 1, difficultyMax: 10, masteryMin: 0, masteryMax: 1, dueFilter: '', suspended: '', sort: 'mastery-asc' };
const memory = (seed = {}) => { const m = new Map(Object.entries(seed)); return { getItem: k => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: k => m.delete(k), map: m }; };

// ── 迁自 tests/test_qtable_ui.js ──
test('sliders at both ends and empty selects count as no filter', () => {
  assert.deepEqual(S.activeFilters(base), []);
  assert.equal(S.filterCount(base), 0);
  assert.deepEqual(S.activeFilters(S.toItemFilters(S.defaultFilters())), []);
});

test('active filters produce one chip per condition with readable labels', () => {
  const active = S.activeFilters({ ...base, subject: '数学', labels: ['考前必看', '压轴'], labelMode: 'all',
    difficultyMin: 3, masteryMax: 0.4, dueFilter: 'due', tag: '易错', suspended: 'suspended', text: 'sin' });
  assert.deepEqual(active.map(entry => entry.label || entry.chip), ['搜索：sin', '科目：数学', '考前必看', '压轴', '标记：全部命中', '难度 3–10', '掌握度 0–40%', '到期：需复习', '状态：易错坑', '题目：仅停用题目']);
  assert.equal(S.filterCount({ ...base, labels: ['A'] }), 1);
});

test('default columns keep select/main/actions even if hidden by prefs', () => {
  const columns = S.visibleColumns(null);
  assert.deepEqual([...columns], S.DEFAULT_COLUMNS);
  assert.ok(['select', 'main', 'actions'].every(key => S.visibleColumns(['ef']).has(key)));
  assert.deepEqual(S.toggleColumn(null, 'select', false), S.DEFAULT_COLUMNS);
  assert.deepEqual(S.columnList(S.toggleColumn(null, 'stability', true)).slice(-2), ['stability', 'actions']);
  assert.ok(!S.toggleColumn(null, 'labels', false).includes('labels'));
});

// ── 迁自 question.test.mjs（旧 questions.js 画廊脚注）──
const HISTORY = ['2026-04-02 主观:3, 错, 备注:辅助角公式方向记反', '2026-04-09 主观:6, 对', '2026-04-24 主观:5, 错, 备注:又漏了定义域', '2026-05-18 主观:4, 错, 备注:端点没验'].join('\n');
const LEDGER_RECORDS = [
  { log_id: 'C1-001', date: '2026-04-02', time: '20:11', score: 3, correct: false, note: '辅助角公式方向记反', session_id: 'S1' },
  { log_id: 'C2-001', date: '2026-04-09', time: '', score: 6, correct: true, note: '', session_id: 'S2' },
  { log_id: 'C3-001', date: '2026-04-24', time: '21:03', score: 5, correct: false, note: '又漏了定义域', session_id: 'S3' },
];

test('ledger records drive the gallery streak, markdown history is ignored', () => {
  const foot = streakFoot({ uid: '三角函数7', attempts: 3 }, { history: HISTORY, records: LEDGER_RECORDS });
  assert.equal((foot.streak.match(/<i /g) || []).length, 3);
  assert.equal(foot.text, '3 次');
});

test('gallery foot shows the plain count until the detail lands, then the streak and losing-run warning', () => {
  const item = { uid: '三角函数7', recall: 0.34, difficulty: 6, attempts: 4 };
  assert.deepEqual(streakFoot(item, null), { text: '4 次' });
  const filled = streakFoot(item, { history: HISTORY });
  assert.ok(filled.streak.includes('q-streak'));
  assert.equal(filled.warn, '连错 2');
  assert.deepEqual(streakFoot(item, { history: HISTORY }, false), { text: '4 次' });
  assert.equal(streakFoot({ uid: 'x', attempts: 0 }, null), null);
  const env = galleryEnv([{ uid: '电解池3', category: '电解池', mastery: null, mastery_semantics: 'answer-v1', recall: null, difficulty: 5, attempts: 0 }]);
  assert.ok(String(galleryView(env.rows, env)).includes('新题'));
});

// ── 筛选 ──
test('toItemFilters maps page filters onto the shared filterItems shape', () => {
  const f = { ...S.defaultFilters(), text: '  SIN ', ktag: '诱导公式', diffMin: 3, masteryMax: 40, due: 'today', labels: ['A'], labelMode: 'all' };
  const out = S.toItemFilters(f);
  assert.equal(out.text, 'sin');
  assert.equal(out.knowledgeTag, '诱导公式');
  assert.equal(out.difficultyMin, 3);
  assert.equal(out.masteryMax, 0.4);
  assert.equal(out.dueFilter, 'today');
  assert.deepEqual(out.labels, ['A']);
  assert.equal(out.labelMode, 'all');
  assert.equal(S.toItemFilters(S.withLive(f, { diffMin: 5 })).difficultyMin, 5);
});

test('created date sorting prefers precise time, falls back to entry date, and closes ties by UID', () => {
  const items = [
    { uid: 'b', created_at: '2026-01-02T00:00:00+00:00', entry_date: '2026-01-01', recall: 0, difficulty: 5 },
    { uid: 'a', created_at: '2026-01-02T00:00:00+00:00', entry_date: '2026-01-01', recall: 0, difficulty: 5 },
    { uid: 'c', created_at: '', entry_date: '2025-12-31', recall: 0, difficulty: 5 },
    { uid: 'd', created_at: '', entry_date: '', recall: 0, difficulty: 5 },
  ];
  const baseFilters = { suspended: '', text: '', subject: '', category: '', tag: '', knowledgeTag: '', labels: [], labelMode: 'any', difficultyMin: 0, difficultyMax: 10, masteryMin: null, masteryMax: null, dueFilter: '' };
  assert.deepEqual(filterItems(items, { ...baseFilters, sort: 'created-asc' }).map(item => item.uid), ['c', 'a', 'b', 'd']);
  assert.deepEqual(filterItems(items, { ...baseFilters, sort: 'created-desc' }).map(item => item.uid), ['a', 'b', 'c', 'd']);
});

test('clearFilter undoes exactly one condition; reset keeps the sort (and optionally the search)', () => {
  const f = { ...S.defaultFilters(), text: 'x', subject: '数学', labels: ['A', 'B'], diffMin: 4, diffMax: 8, masteryMin: 20, due: 'due', sort: 'due-asc' };
  assert.deepEqual(S.clearFilter(f, 'label', 'A').labels, ['B']);
  assert.equal(S.clearFilter(f, 'subject').subject, '');
  assert.deepEqual([S.clearFilter(f, 'diff').diffMin, S.clearFilter(f, 'diff').diffMax], [1, 10]);
  assert.equal(S.clearFilter(f, 'mastery').masteryMin, 0);
  assert.equal(S.clearFilter(f, 'due').due, '');
  assert.equal(S.clearFilter(f, 'all').sort, 'due-asc');
  assert.equal(S.clearFilter(f, 'all').text, '');
  assert.equal(S.resetFilters(f, true).text, 'x');
  assert.deepEqual(S.toggleLabel(S.toggleLabel(f, 'C'), 'C').labels, ['A', 'B']);
});

test('dual slider keeps lo ≤ hi by pushing the other end', () => {
  assert.deepEqual(S.rangeValues('diff', 7, 5, 'lo'), { diffMin: 7, diffMax: 7 });
  assert.deepEqual(S.rangeValues('diff', 7, 5, 'hi'), { diffMin: 5, diffMax: 5 });
  assert.deepEqual(S.rangeValues('mastery', -5, 140, 'lo'), { masteryMin: 0, masteryMax: 100 });
});

test('quick filters reset everything but the search, toggle off on a second click, and leech is a post-filter', () => {
  const f = { ...S.defaultFilters(), text: 'sin', subject: '数学' };
  const on = S.applyQuick(f, '', 'due');
  assert.equal(on.quick, 'due');
  assert.equal(on.filters.due, 'due');
  assert.equal(on.filters.subject, '');
  assert.equal(on.filters.text, 'sin');
  assert.equal(S.applyQuick(on.filters, 'due', 'due').quick, '');
  assert.equal(S.applyQuick(f, '', 'suspended').filters.suspended, 'suspended');
  assert.equal(S.applyQuick(f, '', 'attack').filters.tag, '待攻克');
  assert.deepEqual(S.postFilter([{ uid: 'a', is_leech: true }, { uid: 'b' }], 'leech').map(i => i.uid), ['a']);
  assert.equal(S.quickAfterEdit('leech'), 'leech');
  assert.equal(S.quickAfterEdit('due'), '');
});

test('counts ignore suspended questions except the suspended count itself', () => {
  const items = [{ uid: 'a', tag: '待攻克', mastery: .1, mastery_semantics: 'answer-v1', recall: 0.5 }, { uid: 'b', is_leech: true, mastery: .8, mastery_semantics: 'answer-v1', recall: 0.9 }, { uid: 'c', suspended: true, is_leech: true, tag: '待攻克', mastery: .2, mastery_semantics: 'answer-v1', recall: 0.2 }];
  assert.deepEqual(S.countsOf(items, 0.8), { total: 3, due: 1, lowMastery: 1, attack: 1, leech: 1, suspended: 1 });
});

// ── 预设与视图 ──
test('legacy presets (old element ids) replace every filter, so a stale "suspended" filter never leaks through', () => {
  const f = S.filtersFromFields({ 'q-filter-due': 'due', 'q-sort': 'due-asc' });
  assert.equal(f.due, 'due');
  assert.equal(f.sort, 'due-asc');
  assert.equal(f.suspended, '');
  assert.equal(S.filtersFromFields({ 'q-filter-diff-min': '', 'q-filter-mastery-max': '250', 'q-sort': 'bogus' }).diffMin, 1);
  assert.equal(S.filtersFromFields({ 'q-filter-mastery-max': '250' }).masteryMax, 100);
  assert.equal(S.filtersFromFields({ 'q-sort': 'bogus' }).sort, 'mastery-asc');
});

test('view presets round-trip in the legacy storage format and are recognised as current', () => {
  const filters = { ...S.defaultFilters(), subject: '数学', labels: ['考前必看'], due: 'due' };
  const prefs = { ...S.defaultPrefs(), view: 'gallery', density: 'compact', galleryCols: 3, streak: false };
  const snap = S.snapshot(filters, prefs, 'full');
  assert.equal(snap.fields['q-filter-subj'], '数学');
  assert.equal(snap.fields['q-filter-diff-min'], '1');
  const back = S.applySnapshot(JSON.parse(JSON.stringify(snap)), S.defaultPrefs());
  assert.ok(S.sameFilters(back.filters, filters));
  assert.deepEqual([back.prefs.view, back.prefs.density, back.prefs.galleryCols, back.prefs.streak, back.mdMode], ['gallery', 'compact', 3, false, 'full']);
  const views = { 考前: snap, 空: S.snapshot(S.defaultFilters(), prefs) };
  assert.equal(S.currentViewName(views, { ...filters, labels: ['考前必看'] }), '考前');
  assert.equal(S.currentViewName(views, { ...filters, subject: '物理' }), '');
  assert.equal(S.describeView(snap), '数学 · 标记 考前必看 · 需复习');
  assert.equal(S.describeView(views.空), '无筛选条件');
  const store = memory();
  S.writeViews(store, views);
  assert.deepEqual(Object.keys(S.readViews(store)), ['考前', '空']);
  assert.deepEqual(S.readViews(memory({ [S.VIEWS_KEY]: '[1,2]' })), {});
  assert.deepEqual(S.readViews(memory({ [S.VIEWS_KEY]: '{bad' })), {});
});

test('prefs persist under the legacy keys and fall back to defaults on garbage', () => {
  const store = memory({ 'omrs-q-view': 'gallery', 'omrs-qb-density': 'compact', 'omrs-qb-streak': '0', 'omrs-qb-gallery-cols': '9', 'omrs-qb-columns': '["ef","nope"]' });
  const prefs = S.readPrefs(store);
  assert.deepEqual([prefs.view, prefs.density, prefs.streak, prefs.galleryCols, prefs.columns], ['gallery', 'compact', false, 6, []]);
  assert.deepEqual(S.readPrefs(memory({ 'omrs-qb-columns': '{oops' })), S.defaultPrefs());
  assert.deepEqual(S.readPrefs(null), S.defaultPrefs());
  const out = memory();
  S.writePrefs(out, { ...S.defaultPrefs(), galleryDetail: true });
  assert.equal(out.map.get('omrs-qb-gallery-detail'), '1');
  assert.ok(!out.map.has('omrs-qb-columns'));
  assert.deepEqual(S.resetLayout({ ...prefs }), { ...S.defaultPrefs(), view: 'gallery' });
  assert.deepEqual([S.clampCols('x'), S.clampCols(-3), S.stepCols(0, 1), S.stepCols(0, -1), S.stepCols(1, -1), S.stepCols(6, 1)], [0, 0, 1, 6, 0, 6]);
});

test('legacy columns gain value once, while later hidden columns and existing gallery choices survive', () => {
  const store = memory({
    [S.PREF_KEYS.columns]: '["mastery","stability","due"]',
    [S.PREF_KEYS.galleryCols]: '0', [S.PREF_KEYS.view]: 'gallery', [S.PREF_KEYS.density]: 'compact',
  });
  const upgraded = S.readPrefs(store);
  assert.deepEqual(upgraded.columns, ['mastery', 'value', 'stability', 'due']);
  assert.equal(upgraded.galleryCols, 0);
  assert.equal(upgraded.view, 'gallery');
  assert.equal(upgraded.density, 'compact');
  assert.equal(store.map.get(S.PREF_VERSION_KEY), String(S.PREF_VERSION));
  const hidden = { ...upgraded, columns: S.toggleColumn(upgraded.columns, 'value', false) };
  assert.equal(S.writePrefs(store, hidden), true);
  assert.ok(!S.readPrefs(store).columns.includes('value'));
  const custom = S.readPrefs(memory({ [S.PREF_KEYS.columns]: '["mastery","due"]' }));
  assert.deepEqual(custom.columns, ['mastery', 'due']);
  assert.equal(S.readPrefs(memory()).galleryCols, 4);
  assert.ok(S.columnList(S.readPrefs(memory({ [S.PREF_KEYS.columns]: '{broken' })).columns).includes('value'));
});

test('named views migrate their columns once and new snapshots retain explicit hidden columns', () => {
  const store = memory({ [S.VIEWS_KEY]: JSON.stringify({
    旧视图: { fields: { 'q-sort': 'mastery-asc' }, columns: ['mastery', 'stability'] },
  }) });
  const upgraded = S.readViews(store);
  assert.deepEqual(upgraded.旧视图.columns, ['mastery', 'value', 'stability']);
  assert.equal(upgraded.旧视图.masteryValueVersion, S.PREF_VERSION);
  assert.equal(JSON.parse(store.map.get(S.VIEWS_KEY)).旧视图.masteryValueVersion, S.PREF_VERSION);
  const applied = S.applySnapshot(upgraded.旧视图, S.defaultPrefs());
  const hiddenPrefs = { ...applied.prefs, columns: S.toggleColumn(applied.prefs.columns, 'value', false) };
  upgraded.旧视图 = S.snapshot(applied.filters, hiddenPrefs);
  assert.equal(S.writeViews(store, upgraded), true);
  assert.ok(!S.applySnapshot(S.readViews(store).旧视图, S.defaultPrefs()).prefs.columns.includes('value'));
});

test('blocked or full storage reports failure and reads back a usable default', () => {
  const blocked = { getItem() { throw new Error('blocked'); }, setItem() { throw new Error('quota'); }, removeItem() { throw new Error('blocked'); } };
  assert.deepEqual(S.readPrefs(blocked), S.defaultPrefs());
  assert.deepEqual(S.readViews(blocked), {});
  const filters = { ...S.defaultFilters(), text: '草稿', lowMastery: true };
  const prefs = { ...S.defaultPrefs(), columns: ['mastery', 'value'] };
  assert.equal(S.writePrefs(blocked, prefs), false);
  assert.equal(S.writeViews(blocked, { 待保存: S.snapshot(filters, prefs) }), false);
});

test('default full mastery range keeps new questions, while explicit endpoints and strict low shortcuts do not', () => {
  const answer = fields => ({ difficulty: 5, mastery_semantics: 'answer-v1', ...fields });
  const items = [answer({ uid: 'new', mastery: null, recall: null }),
    answer({ uid: 'zero', mastery: 0, recall: .9 }), answer({ uid: 'below', mastery: .3999, recall: 1 }),
    answer({ uid: 'edge', mastery: .4, recall: .2 }), answer({ uid: 'done', mastery: 1, recall: .1 })];
  const defaultFilters = S.toItemFilters(S.defaultFilters());
  assert.ok(!Object.hasOwn(defaultFilters, 'masteryMin'));
  assert.ok(!Object.hasOwn(defaultFilters, 'masteryMax'));
  assert.deepEqual(filterItems(items, defaultFilters).map(item => item.uid), ['new', 'zero', 'below', 'edge', 'done']);
  assert.deepEqual(filterItems(items, S.toItemFilters({ ...S.defaultFilters(), masteryMax: 0 })).map(item => item.uid), ['zero']);
  assert.deepEqual(filterItems(items, S.toItemFilters({ ...S.defaultFilters(), masteryMin: 100 })).map(item => item.uid), ['done']);
  const shortcut = S.filtersFromFields({ 'q-filter-low-mastery': '1', 'q-sort': 'mastery-asc' });
  assert.deepEqual(filterItems(items, S.toItemFilters(shortcut)).map(item => item.uid), ['zero', 'below']);
  assert.equal(S.activeFilters(S.toItemFilters(shortcut))[0].kind, 'lowMastery');
  assert.equal(S.clearFilter(shortcut, 'lowMastery').lowMastery, false);
  const low = S.applyQuick(S.defaultFilters(), '', 'lowMastery');
  assert.equal(low.filters.lowMastery, true);
  assert.equal(S.applyQuick(low.filters, 'lowMastery', 'lowMastery').filters.lowMastery, false);
  assert.equal(S.applySnapshot(S.snapshot(shortcut, S.defaultPrefs()), S.defaultPrefs()).filters.lowMastery, true);
});

test('value ordering follows pool and rank instead of comparing percentages, with recall sorting kept separate', () => {
  const items = [
    { uid: 'new', difficulty: 5, value_pool: 'new', value_rank: 1, value_score: 100, recall: null },
    { uid: 'review-second', difficulty: 5, value_pool: 'review', value_rank: 2, value_score: 1, recall: .1 },
    { uid: 'early', difficulty: 5, value_pool: 'early', value_rank: 1, value_score: 30, recall: 1 },
    { uid: 'review-first', difficulty: 5, value_pool: 'review', value_rank: 1, value_score: 100, recall: .2 },
  ];
  assert.deepEqual(filterItems(items, S.toItemFilters({ ...S.defaultFilters(), sort: 'value-desc' })).map(item => item.uid),
    ['review-first', 'review-second', 'new', 'early']);
  assert.deepEqual(filterItems(items, S.toItemFilters({ ...S.defaultFilters(), sort: 'recall-asc' })).map(item => item.uid),
    ['new', 'review-second', 'review-first', 'early']);
  assert.equal(S.SORTS.find(([key]) => key === 'mastery-asc')[1], '掌握度 ↑');
  assert.ok(S.COLUMN_ORDER.includes('recall') && !S.DEFAULT_COLUMNS.includes('recall'));
});

test('mastery cells keep threshold precision and never use recall or old cached mastery as a fallback', () => {
  for (const [mastery, text, tone] of [[0, '0%', 'danger'], [.3999, '39%', 'danger'], [.4, '40%', 'warning'], [.8, '80%', 'success'], [1, '100%', 'success']]) {
    const item = { mastery, mastery_semantics: 'answer-v1', recall: 1 - mastery };
    const cell = String(masteryCell(item));
    assert.ok(cell.includes(text), cell);
    assert.ok(cell.includes(`ui-progress--${tone}`), cell);
    assert.equal(S.masteryPct(item), Number(text.slice(0, -1)));
  }
  assert.ok(String(masteryCell({ mastery: null, mastery_semantics: 'answer-v1', recall: null })).includes('新题'));
  assert.ok(!String(masteryCell({ mastery: .99, recall: .99 })).includes('99%'));
  const value = String(valueCell({ value_score: 0, value_pool: 'early', value_rank: 250, value_reason: '提前巩固' }));
  assert.ok(value.includes('>0</span>'));
  assert.ok(value.includes('提前巩固价值 0'));
});

test('table columns show actual mastery, optional memory prediction, zero value and overdue days independently', () => {
  const rows = [{ uid: 'Q1', mastery: .2, mastery_semantics: 'answer-v1', recall: .9,
    value_pool: 'review', value_rank: 1, value_score: 0, next_review_date: '2026-12-01' }];
  const env = galleryEnv(rows, { columns: ['mastery', 'value', 'recall', 'due'],
    today: new Date('2026-12-04T00:00:00'), dueDays: () => -3 });
  const out = String(tableView(rows, env));
  assert.ok(out.includes('掌握度') && out.includes('20%'));
  assert.ok(out.includes('记忆预测') && out.includes('90%'));
  assert.ok(out.includes('需复习价值 0'));
  assert.ok(out.includes('逾期 3 天'));
  assert.ok(!out.includes('回忆'));
});

// ── 选择、光标 ──
test('selection state, select-all over the visible rows and cursor movement', () => {
  const sel = new Set(['a', 'z']);
  assert.deepEqual(S.selectionOf(sel, ['a', 'b']), { count: 2, all: false, some: true });
  const all = S.toggleAll(sel, ['a', 'b'], true);
  assert.deepEqual(S.selectionOf(all, ['a', 'b']), { count: 3, all: true, some: false });
  assert.deepEqual([...S.toggleAll(all, ['a', 'b'], false)], ['z']);
  assert.equal(S.moveCursor(['a', 'b', 'c'], '', 1), 'a');
  assert.equal(S.moveCursor(['a', 'b', 'c'], '', -1), 'c');
  assert.equal(S.moveCursor(['a', 'b', 'c'], 'c', 1), 'c');
  assert.equal(S.moveCursor([], 'a', 1), '');
  assert.equal(S.cursorOrFirst(['a', 'b'], 'gone'), 'a');
});

// ── 展示用纯函数 ──
test('due, status, revive, flags and menu items read the item the way the list shows it', () => {
  assert.deepEqual(S.dueInfo(-3), { text: '逾期 3 天', tone: 'overdue' });
  assert.equal(S.dueInfo(0).tone, 'today');
  assert.deepEqual([S.dueInfo(2).tone, S.dueInfo(6).tone, S.dueInfo(20).tone, S.dueInfo(null).tone], ['soon', 'week', 'later', 'none']);
  assert.deepEqual(S.statusOf({ tag: '#状态/已击杀' }), { label: '已击杀', kind: 'kill' });
  assert.equal(S.statusOf({ tag: '易错坑' }).kind, 'trap');
  assert.deepEqual(S.statusOf({ suspended: true, tag: '已击杀' }), { label: '停用', kind: 'suspended' });
  assert.equal(S.statusOf({}).label, '待攻克');
  assert.deepEqual(S.reviveOf({ is_revived: true, kill_count: 2, dormant_days: 45, next_revive_date: '2026-09-01' }), { label: '第 1 档', shortDate: '9/1', title: '复核第 1 档 · 间隔 45 天 · 下次复核 2026-09-01 · 累计击杀 2 次' });
  assert.equal(S.reviveOf({ is_revived: true, suspended: true }), null);
  assert.deepEqual(S.galleryFlags({ is_leech: true }).map(f => f.text), ['顽固']);
  assert.deepEqual(S.galleryFlags({ is_revived: true }).map(f => f.text), ['已击杀 · 日期未记录']);
  assert.deepEqual(S.galleryFlags({}), []);
  assert.deepEqual(S.galleryFlags({ tag: '易错坑' }).map(f => f.text), ['易错坑']);
  assert.deepEqual(S.galleryFlags({ suspended: true, is_revived: true }).map(f => f.text), ['停用']);
  assert.deepEqual([S.masteryTone(.9), S.masteryTone(.5), S.masteryTone(.1)], ['success', 'warning', 'danger']);
  const clampOf = p => S.galleryCardOpts({ ...S.defaultPrefs(), ...p }).clamp;
  assert.deepEqual([clampOf({}), clampOf({ density: 'compact' }), clampOf({ galleryDetail: true }), clampOf({ galleryDetail: true, density: 'compact' })], [5, 3, 8, 6]);
  assert.equal(S.galleryCardOpts(S.defaultPrefs()).showCreation, false);
  assert.ok(S.rowMenuItems({ suspended: true }).some(i => i.value === 'resume'));
  assert.ok(S.rowMenuItems({}).some(i => i.value === 'suspend'));
  assert.ok(S.rowMenuItems({}).find(i => i.value === 'delete').danger);
});

test('batch label dialog values become add / remove / create lists', () => {
  const names = ['A', 'B', 'C'];
  const plan = S.batchLabelPlan({ 'qlb-lbl-add-0': true, 'qlb-lbl-add-2': false, 'qlb-lbl-rm-1': true, 'qlb-lbl-new': ' 新的 ' }, names);
  assert.deepEqual(plan, { add: ['A', '新的'], remove: ['B'], create: '新的' });
  assert.deepEqual(S.batchLabelPlan({ 'qlb-lbl-new': 'A', 'qlb-lbl-rm-0': true }, names), { add: ['A'], remove: [], create: '' });
  assert.deepEqual(S.batchLabelPlan({}, names), { add: [], remove: [], create: '' });
});

// ── 列表模板 ──
function galleryEnv(rows, extra = {}) {
  return { rows, total: rows.length, prefs: S.defaultPrefs(), columns: S.columnList(null), selected: new Set(), cursor: '', sel: { count: 0, all: false, some: false }, dueDays: () => null, detailOf: () => null, ...extra };
}

test('table rows carry data-label for the narrow-screen card list, escape text and never write style=', () => {
  const rows = [{ uid: '<b>x</b>', subject: '数学', category: '函数', mastery: .2, mastery_semantics: 'answer-v1', recall: 0.5, labels: [], tag: '待攻克' }];
  const env = galleryEnv(rows, { selected: new Set(['<b>x</b>']), cursor: '<b>x</b>' });
  const out = String(tableView(rows, env));
  assert.ok(out.includes('data-label="掌握度"'));
  assert.ok(out.includes('&lt;b&gt;x&lt;/b&gt;'));
  assert.ok(!out.includes('<b>x</b>'));
  assert.ok(!/\sstyle=/.test(out));
  assert.ok(out.includes('aria-selected="true"') && out.includes('data-cursor="1"'));
  assert.ok(out.includes('checked'));
  const none = String(tableView([], galleryEnv([], { total: 3 })));
  assert.ok(none.includes('没有匹配的题目') && none.includes('questions.clearAll'));
  assert.ok(String(tableView([], galleryEnv([]))).includes('题库里还没有题目'));
});

test('gallery preview hosts are morph-skipped and keyed by uid + clamp, so density changes remount them', () => {
  const rows = [{ uid: '数列3', category: '数列', mastery: .2, mastery_semantics: 'answer-v1', recall: 0.9, attempts: 2 }];
  const comfy = String(galleryView(rows, galleryEnv(rows)));
  const compact = String(galleryView(rows, galleryEnv(rows, { prefs: { ...S.defaultPrefs(), density: 'compact' } })));
  assert.ok(comfy.includes('data-morph="skip"') && comfy.includes('data-key="pv:数列3:5"'));
  assert.ok(compact.includes('data-key="pv:数列3:3"'));
  assert.ok(!/\sstyle=/.test(comfy));
  assert.ok(comfy.includes('data-cols="4"'));
  assert.ok(comfy.includes('data-preview-ready="0"'));
});

test('画廊色条与掌握度按原值分档，新题、零掌握和停用题各自表达', () => {
  for (const [mastery, level, text] of [[null, 'new', '新题'], [0, 'low', '0%'], [.3999, 'low', '39%'], [.4, 'mid', '40%'], [.8, 'high', '80%'], [1, 'high', '100%']]) {
    const rows = [{ uid: `题${level}`, mastery, mastery_semantics: 'answer-v1', recall: mastery == null ? null : .9 }];
    const out = String(galleryView(rows, galleryEnv(rows)));
    assert.match(out, new RegExp(`data-level="${level}"`));
    assert.ok(out.includes(text), out);
    if (mastery == null) assert.ok(!out.includes('>0%</span>'));
  }
  const suspended = [{ uid: '停用题', suspended: true, mastery: .2, mastery_semantics: 'answer-v1', value_score: null }];
  const out = String(galleryView(suspended, galleryEnv(suspended)));
  assert.match(out, /class="qlb-gcard is-suspended"/);
  assert.ok(out.includes('停用') && out.includes('20%'));
  assert.match(out, /data-gallery-metric="value"[^>]*>价值 <span class="qlb-muted">—<\/span>/);
});

test('画廊默认仅有三项固定脚注，元数据开启后才出现难度次数日期与战绩', () => {
  const rows = [{ uid: '三角函数7', mastery: .2, mastery_semantics: 'answer-v1', recall: .9,
    value_pool: 'review', value_rank: 1, value_score: 0, difficulty: 6, attempts: 3,
    entry_date: '2026-04-01', next_review_date: '2026-12-01' }];
  const env = galleryEnv(rows, { today: new Date('2026-12-04T00:00:00'), dueDays: () => -3,
    detailOf: () => ({ records: LEDGER_RECORDS }) });
  const out = String(galleryView(rows, env));
  assert.deepEqual([...out.matchAll(/data-gallery-metric="([^"]+)"/g)].map(match => match[1]), ['mastery', 'due', 'value']);
  assert.ok(out.includes('20%') && out.includes('逾期 3 天') && out.includes('需复习价值 0'));
  assert.ok(!out.includes('qlb-gcard__metadata') && !out.includes('难度 6') && !out.includes('3 次') && !out.includes('录入日期') && !out.includes('q-streak'));
  const detailed = String(galleryView(rows, { ...env, prefs: { ...S.defaultPrefs(), galleryDetail: true } }));
  assert.ok(detailed.includes('data-detail="1"') && detailed.includes('难度 6') && detailed.includes('3 次') && detailed.includes('录入日期') && detailed.includes('2026-04-01'));
  assert.ok(detailed.includes('q-streak'));
  assert.deepEqual([...detailed.matchAll(/data-gallery-metric="([^"]+)"/g)].map(match => match[1]), ['mastery', 'due', 'value']);
});

test('画廊标记最多三项，剩余数量与菜单入口保留，不单独渲染加标记按钮', () => {
  const rows = [{ uid: '有标记', labels: ['必看', '证明', '压轴', '易错', '考试'] }];
  const out = String(galleryView(rows, galleryEnv(rows)));
  assert.deepEqual([...out.matchAll(/data-lbl-name="([^"]+)"/g)].map(match => match[1]), ['必看', '证明', '压轴']);
  assert.ok(out.includes('title="易错、考试">+2</span>'));
  assert.ok(out.includes('data-action="questions.more"') && S.rowMenuItems(rows[0]).some(item => item.value === 'labels'));
  assert.ok(!out.includes('data-lbl-add'));
  const empty = [{ uid: '无标记', labels: [] }];
  assert.ok(!String(galleryView(empty, galleryEnv(empty))).includes('qlb-gcard__labels'));
});

test('画廊击杀徽标显示短复核日期，完整周期留在说明且缺日期不编造', () => {
  const item = { uid: '击杀题', tag: '已击杀', revive_stage: 2, kill_count: 99, dormant_days: 21, next_review_date: '2026-12-06' };
  const flags = S.galleryFlags(item);
  assert.equal(flags[0].text, '已击杀 · 12/6复核');
  assert.match(flags[0].title, /第 2 档.*下次复核 2026-12-06.*累计击杀 99 次/);
  for (const next_review_date of ['', '无效日期']) {
    assert.equal(S.galleryFlags({ ...item, next_review_date })[0].text, '已击杀 · 日期未记录');
  }
});

test('复核文案显示实际档位，累计击杀次数不冒充档位，休眠中也可看到复核信息', () => {
  const cycle = S.reviveOf({ recall: 0.8, tag: '已击杀', revive_stage: 2, kill_count: 99, dormant_days: 21, next_revive_date: '2026-11-30' });
  assert.equal(cycle.label, '第 2 档');
  assert.match(cycle.title, /下次复核 2026-11-30/);
  assert.match(cycle.title, /累计击杀 99 次/);
});
