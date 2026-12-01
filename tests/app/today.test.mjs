import test from 'node:test';
import assert from 'node:assert/strict';
import { emptyFilters } from '../../assets/app/features/schedule/arrange.js';
import { recallCells, rhythmDays, rhythmLevel, questionSnippet, shortReason, todayComposition, todayExplanation, todayPips, todayQuery, todayWarnings } from '../../assets/app/features/schedule/today.js';
import { todayView } from '../../assets/app/features/schedule/today-view.js';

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

test('题位新题只合并展示类别，保留后端编排的稳定身份顺序', () => {
  assert.deepEqual([null, 0, 0.01, 0.4, 0.62, 1].map(recallCells), [null, 0, 1, 2, 4, 5]);
  const pips = todayPips([
    { question_id: 'abc', uid: 'M-0002', reason: { code: 'new_backlog' } },
    { question_id: 'xyz', uid: 'M-0001', kind: 'killed_review' },
  ]);
  assert.deepEqual(pips.map(pip => [pip.key, pip.kind, pip.id, pip.label]), [
    ['abc', 'new', 'today-card-abc', 'M-0002 · 新题'],
    ['xyz', 'killed_review', 'today-card-xyz', 'M-0001 · 击杀复核'],
  ]);
});

test('容量告警优先，折叠提示仍保留完整文本，按业务日关闭欢迎提示', () => {
  const warnings = [
    { code: 'welcome_back', level: 'info' }, { code: 'intake_high', level: 'warn' },
    { code: 'capacity_short', level: 'warn' }, { code: 'leech_pending', level: 'info' },
  ];
  assert.deepEqual(todayWarnings(warnings, false).map(w => w.code), ['capacity_short', 'intake_high', 'welcome_back']);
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
  assert.match(lines.join('\n'), /目标可调范围.*稳定度/);
  assert.match(lines[3], /2.1.*40 道.*5 道/);
  assert.match(lines[4], /基础顺位.*配额.*计划占位.*重练名额.*科目均衡.*补位/);
  assert.match(lines[5], /1 道.*32 次.*0.97/);
});

export function todayFixture() {
  const kinds = ['new_fresh', 'new_backlog', 'review', 'review', 'killed_review', 'relearn', 'early', 'early', 'review', 'review'];
  const items = kinds.map((kind, index) => ({ question_id: `qid-${index}`, uid: `M-${String(index + 1).padStart(4, '0')}`,
    subject: ['数学', '物理', '化学'][index % 3], group: ['数学', '物理', '化学'][index % 3], category: '综合', difficulty: 5,
    reason: { code: kind, text: `${kind}的完整基础理由` }, _source: kind === 'early' ? 'proficiency' : 'due',
    recall: kind.startsWith('new') ? null : .99, mastery: kind.startsWith('new') ? null : .3999,
    mastery_semantics: 'answer-v1', value_pool: kind.startsWith('new') ? 'new' : kind === 'early' ? 'early' : 'review',
    value_rank: 10 - index, value_score: index === 2 ? 0 : 100 - index, value_reason: `第${index + 1}道基础理由`,
    stage: 2, last_review: '2026-11-29', due_date: '2026-11-28' }));
  const groups = ['数学', '物理', '化学'].map(subject => ({ subject, count: items.filter(item => item.subject === subject).length, minutes: 12 }));
  return { data: { items, groups, plan: { date: '2026-12-01', suggested_count: 10, target_recall: .8, target_range: [.75, .92],
    composition: { new_fresh: 1, new_backlog: 1, review: 4, killed_review: 1, relearn: 1, early: 2 },
    capacity: { recent: [{ date: '2026-11-30', done: 0 }], next: [{ date: '2026-12-02', cap: 10 }], today_done: 3 },
    backlog: { leech: 1 }, warnings: [{ code: 'capacity_short', level: 'warn', text: '容量不足的完整提示' }, { code: 'welcome_back', level: 'info', text: '欢迎回来完整提示' }] } },
    loading: false, showLoading: false, error: false, zero: false, count: null, draft: '10', inputError: '', dismissed: false,
    folded: new Set(), leaving: [], expanded: '', tipsOpen: false, rhythmDate: '' };
}

