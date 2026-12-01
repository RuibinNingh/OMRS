import { businessToday } from '../../assets/app/core/date.js';
// 复习调度 ·「安排复习」的纯函数（features/schedule/arrange.js）。原 tests/test_recommend_v2_filters.js 的用例迁来：
// 共享筛选契约（停用、文本、知识点）、本地日期的「今日 / 未到期」、标记任一 / 全部与 0% 回忆、均衡轮选与排序、重拉时保留仍可安排的已选题。
// 共享筛选就是旧 core.js 的 filterItems（题库、导出、即时练习共用）：这里把 core.js 载入本进程当作 filterAll。
import test from 'node:test';
import assert from 'node:assert/strict';
import * as A from '../../assets/app/features/schedule/arrange.js';
import { filterAll } from '../../assets/app/domain/items.js';
import { arrangeView } from '../../assets/app/features/schedule/arrange-view.js';

const pick = (items, patch) => A.filterCandidates(items, { ...A.emptyFilters(), sort: 'mastery-asc', ...patch }, filterAll).map(i => i.uid);

test('shared filter contract: suspended hidden, text and knowledge tag', () => {
  const items = [
    { uid: 'circle-1', subject: '数学', category: '几何', knowledge_tags: ['圆'], mastery_semantics: 'answer-v1', mastery: 0.2, recall: .99, difficulty: 5, suspended: false },
    { uid: 'circle-paused', subject: '数学', category: '几何', knowledge_tags: ['圆'], mastery_semantics: 'answer-v1', mastery: 0.1, recall: .99, difficulty: 5, suspended: true },
    { uid: 'line-1', subject: '数学', category: '几何', knowledge_tags: ['直线'], mastery_semantics: 'answer-v1', mastery: 0.1, recall: .99, difficulty: 5, suspended: false },
  ];
  assert.deepEqual(pick(items, { text: ' Circle ', ktag: '圆' }), ['circle-1']);
});

test('local dates: today and future across Shanghai and negative UTC offsets', () => {
  const before = process.env.TZ;
  for (const zone of ['Asia/Shanghai', 'America/Los_Angeles']) {
    process.env.TZ = zone;
    const now = businessToday();
    const date = `${now.getFullYear()}-${now.getMonth() + 1}-${now.getDate()}`;
    const t = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 8);
    const items = [{ uid: 'today', due_date: date, difficulty: 5 }, { uid: 'slash', due_date: date.replaceAll('-', '/'), difficulty: 5 },
      { uid: 'future', due_date: `${t.getFullYear()}-${t.getMonth() + 1}-${t.getDate()}`, difficulty: 5 }, { uid: 'invalid', due_date: '2026-02-31', difficulty: 5 }];
    assert.deepEqual(pick(items, { due: 'today', sort: 'priority', mode: 'due' }), ['today', 'slash']);
    assert.deepEqual(pick(items, { due: 'future', sort: 'priority', mode: 'due' }), ['future']);
  }
  if (before === undefined) delete process.env.TZ; else process.env.TZ = before;
});

test('label any / all, 0% mastery is a real bound, invalid ranges give nothing and a message', () => {
  const items = [{ uid: 'both', difficulty: 5, mastery_semantics: 'answer-v1', mastery: 0, recall: .99, labels: ['考前', '易错'] }, { uid: 'one', difficulty: 5, mastery_semantics: 'answer-v1', mastery: 0.5, recall: .99, labels: ['易错'] },
    { uid: 'none', difficulty: 5, mastery_semantics: 'answer-v1', mastery: 0, recall: .99, labels: [] }];
  const base = { labels: ['考前', '易错'], sort: 'priority', mode: 'due' };
  assert.deepEqual(pick(items, base), ['both', 'one']);
  assert.deepEqual(pick(items, { ...base, labelMode: 'all' }), ['both']);
  assert.deepEqual(pick(items, { sort: 'priority', mode: 'due', masteryMax: '0' }), ['both', 'none']);
  assert.deepEqual(pick(items, { diffMin: '9', diffMax: '2' }), []);
  assert.match(A.filterError(A.sharedFilters({ ...A.emptyFilters(), diffMin: '9', diffMax: '2' })), /下限不能大于上限/);
  assert.match(A.filterError(A.sharedFilters({ ...A.emptyFilters(), masteryMin: '120' })), /0–100%/);
  assert.equal(A.filterError(A.sharedFilters(A.emptyFilters())), '');
});

