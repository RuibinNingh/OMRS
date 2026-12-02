// 仪表盘：真实掌握度、今日完成、三类独立行动与可访问的筛选入口。
import test from 'node:test';
import assert from 'node:assert/strict';
import { buildPlan, activeItems, daysSince, weakestGroup, recentReviewCount, daysSinceLastReview, dayKey, LEVELS, lowMasteryPreset } from '../../assets/app/features/dashboard/plan.js';
import { todaySummary, kpis, heatmap, weakSubjects, weakCategories, visiblePlan, dateStamp, compositionRows,
  activityDay, forecastDays, recentAchievements } from '../../assets/app/features/dashboard/state.js';
import { view } from '../../assets/app/features/dashboard/view.js';
import { filtersFromFields } from '../../assets/app/features/questions/state.js';

const TODAY = new Date(2026, 8, 25);
const ago = n => dayKey(new Date(2026, 8, 25 - n));
const dueDays = item => (item.due_date ? Math.round((new Date(`${item.due_date}T00:00`) - TODAY) / 864e5) : null);
const item = over => ({ mastery_semantics: 'answer-v1', recall: .99, uid: 'X1', subject: '数学', category: '甲', difficulty: 5, mastery: .45, attempts: 2,
  last_review: ago(3), due_date: dayKey(new Date(2026, 8, 35)), tag: '#状态/待攻克', is_leech: false, ...over });
const env = over => ({ items: [], data: {}, sessions: [], dueDays, today: TODAY, ...over });
const render = base => String(view({ ready: true, error: '', today: todaySummary(base), plan: buildPlan(base), showAll: false,
  kpis: kpis(base.data), heat: heatmap({}, TODAY), weak: weakSubjects(base.items), recent: { phase: 'ready', commits: [], error: '' }, recentRows: [] }));

test('空题库仅今天卡提供录题入口，行动推荐整块隐藏', () => {
  const base = env({});
  assert.deepEqual(buildPlan(base), []);
  assert.deepEqual(todaySummary(base).actions, [{ label: '去录入题目', primary: true, go: 'page', page: 'create' }]);
  const result = render(base);
  assert.match(result, /题库还是空的/);
  assert.doesNotMatch(result, /dsh-plan|data-today-progress/);
});

test('行动只含顽固、严格低掌握和后端练习量不足提示，按级别排列', () => {
  const plan = buildPlan(env({
    items: [item({ uid: 'low', mastery: .3999 }), item({ uid: 'edge', mastery: .4 }), item({ uid: 'leech', mastery: .1, is_leech: true }),
      item({ uid: 'new', mastery: null, recall: null, attempts: 0 }), item({ uid: 'stop', mastery: 0, suspended: true, is_leech: true }),
      item({ uid: 'old-cache', mastery: .1, mastery_semantics: undefined })],
    data: { review_alert: { plan: { backlog: { old: 50 }, warnings: [{ code: 'capacity_short', text: '练习量跟不上，积压会上升。' }] } } },
    sessions: [{ session_id: 'EXP-1', status: 'active', count: 9 }],
  }));
  assert.deepEqual(plan.map(row => row.key), ['leech', 'low_mastery', 'capacity_short']);
  assert.equal(plan[0].metric, '1');
  assert.equal(plan[1].metric, '2');
  assert.equal(plan[2].detail, '练习量跟不上，积压会上升。');
  assert.deepEqual(plan[2].actions[0], { label: '调整题量', go: 'page', page: 'settings?section=data&focus=weekday_capacity' });
  const ranks = plan.map(row => LEVELS[row.level].rank);
  assert.deepEqual(ranks, [...ranks].sort((a, b) => a - b));
  assert.ok(plan.every(row => row.actions.length === 1 && !row.actions[0].primary));
});

test('新题、积压、旧计划和长期未练均不重复产生行动条目', () => {
  const base = env({ items: [item({ mastery: .8, last_review: ago(100) }), item({ uid: 'N1', mastery: null, recall: null, attempts: 0 })],
    data: { daily_trend: { [ago(30)]: 5 }, review_alert: { plan: { backlog: { old: 100, new: 50 }, warnings: [{ code: 'intake_high', text: '录入多' }] } } },
    sessions: [{ status: 'active', count: 20 }] });
  assert.deepEqual(buildPlan(base), []);
  assert.doesNotMatch(render(base), /dsh-plan|一次都没练|还没录反馈|天没碰|没有积压，节奏正常/);
});

