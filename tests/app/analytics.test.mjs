// 数据复盘（features/data）的纯函数与图：刻度、自然周补零、近 4 周对比、到期含逾期、科目与标记分组、六张分布图、三态横条。
import test from 'node:test';
import assert from 'node:assert/strict';
import * as S from '../../assets/app/features/data/state.js';
import { activeItems } from '../../assets/app/features/data/progress.js';
import { stackBar, columnChart, weeklyChart, dueChart } from '../../assets/app/features/data/charts.js';

const item = (uid, over = {}) => ({ uid, subject: '数学', category: '代数', difficulty: 5, recall: 0.8, mastery: 0.2, mastery_semantics: 'answer-v1', labels: [], ...over });
const ITEMS = [
  item('A', { is_killed: true, mastery: 1, revive_stage: 2 }), item('B', { labels: ['乙', '甲', '甲'] }), item('C', { category: '几何', recall: null, mastery: null }),
  item('D', { subject: '物理', category: '代数', difficulty: 12 }), item('E', { subject: '物理', category: '代数', labels: ['甲', ' '] }), item('F', { subject: '', category: '', recall: null }),
];

test('比例与刻度：空值显示破折号，刻度是整数且盖住最大值', () => {
  assert.deepEqual([S.pct(null), S.pct(undefined), S.pct(0.619), S.pct(0)], ['—', '—', '62%', '0%']);
  assert.deepEqual([S.ticks(0), S.ticks(3), S.ticks(38), S.ticks(117, 2)], [[0, 1], [0, 1, 2, 3], [0, 10, 20, 30, 40], [0, 60, 120]]);
  for (const max of [1, 7, 38, 119, 245, 254, 999, 12345]) {
    const t = S.ticks(max);
    assert.ok(t.at(-1) >= max && t.length <= 5 && t.every(Number.isInteger), `${max} → ${t}`);
  }
});

test('自然周：编号与 ISO 一致并跨年，没练习的周补零', () => {
  assert.equal(S.weekKey(new Date(2026, 11, 21)), '2026-W52');
  assert.equal(S.weekKey(new Date(2026, 11, 28)), '2026-W53');
  assert.equal(S.weekKey(new Date(2027, 0, 4)), '2027-W01');
  const rows = S.weeks([{ week: '2026-W50', reviews: 10, correct: 4 }, { week: '2026-W52', reviews: 6, correct: 6 }], '2026-12-26');
  assert.equal(rows.length, 12);
  assert.deepEqual(rows.slice(-3).map(r => [r.label, r.reviews, r.accuracy]), [['12/7', 10, 0.4], ['12/14', 0, null], ['12/21', 6, 1]]);
  assert.equal(S.weeks([], '2026-12-27').at(-1).key, '2026-W52', '周日仍属本周');
  assert.equal(S.weeks([], '2026-12-28').at(-1).key, '2026-W53', '周一进入新一周');
  assert.deepEqual(S.recent(rows), { now: { reviews: 16, accuracy: 0.625 }, before: { reviews: 0, accuracy: null } });
});

test('到期：逾期算进今天，之后按当天；没有预测时为空', () => {
  const days = S.dueDays({ overdue: 36, days: [{ date: '2026-12-26', due: 2, cap: 3.75 }, { date: '2026-12-27', due: 1, cap: 10 }] });
  assert.deepEqual(days.map(d => [d.label, d.due, d.cap]), [['今天', 38, 3.75], ['12/27', 1, 10]]);
  assert.deepEqual(S.dueDays(), []);
  assert.equal(S.todayOf({ forecast: { days: [{ date: '2026-12-26' }] }, generated_at: '2026-12-25 23:00:00' }), '2026-12-26');
  assert.equal(S.todayOf({ generated_at: '2026-12-25 23:00:00' }), '2026-12-25');
});

