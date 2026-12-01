import test from 'node:test';
import assert from 'node:assert/strict';
import { emptyFilters } from '../../assets/app/features/schedule/arrange.js';
import { recallCells, rhythmDays, rhythmLevel, todayExplanation, todayPips, todayQuery, todayWarnings } from '../../assets/app/features/schedule/today.js';

test('节奏条按日期取过去 7 天、今天和未来 6 天，休息和今日 0 分开', () => {
  const recent = Array.from({ length: 14 }, (_, i) => ({ date: `2026-12-${15 - i < 10 ? '0' : ''}${15 - i}`, done: i }));
  const next = Array.from({ length: 7 }, (_, i) => ({ date: `2026-12-${15 + i}`, cap: i + 20 }));
  const rows = rhythmDays({ date: '2026-12-15', capacity: { recent, next, today_done: 2 } });
  assert.equal(rows.length, 14);
  assert.deepEqual([rows[0].date, rows[6].date, rows[7].count, rows[8].count, rows.at(-1).date], ['2026-12-08', '2026-12-14', 2, 21, '2026-12-21']);
  assert.deepEqual([0, 1, 5, 6, 11, 16, 21, 26, 99].map(rhythmLevel), [0, 1, 1, 2, 3, 4, 5, 6, 6]);
  recent[2].done = 0;
  assert.equal(rhythmDays({ date: '2026-12-15', capacity: { recent, next } }).find(row => row.date === '2026-12-13').rest, true);
  assert.equal(rhythmDays({ date: '2026-12-15', capacity: { recent, next } })[7].rest, false);
});

test('电量区分新题和 0% 回忆，题位使用后端编排的稳定身份顺序', () => {
  assert.deepEqual([null, 0, 0.01, 0.4, 0.62, 1].map(recallCells), [null, 0, 1, 2, 4, 5]);
  const pips = todayPips([
    { question_id: 'abc', uid: 'M-0002', reason: { code: 'new_backlog' } },
    { question_id: 'xyz', uid: 'M-0001', kind: 'killed_review' },
  ]);
  assert.deepEqual(pips.map(pip => [pip.key, pip.kind, pip.id, pip.label]), [
    ['abc', 'new_backlog', 'today-card-abc', 'M-0002 · 积压新题'],
    ['xyz', 'killed_review', 'today-card-xyz', 'M-0001 · 击杀复核'],
  ]);
});

test('最多两个提示，先显示容量告警，按业务日关闭欢迎提示', () => {
  const warnings = [
    { code: 'welcome_back', level: 'info' }, { code: 'intake_high', level: 'warn' },
    { code: 'capacity_short', level: 'warn' }, { code: 'leech_pending', level: 'info' },
  ];
  assert.deepEqual(todayWarnings(warnings, false).map(w => w.code), ['capacity_short', 'intake_high']);
  assert.equal(todayWarnings(warnings.filter(w => w.level === 'info'), true).length, 0);
});

test('今日推荐独立请求保留筛选、0 题覆盖和重复标签，不下载全部候选', () => {
  const filters = { ...emptyFilters(), subject: '数学', ktag: '圆', text: ' ABC ', tag: '已击杀', due: '3days',
    diffMin: '3', masteryMax: '35', labels: ['错题', '月考'], labelMode: 'all',
    entryDateMode: 'custom', entryDateFrom: '2026-11-01', entryDateTo: '2026-11-30' };
  const url = new URL(todayQuery(filters, 0), 'http://localhost');
  assert.equal(url.pathname, '/api/recommend');
  assert.deepEqual(Object.fromEntries(url.searchParams), {
    due_count: '0', prof_count: '0', count: '0', subject: '数学', knowledge_tag: '圆', label_mode: 'all',
    text: 'abc', tag: '已击杀', due_filter: '3days', difficulty_min: '3', difficulty_max: '10',
    mastery_max: '0.35', entry_from: '2026-11-01', entry_to: '2026-11-30', label: '月考',
  });
  assert.deepEqual(url.searchParams.getAll('label'), ['错题', '月考']);
  assert.equal(new URL(todayQuery(emptyFilters(), null), 'http://localhost').searchParams.has('count'), false);
});

test('解释面板用后端给的 14 天练习量、积压和本批构成', () => {
  const lines = todayExplanation({ capacity: { weekend_source: 'default', weekend: 25, weekday: 10, horizon_total: 200 },
    target_recall: 0.78, backlog: { old: 20, new: 40 }, composition: { new_fresh: 3, new_backlog: 2, relearn: 1 },
    intake_per_day: 2.1, kappa_samples: 32, kappa: 0.97 });
  assert.match(lines[0], /周末默认练 25.*200/);
  assert.match(lines[1], /78%.*20 道/);
  assert.match(lines[2], /2.1.*40 道.*5 道/);
  assert.match(lines[3], /基础顺位.*配额.*科目均衡/);
  assert.match(lines[4], /1 道.*32 次.*0.97/);
});