test('在用集合包含击杀题但始终排除停用和归档，低掌握仍按真实字段判断', () => {
  const rows = [item({ uid: 'sleep', mastery: 1, tag: '#状态/已击杀', is_revived: false }),
    item({ uid: 'due', mastery: 1, tag: '#状态/已击杀', is_revived: true }),
    item({ uid: 'stop', mastery: 0, suspended: true }), item({ uid: 'archive', mastery: 0, archived: true })];
  assert.deepEqual(activeItems(rows).map(row => row.uid), ['sleep', 'due']);
  assert.deepEqual(buildPlan(env({ items: rows })), []);
});

test('低掌握预设明确清冲突范围，按科目跳转仍使用严格小于40%的共享谓词', () => {
  const preset = lowMasteryPreset('数学');
  assert.equal(preset['q-filter-low-mastery'], '1');
  assert.equal(preset['q-filter-subj'], '数学');
  for (const key of ['q-search', 'q-filter-category', 'q-filter-tag', 'q-filter-due', 'q-filter-entry-date', 'q-filter-entry-date-from', 'q-filter-entry-date-to']) assert.equal(preset[key], '');
  assert.deepEqual([preset['q-filter-mastery-min'], preset['q-filter-mastery-max']], ['0', '100']);
  const filters = filtersFromFields(preset, []);
  assert.equal(filters.lowMastery, true);
  assert.equal(filters.subject, '数学');
  assert.equal(filters.sort, 'mastery-asc');
  assert.deepEqual([filters.masteryMin, filters.masteryMax, filters.due, filters.tag], [0, 100, '', '']);
  assert.equal(lowMasteryPreset()['q-filter-subj'], '');
});

test('todaySummary读取后端建议和完成值，五类非零组成合并新题', () => {
  const value = todaySummary(env({ items: [item({})], data: { review_alert: { plan: { suggested_count: 10,
    capacity: { today_done: 3 }, composition: { new_fresh: 2, new_backlog: 2, review: 2, killed_review: 1, relearn: 1, early: 2 } } } } }));
  assert.equal(value.target, 10);
  assert.equal(value.done, 3);
  assert.equal(value.progress, 30);
  assert.equal(value.completion, '已完成 3 / 10');
  assert.equal(value.note, '新题 4 · 复习 2 · 击杀复核 1 · 重练 1 · 提前巩固 2');
  assert.deepEqual(value.composition.map(row => row.kind), ['new', 'review', 'killed_review', 'relearn', 'early']);
  assert.deepEqual(value.actions, [{ label: '开始', primary: true, go: 'review' }]);
  assert.equal(value.stamp, '9 月 25 日 · 星期五');
  assert.deepEqual(compositionRows({ review: 2, new_backlog: 0, early: 0 }), [{ kind: 'review', label: '复习', count: 2 }]);
});

test('42/10超额显示32且进度填满，大数字仍为后端建议10', () => {
  const base = env({ items: [item({})], data: { review_alert: { plan: { suggested_count: 10, capacity: { today_done: 42 }, composition: { review: 10 } } } } });
  const value = todaySummary(base), result = render(base);
  assert.equal(value.target, 10);
  assert.equal(value.done, 42);
  assert.equal(value.progress, 100);
  assert.equal(value.completion, '已完成 42 题，超出 32');
  assert.match(result, /data-today-completion>已完成 42 题，超出 32/);
  assert.match(result, /data-today-progress[^>]*max="100" value="100"/);
  assert.doesNotMatch(result, /ui-question-pips|value="420"|约.*消化/);
});