test('priority sort keeps server rank, then orders by mode (balanced rotates subjects, due first)', () => {
  const items = [{ uid: 'm1', subject: '数学', _source: 'due', mastery_semantics: 'answer-v1', mastery: 0.9, recall: .99 }, { uid: 'm2', subject: '数学', _source: 'due', mastery_semantics: 'answer-v1', mastery: 0, recall: .99 },
    { uid: 'p1', subject: '物理', _source: 'due', mastery_semantics: 'answer-v1', mastery: 0, recall: .99 }, { uid: 'early1', subject: '数学', _source: 'proficiency' }, { uid: 'early2', subject: '物理', _source: 'proficiency' }];
  assert.deepEqual(A.orderItems(items, 'balanced').map(i => i.uid), ['m1', 'p1', 'm2', 'early1', 'early2']);
  assert.deepEqual(A.orderItems(items, 'due').map(i => i.uid), ['m1', 'm2', 'p1', 'early1', 'early2']);
  assert.deepEqual(A.orderItems(items, 'weak').map(i => i.uid), ['early1', 'early2', 'm1', 'm2', 'p1']);
  const withDiff = items.map(i => ({ ...i, difficulty: 5 }));
  assert.deepEqual(A.filterCandidates(withDiff, { ...A.emptyFilters(), sort: 'priority' }, filterAll).map(i => i.uid), ['m1', 'p1', 'm2', 'early1', 'early2'], '筛选后恢复服务端顺序再轮选，不按回忆重排');
});

test('reload keeps still-eligible selected items (as the new objects) and reports the rest', () => {
  const merged = A.mergeLoaded({ due: [{ uid: 'keep', v: 2 }], proficiency: [{ uid: 'new' }] }, new Map([['keep', { uid: 'keep', v: 1 }], ['gone', { uid: 'gone' }]]));
  assert.deepEqual(merged.data.map(i => [i.uid, i._source]), [['keep', 'due'], ['new', 'proficiency']]);
  assert.deepEqual([...merged.selected.keys()], ['keep']);
  assert.equal(merged.selected.get('keep').v, 2);
  assert.equal(merged.removed, 1);
  assert.deepEqual(A.mergeLoaded(null, new Map()).data, []);
});

test('reason, revive chip, chips and clearing, smart pick, estimates, empty states, view preference', () => {
  assert.equal(A.reason({ is_revived: true, dormant_days: 40 }, -30), '复燃 · 待复核');
  assert.deepEqual([A.reason({ _source: 'proficiency' }, 5), A.reason({ _source: 'proficiency' }, null), A.reason({}, null), A.reason({}, -2), A.reason({}, 0), A.reason({}, 3)],
    ['提前巩固 · 5 天后到期', '提前巩固', '待安排复习', '需复习', '需复习', '3 天后需复习']);
  assert.deepEqual(A.revive({ is_revived: true, kill_count: 2, dormant_days: 31, next_revive_date: '2026-09-01' }), { label: '第 1 档', shortDate: '9/1', title: '复核第 1 档 · 间隔 31 天 · 下次复核 2026-09-01 · 累计击杀 2 次' });
  assert.equal(A.revive({ is_revived: true, suspended: true }), null);
  assert.equal(A.revive({ is_revived: true }).label, '第 1 档');
  const f = { ...A.emptyFilters(), mode: 'weak', subject: '物理', due: 'due', diffMin: '3', labels: ['易错'] };
  assert.deepEqual(A.chips(f).map(c => c.label), ['科目 物理', '复习时间 需复习', '难度 ≥ 3', '标记 易错']);
  assert.deepEqual(A.clearField(f, 'label:易错').labels, []);
  assert.equal(A.clearField(f, 'subject').subject, '');
  assert.deepEqual(A.resetFilters(f), { ...A.emptyFilters(), mode: 'weak' }, '清除筛选保留推荐方式');
  const list = [{ uid: 'a', difficulty: 4 }, { uid: 'b', difficulty: 8 }, { uid: 'c' }];
  const selected = new Map([['z', { uid: 'z' }], ['a', { uid: 'a', old: true }]]);
  const merged = A.mergeSelection(selected, list.slice(0, 2));
  assert.deepEqual([...merged.keys()], ['z', 'a', 'b']);
  assert.equal(merged.get('a'), list[0]);
  assert.equal(selected.get('a').old, true);
  assert.equal(A.estimateMinutes(list), 6 + 12 + 8);
  assert.equal(A.hiddenSelected(new Map([['a', {}], ['z', {}]]), list), 1);
  assert.deepEqual(A.emptyState({ data: [] }, '', 2), { title: '目前没有可安排的新题。 还有 2 个计划待完成，可以接着复习。', action: 'plans' });
  assert.deepEqual(A.emptyState({ data: [{}] }, '', 2), { title: '没有符合这些条件的题目，试试放宽筛选。', action: 'reset' });
  assert.equal(A.emptyState({ loading: true }, '', 0).action, null);
  assert.equal(A.emptyState({ data: [{}], onlySelected: true }, '', 0).title, '当前筛选内没有已选题。可关闭「只看已选」或清除筛选。');
  const store = new Map();
  const storage = { getItem: k => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) };
  assert.equal(A.readView(storage), 'list');
  A.writeView(storage, 'gallery');
  assert.equal(A.readView(storage), 'gallery');
  assert.equal(A.readView({ getItem() { throw new Error('denied'); } }), 'list');
});