test('科目与标记分组：未掌握多的在前，同名分类不串科目，缺正确率为空', () => {
  const a = { subjects: [{ subject: '数学', accuracy: 0.5 }], categories: [{ subject: '数学', category: '代数', accuracy: 0.4 }, { subject: '物理', category: '代数', accuracy: 0.9 }],
    accuracy: { by_label: [{ label: '甲', accuracy: 0.7 }] } };
  const rows = S.subjectRows(a, ITEMS);
  assert.deepEqual(rows.map(r => [r.name, r.total, r.counts, r.accuracy]), [['物理', 2, [0, 2, 0], null], ['数学', 3, [1, 1, 1], 0.5], ['未分类', 1, [0, 0, 1], null]]);
  assert.equal(rows[0].categories[0].accuracy, 0.9);
  assert.deepEqual(rows[1].categories.map(c => [c.name, c.total, c.accuracy]), [['代数', 2, 0.4], ['几何', 1, null]]);
  assert.deepEqual(S.labelRows(a, ITEMS).map(r => [r.name, r.total, r.accuracy]), [['甲', 2, 0.7], ['乙', 1, null]]);
  assert.deepEqual([S.subjectRows({}, []), S.labelRows({}, [])], [[], []]);
});

test('六张分布图：难度按三态分段并夹在 1–10，自评分拆对错，空响应不报错', () => {
  const d = S.distributions({ distributions: { stability_histogram: { '0–14': 3 } }, accuracy: { by_score: { 4: { count: 5, correct: 1 } } },
    behavior: { by_weekday: { 周一: 2 }, by_hour: { 22: 7 } } }, ITEMS);
  assert.deepEqual(d.difficulty[4].parts, [[1, 'mastered'], [2, 'weak'], [2, 'idle']]);
  assert.deepEqual(d.difficulty[9].parts.map(p => p[0]), [0, 1, 0]);
  assert.deepEqual(d.stages.map(r => r.parts[0][0]), [0, 1, 0, 0, 0]);
  assert.equal(d.stability[0].title, '0–14 天：3 题');
  assert.deepEqual(d.score[0].parts, [[1, 'bar'], [4, 'soft']]);
  assert.deepEqual([d.weekday[0].label, d.weekday[0].title], ['一', '周一：2 次']);
  assert.deepEqual([d.hour.length, d.hour[22].parts[0][0]], [24, 7]);
  assert.equal(S.distributions({}, []).hour.length, 24);
});

test('三态横条：宽度合计 100%，极小的一段仍可见，空组不画', () => {
  const widths = text => [...text.matchAll(/<rect[^>]*width="([\d.]+)%"/g)].map(m => Number(m[1]));
  const text = stackBar([470, 1, 2]).text;
  assert.ok(Math.abs(widths(text).reduce((a, b) => a + b) - 100) < 0.1);
  assert.ok(widths(text).every(w => w >= 0.9));
  assert.match(text, /aria-label="已击杀 470 题，练过未掌握 1 题，没练过 2 题"/);
  assert.equal(widths(stackBar([3, 0, 0]).text).length, 1);
  assert.equal(stackBar([0, 0, 0]), '');
});

test('图的产出：数值可悬停、可读屏；停练的周折线断开；颜色与字号全在 CSS', () => {
  const weeks = S.weeks([{ week: '2026-W50', reviews: 10, correct: 2 }, { week: '2026-W52', reviews: 6, correct: 6 }], '2026-12-26');
  const weekly = weeklyChart(weeks).text;
  assert.equal((weekly.match(/class="dat-line"/g) || []).length, 0, '相邻两周都有数据才连线');
  assert.equal((weekly.match(/class="dat-dot"/g) || []).length, 2);
  assert.match(weekly, /12\/7 起的一周：练习 10 次，正确率 20%/);
  assert.match(weekly, />0%<\/text>/, '低于 40% 时纵轴从 0 起，点不出界');
  const due = dueChart(S.dueDays({ overdue: 3, days: [{ date: '2026-12-26', due: 2, cap: 3.75 }, { date: '2026-12-27', due: 0, cap: 10 }] })).text;
  assert.match(due, /2026-12-26：含逾期共 5 题到期，预计能练 3.8 题/);
  assert.equal((due.match(/class="dat-cap"/g) || []).length, 3, '两段横线加一段台阶');
  const columns = columnChart(S.distributions({}, activeItems(ITEMS)).difficulty, { label: '难度分布' }).text;
  assert.match(columns, /难度 5：已击杀 1，练过未掌握 2，没练过 2/);
  for (const text of [weekly, due, columns]) assert.ok(!/NaN|undefined|style=|font-size=|fill=|stroke=/.test(text));
  assert.ok(!/NaN|Infinity/.test(weeklyChart(S.weeks([], '2026-12-26')).text));
});