test('零建议、仅新题或空组成不除零，也不把已完成数减成新题量', () => {
  const base = env({ items: [item({ mastery: null, recall: null, attempts: 0 })], data: { review_alert: { plan: { suggested_count: 0, capacity: { today_done: 42 }, composition: {} } } } });
  const value = todaySummary(base), result = render(base);
  assert.equal(value.target, 0);
  assert.equal(value.progress, 0);
  assert.equal(value.completion, '今天无需新增计划 · 已完成 42 题');
  assert.equal(value.note, '今天暂无新增题目');
  assert.match(result, /data-today-progress[^>]*value="0"/);
  assert.doesNotMatch(result, /Infinity|NaN|dsh-plan/);
});

test('KPI使用真实均值并增加可聚焦的没掌握入口，空样本显示—', () => {
  const data = { total: 40, killed: 10, attacking: 30, avg_mastery: .164, low_mastery: 2, suspended: 2 };
  const rows = kpis(data);
  assert.deepEqual(rows.map(row => row.value), ['40', '10', '30', '16%', '2', '2']);
  assert.equal(rows.find(row => row.key === 'low').action, 'lowMastery');
  assert.equal(rows[1].hint, '25% 击杀率');
  assert.equal(kpis({ avg_mastery: null }).find(row => row.key === 'avg').value, '—');
  const result = render(env({ items: [item({})], data }));
  assert.match(result, /<button[^>]+data-action="dashboard.lowMastery"[^>]+aria-label="查看没掌握的 2 道题"/);
});

test('薄弱科目仅计已练在用样本，显示低掌握数，原始均值优先于取整显示值', () => {
  const group = (subject, mastery, n = 5) => Array.from({ length: n }, (_, index) => item({ uid: `${subject}${index}`, subject, mastery }));
  const rows = weakSubjects([...group('数学', .3999), ...group('物理', .4), ...group('化学', .7),
    ...group('英语', 0, 4), item({ subject: '英语', mastery: null, recall: null, attempts: 0 }),
    item({ subject: '数学', mastery: 0, suspended: true }), item({ subject: '数学', mastery: 0, archived: true })]);
  assert.deepEqual(rows.map(row => [row.key, row.pct, row.tone, row.count, row.low]), [
    ['数学', 39, 'danger', 5, 5], ['物理', 40, 'warning', 5, 0], ['化学', 70, 'warning', 5, 0],
  ]);
  const result = render(env({ items: group('数学', .1), data: {} }));
  assert.match(result, /没掌握 5 道/);
  assert.match(result, /data-action="dashboard.weak" data-arg="数学"/);
});

test('薄弱科目均值相同时科目名稳定排序，新题和旧缓存不凑门槛', () => {
  const group = subject => Array.from({ length: 5 }, (_, index) => item({ uid: `${subject}${index}`, subject, mastery: .8 }));
  const rows = weakSubjects([...group('物理'), ...group('数学')]);
  const reversed = weakSubjects([...group('数学'), ...group('物理')]);
  assert.deepEqual(rows.map(row => row.key), reversed.map(row => row.key));
  assert.deepEqual(weakSubjects([item({ mastery: 0 }), item({ mastery: null, recall: null }),
    item({ mastery_semantics: undefined, mastery: .2 })]), []);
});

test('日期和热力保持既有业务日语义，30格不受行动推荐去重影响', () => {
  assert.equal(dueDays(item({ due_date: ago(9) })), -9);
  assert.equal(daysSince('2026/09/20', TODAY), 5);
  assert.equal(daysSince('bad', TODAY, 7), 7);
  assert.equal(daysSince('2026-02-30', TODAY, 7), 7);
  assert.equal(recentReviewCount({ [ago(0)]: 2, [ago(6)]: 3, [ago(7)]: 9 }, TODAY, 7), 5);
  assert.equal(daysSinceLastReview({}, TODAY), null);
  assert.equal(daysSinceLastReview({ [ago(2)]: 1, [ago(9)]: 3, [ago(1)]: 0 }, TODAY), 2);
  assert.equal(dateStamp(new Date(2026, 0, 4)), '1 月 4 日 · 星期日');
  const heat = heatmap({ [ago(0)]: 8, [ago(1)]: 2, [ago(29)]: 1, [ago(30)]: 50 }, TODAY);
  assert.equal(heat.days.length, 30);
  assert.deepEqual([heat.total, heat.active, heat.peak], [11, 3, 8]);
  assert.deepEqual(heat.ticks, ['8/27', '今天']);
  assert.equal(weakestGroup([item({})], 'subject', 3), null);
  assert.equal(visiblePlan([], false).rows.length, 0);
});