test('候选默认按池内价值，今日成员展示副本排末，仍可分别勾选和取消', () => {
  assert.equal(A.emptyFilters().sort, 'value-desc');
  const items = [
    { uid: 'early', question_id: 'q-early', value_pool: 'early', value_rank: 1, value_score: 30 },
    { uid: 'review2', question_id: 'q-review2', value_pool: 'review', value_rank: 2, value_score: 0 },
    { uid: 'new', question_id: 'q-new', value_pool: 'new', value_rank: 1, value_score: 100 },
    { uid: 'review1', question_id: 'q-review1', value_pool: 'review', value_rank: 1, value_score: 100 },
  ].map(item => ({ ...item, difficulty: 5 }));
  const before = items.map(item => item.uid);
  const filtered = A.filterCandidates(items, A.emptyFilters(), filterAll);
  assert.deepEqual(filtered.map(item => item.uid), ['review1', 'review2', 'new', 'early']);
  const shown = A.candidateDisplayOrder(filtered, [items[3]]);
  assert.deepEqual(shown.map(item => item.uid), ['review2', 'new', 'early', 'review1']);
  assert.deepEqual(filtered.map(item => item.uid), ['review1', 'review2', 'new', 'early']);
  assert.deepEqual(items.map(item => item.uid), before);
  const selected = A.mergeSelection(new Map([['q-review1', items[3]]]), [items[3], items[2]]);
  assert.deepEqual([...selected.keys()], ['q-review1', 'q-new']);
  assert.equal(A.hiddenSelected(selected, [items[2]]), 1);
  selected.delete('q-review1');
  assert.deepEqual([...selected.keys()], ['q-new']);
});

test('手动折叠时筛选可见，空已选无底栏，主生成入口按选择状态切换且共享提交态', () => {
  const candidate = { question_id: 'q1', uid: '数学-1', subject: '数学', category: '函数', difficulty: 5,
    mastery_semantics: 'answer-v1', mastery: .3999, recall: .99, value_pool: 'review', value_score: 0, value_rank: 1,
    group: '数学', kind: 'review', reason: { text: '需要复习' }, due_date: '2026-11-29' };
  const today = { data: { items: [candidate], groups: [{ subject: '数学', count: 1, minutes: 8 }], plan: {
    date: '2026-12-01', suggested_count: 10, composition: { review: 1 }, warnings: [], backlog: { leech: 0 },
    capacity: { recent: [], next: [], today_done: 0 },
  } }, draft: '10', count: null, loading: false, showLoading: false, error: false, folded: new Set(), leaving: [] };
  const state = { ...A.arrange, filters: { ...A.emptyFilters(), subject: '数学' }, data: [candidate], selected: new Map(), manual: false };
  const env = { facets: { subjects: ['数学'], categories: ['函数'], ktags: [] }, labels: [], chips: A.chips(state.filters),
    today, shown: [candidate], filtered: [candidate], empty: {}, problem: '', hidden: 0, minutes: 8, confirmDisabled: true };
  let markup = arrangeView(state, env).text;
  assert.match(markup, /<details id="rec-manual-pick"[^>]*>/);
  assert.doesNotMatch(markup.match(/<details id="rec-manual-pick"[^>]*>/)[0], / open/);
  assert.ok(markup.indexOf('id="rec-filter-chips"') < markup.indexOf('id="rec-manual-pick"'));
  assert.match(markup, /科目 数学/);
  assert.doesNotMatch(markup, /id="rec-selection-bar-v2"/);
  assert.equal((markup.match(/ui-btn--primary/g) || []).length, 1);
  const checkbox = markup.match(/<input type="checkbox"[^>]+>/)[0];
  assert.match(checkbox, /data-arg="q1"/);
  assert.doesNotMatch(checkbox, /disabled/);
  state.selected = new Map([['q1', candidate]]); env.confirmDisabled = false;
  markup = arrangeView(state, env).text;
  assert.match(markup, /用已选的1题生成计划/);
  assert.equal((markup.match(/ui-btn--primary/g) || []).length, 1);
  assert.doesNotMatch(markup.match(/<button[^>]+id="today-generate"[^>]*>/)[0], /ui-btn--primary/);
  state.submitting = true; env.confirmDisabled = true;
  markup = arrangeView(state, env).text;
  for (const id of ['today-generate', 'rec-confirm']) assert.match(markup.match(new RegExp(`<button[^>]+id="${id}"[^>]*>`))[0], /disabled/);
  assert.match(markup, /checked[^>]*data-change="schedule.toggle"/);
});
