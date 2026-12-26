/**
 * 数据复盘：模块状态 + 纯函数（把 /api/analytics 整理成视图要的行），node 单测全覆盖。
 * 掌握度在真实题库里两极分化，所以各处统一按三种状态计数：已击杀、练过未掌握、没练过（见 progress.js）。
 */
import { parseDay, dayKey, dayNumber, businessToday } from '../../core/date.js';
import { composition, killed } from './progress.js';

export const state = { phase: 'idle', analytics: null, error: '', exporting: false, exportError: '',
  section: 'overview', group: 'subject', open: null, filter: 'trouble', subject: '', query: '', page: 1 };

export const num = (value, fallback = 0) => { const n = Number(value); return Number.isFinite(n) ? n : fallback; };
export const pct = value => (value === null || value === undefined ? '—' : `${(num(value) * 100).toFixed(0)}%`);
export const ratio = (part, total) => (total ? part / total : null);
/** '2026-12-05' → '12/5' */
export const shortDay = value => { const d = parseDay(value); return d ? `${d.getMonth() + 1}/${d.getDate()}` : '—'; };

/** 业务今天以服务端为准：负荷序列的第一天，其次是生成时间。 */
export const todayOf = a => a?.forecast?.days?.[0]?.date || String(a?.generated_at || '').slice(0, 10) || dayKey(businessToday());

/** 坐标刻度：升序的整数刻度，最多 parts 段，最后一个不小于 maximum。 */
export function ticks(maximum, parts = 4) {
  const want = Math.max(1, maximum / parts);
  let unit = 1;
  while (unit * 10 < want) unit *= 10;
  const step = [1, 2, 3, 4, 5, 6, 10].find(n => n * unit >= want) * unit;
  return Array.from({ length: Math.max(1, Math.ceil(maximum / step)) + 1 }, (_, i) => i * step);
}

const addDays = (date, days) => new Date(date.getFullYear(), date.getMonth(), date.getDate() + days);

/** 周一所在的 ISO 周编号，与后端 weekly.week 一致（'2026-W52'）。 */
export function weekKey(monday) {
  const thursday = addDays(monday, 3);
  const week = 1 + Math.floor((dayNumber(thursday) - dayNumber(new Date(thursday.getFullYear(), 0, 1))) / 7);
  return `${thursday.getFullYear()}-W${String(week).padStart(2, '0')}`;
}

/** 截至本周的连续 12 个自然周。接口只列有练习的周，这里补零，否则停练的几周会从图上消失。 */
export function weeks(weekly, today, count = 12) {
  const base = parseDay(today) || businessToday();
  const monday = addDays(base, -((base.getDay() + 6) % 7));
  const known = new Map((weekly || []).map(row => [row.week, row]));
  return Array.from({ length: count }, (_, i) => {
    const date = addDays(monday, (i - count + 1) * 7);
    const row = known.get(weekKey(date));
    const reviews = num(row?.reviews);
    const correct = num(row?.correct);
    return { key: weekKey(date), label: `${date.getMonth() + 1}/${date.getDate()}`, reviews, correct, accuracy: ratio(correct, reviews) };
  });
}

/** 近 4 周（含本周）与再前 4 周的练习次数、正确率。 */
export function recent(rows) {
  const sum = part => {
    const reviews = part.reduce((total, row) => total + row.reviews, 0);
    return { reviews, accuracy: ratio(part.reduce((total, row) => total + row.correct, 0), reviews) };
  };
  return { now: sum(rows.slice(-4)), before: sum(rows.slice(-8, -4)) };
}

/** 未来 14 天到期；逾期题算进今天，否则图看着宽松而题目其实已经排不完。 */
export function dueDays(forecast = {}) {
  return (forecast.days || []).map((day, i) => ({ key: day.date, label: i ? shortDay(day.date) : '今天',
    due: num(day.due) + (i ? 0 : num(forecast.overdue)), cap: num(day.cap) }));
}

function rowsBy(items, namesOf, accuracyOf) {
  const buckets = new Map();
  for (const item of items) for (const name of namesOf(item)) buckets.set(name, [...(buckets.get(name) || []), item]);
  return [...buckets].map(([name, list]) => ({ name, items: list, total: list.length, counts: composition(list), accuracy: accuracyOf(name) }))
    .sort((a, b) => b.counts[1] - a.counts[1] || b.total - a.total || a.name.localeCompare(b.name, 'zh-CN'));
}
const accuracyIn = (rows, match) => (rows || []).find(match)?.accuracy ?? null;

/** 科目 → 分类：未掌握多的在前；分类行附在科目上，展开时才画。 */
export function subjectRows(a, items) {
  return rowsBy(items, item => [item.subject || '未分类'], name => accuracyIn(a.subjects, row => row.subject === name))
    .map(row => ({ ...row, categories: rowsBy(row.items, item => [item.category || '未分类'],
      name => accuracyIn(a.categories, c => (c.subject || '未分类') === row.name && c.category === name)) }));
}
/** 一题可带多个标记，各标记分别计数。 */
export function labelRows(a, items) {
  return rowsBy(items, item => [...new Set((item.labels || []).map(label => String(label || '').trim()).filter(Boolean))],
    name => accuracyIn(a.accuracy?.by_label, row => row.label === name));
}

const column = (key, label, parts, title) => ({ key: String(key), label: String(label), parts, title });
const single = (values, name = label => label, unit = '题') => Object.entries(values || {}).map(([key, value]) =>
  column(key, name(key), [[num(value), 'bar']], `${name(key)}：${num(value)} ${unit}`));

/** 分析页六张同样式的柱图；parts 自下而上。 */
export function distributions(a, items) {
  const levels = Array.from({ length: 10 }, () => []);
  items.forEach(item => levels[Math.max(1, Math.min(10, Math.round(num(item.difficulty, 5)))) - 1].push(item));
  const stages = [0, 0, 0, 0, 0];
  items.filter(killed).forEach(item => { stages[Math.max(1, Math.min(5, num(item.stage ?? item.revive_stage))) - 1] += 1; });
  const scores = a.accuracy?.by_score || {};
  return {
    difficulty: levels.map((list, i) => {
      const [mastered, weak, idle] = composition(list);
      return column(i + 1, i + 1, [[mastered, 'mastered'], [weak, 'weak'], [idle, 'idle']],
        `难度 ${i + 1}：已击杀 ${mastered}，练过未掌握 ${weak}，没练过 ${idle}`);
    }),
    stability: single(a.distributions?.stability_histogram).map(row => ({ ...row, title: row.title.replace('：', ' 天：') })),
    stages: stages.map((count, i) => column(i + 1, i + 1, [[count, 'bar']], `第 ${i + 1} 档：${count} 题`)),
    score: Object.keys(scores).map(key => {
      const { count = 0, correct = 0 } = scores[key];
      return column(key, key, [[correct, 'bar'], [Math.max(0, count - correct), 'soft']], `自评 ${key} 分：对 ${correct}，错 ${Math.max(0, count - correct)}`);
    }),
    weekday: single(a.behavior?.by_weekday, key => key.replace('周', ''), '次').map(row => ({ ...row, title: `周${row.title}` })),
    hour: Array.from({ length: 24 }, (_, h) => {
      const value = num(a.behavior?.by_hour?.[h]);
      return column(h, h, [[value, 'bar']], `${h} 点：${value} 次`);
    }),
  };
}