test('五类组成保留提前巩固，合并新题不回写原组成；击杀日期只取last_review', () => {
  const state = todayFixture();
  const before = JSON.stringify(state.data.plan.composition);
  assert.deepEqual(todayComposition(state.data.plan.composition), [
    { kind: 'new', label: '新题', count: 2 }, { kind: 'review', label: '复习', count: 4 },
    { kind: 'killed_review', label: '击杀复核', count: 1 }, { kind: 'relearn', label: '重练', count: 1 },
    { kind: 'early', label: '提前巩固', count: 2 },
  ]);
  assert.equal(JSON.stringify(state.data.plan.composition), before);
  assert.equal(shortReason({ kind: 'killed_review', stage: 3, last_review: '2026-11-29', killed_date: '2026-11-01' }), '已击杀第3档 · 上次练习11/29');
  assert.equal(shortReason({ kind: 'killed_review', stage: 2, killed_date: '2026-11-01' }), '已击杀第2档 · 练习日期未记录');
  assert.match(shortReason({ kind: 'killed_review', last_review: 'bad' }), /练习日期未记录/);
});

test('题干摘要按原详情降级，图片有明确展开入口，不执行题干内容', () => {
  assert.equal(questionSnippet({ question: '第一行\n  第二行 $x+1$' }), '第一行 第二行 $x+1$');
  assert.equal(questionSnippet({ question: '![题图](/images/x.png)' }), '图片题 · 点击展开');
  assert.equal(questionSnippet({ question: '![[示意图.svg]]' }), '图片题 · 点击展开');
  assert.equal(questionSnippet({ question: '<img src="x">' }), '图片题 · 点击展开');
  assert.equal(questionSnippet({ question: '<script>x</script>' }), '<script>x</script>');
  assert.match(questionSnippet({ _fallback: true }), /暂不可用/);
});

test('今日推荐默认十行折叠，单次仅展开一道且保持响应及来源原序', () => {
  const state = todayFixture(), before = JSON.stringify(state.data);
  const markup = todayView(state, false, '').text;
  assert.equal((markup.match(/data-card-key=/g) || []).length, 10);
  assert.equal((markup.match(/data-preview-kind="full"/g) || []).length, 0);
  assert.match(markup, /今天10题.*新题2 · 复习4 · 击杀复核1 · 重练1 · 提前巩固2/s);
  assert.match(markup, /掌握度 39%/);
  assert.match(markup, /价值 0/);
  assert.doesNotMatch(markup, /sch-today__facts|第三个新徽标|记忆预测 99/);
  state.expanded = 'qid-4';
  const opened = todayView(state, false, '').text;
  assert.equal((opened.match(/data-preview-kind="full"/g) || []).length, 1);
  assert.match(opened, /aria-expanded="true" aria-controls="today-card-qid-4-body"/);
  assert.match(opened, /data-question-id="qid-4" data-preview-kind="full".*data-morph="skip"/);
  assert.equal(JSON.stringify(state.data), before);
});

test('一种类别只显示组成文字，失败与零题不提供可执行主生成按钮', () => {
  const state = todayFixture();
  state.data.plan.composition = { new_fresh: 5, new_backlog: 5 };
  let markup = todayView(state, false, '').text;
  assert.doesNotMatch(markup, /data-pip-key=/);
  assert.match(markup, /新题 10/);
  const generate = text => text.match(/<button[^>]+id="today-generate"[^>]*>/)[0];
  assert.match(generate(markup), /ui-btn--primary/);
  assert.doesNotMatch(generate(todayView(state, false, '', 2).text), /ui-btn--primary/);
  assert.match(generate(todayView(state, true, '').text), /disabled/);
  state.error = true;
  markup = todayView(state, false, '').text;
  assert.match(generate(markup), /disabled/);
  assert.doesNotMatch(generate(markup), /ui-btn--primary/);
  state.error = false; state.zero = true; state.data.items = [];
  markup = todayView(state, false, '').text;
  assert.match(markup, /今天没有可新增的题/);
  assert.match(generate(markup), /disabled/);
  assert.doesNotMatch(generate(markup), /ui-btn--primary/);
});