test('继续入口只接活动计划的真实pending，不把暂停、跳过或停用计入待录', () => {
  const value = todaySummary(env({ items: [item({})], sessions: [
    { session_id: 'paused', status: 'paused', progress: { pending: 9 } },
    { session_id: 'done', status: 'active', progress: { pending: 0, skipped: 5 } },
    { session_id: 'EXP-1', status: 'active', progress: { pending: 3 } },
    { session_id: 'EXP-2', status: 'active', progress: { pending: 2 } },
  ] }));
  assert.equal(value.pending, 5);
  assert.deepEqual(value.actions[0], { label: '继续已有计划 · 3 题待录', primary: true, go: 'feedback', session: 'EXP-1' });
  assert.equal(value.actions[1].go, 'review');
});

test('分类按科目隔离，五个真实已练样本才纳入，原值排序且小于40%严格筛选', () => {
  const group = (category, mastery, overrides = {}) => Array.from({ length: 5 }, (_, i) => item({ uid: `${category}${i}`, category, mastery, ...overrides }));
  const rows = weakCategories([...group('甲', .4), ...group('乙', .3999), ...group('乙', 0, { subject: '物理' }),
    ...group('丙', null, { recall: null }), item({ category: '乙', mastery: 0, suspended: true }),
    item({ category: '乙', mastery: 0, archived: true })], '数学');
  assert.deepEqual(rows.map(row => [row.key, row.pct, row.count, row.low]), [['乙', 39, 5, 5], ['甲', 40, 5, 0]]);
  const preset = lowMasteryPreset('数学', '乙');
  assert.deepEqual([preset['q-filter-subj'], preset['q-filter-category'], preset['q-filter-low-mastery']], ['数学', '乙', '1']);
});

test('零基期不造百分比，选中空活动日不借用今天题目，跨日无效选择回退到今天', () => {
  const heat = heatmap({ [ago(0)]: 8 }, TODAY);
  assert.equal(heat.change, '—');
  const data = { daily_activity: { [ago(0)]: { count: 8, correct: 5, wrong: 3, subjects: { 数学: 8 }, questions: [{ uid: 'A' }], question_count: 1 } } };
  assert.equal(activityDay(data, ago(1), heat).count, 0);
  assert.deepEqual(activityDay(data, ago(1), heat).questions, []);
  assert.equal(activityDay(data, '2020-01-01', heat).key, ago(0));
  assert.equal(activityDay(data, ago(0), heat).correct, 5);
});

test('负荷只取明天起7天，变动容量保持独立，零负荷不产生NaN', () => {
  const data = { forecast: { days: [
    { date: ago(0), due: 999, cap: 10 },
    ...Array.from({ length: 9 }, (_, i) => ({ date: dayKey(new Date(2026, 8, 26 + i)), due: i === 1 ? 12 : 0, cap: i === 1 ? 20 : 10 })),
  ] } };
  const model = forecastDays(data, TODAY, '2026-09-27');
  assert.equal(model.days.length, 7);
  assert.equal(model.selected, '2026-09-27');
  assert.deepEqual([model.days[1].dueHeight, model.days[1].capHeight], [60, 100]);
  assert.ok(model.days.every(row => Number.isFinite(row.dueHeight)));
  assert.deepEqual(forecastDays({}, TODAY).days, []);
});

test('成果摘要只取未撤销反馈的提交时科目，不把当前分类和正文补作历史', () => {
  const row = { seq: 2, commit_id: 'C2', source: 'api', commit_type: 'review.batch_submit', created_at: '2026-09-25T01:00:00Z',
    payload: { feedbacks: [{ uid: 'A', subject: '数学', is_correct: true, question_summary: '<旧题>' }, { uid: 'B', subject: '物理', is_correct: false }] } };
  const result = recentAchievements([row], { retracted_reviews: ['C2:0'] });
  assert.equal(result[0].meta, '物理 1 题');
  assert.deepEqual(result[0].snippets, []);
  assert.equal(result[0].detail, '提交时 0 对 · 1 错 · 1 条已撤销');
});
