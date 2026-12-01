/**
 * 仪表盘：模块状态 + 纯函数（「今天」卡、概览数字、30 天热力、最薄弱科目、最近动态），node 单测全覆盖。
 * 数据来自 store.data（domain/data.js 的快照）与 Session 列表；不新增接口、不写 Ledger。
 */
import { masteryOf, isLowMastery } from '../../domain/items.js';
import { formatMastery } from '../../core/format.js';
import { dayKey } from './plan.js';

export const state = {
  showAll: false,
  plan: [],
  recent: { phase: 'idle', commits: [], retraction: null, error: '' },
};

const num = (value, fallback = 0) => { const n = Number(value); return Number.isFinite(n) ? n : fallback; };
const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
const WEEK = '日一二三四五六';

export const dateStamp = today => `${today.getMonth() + 1} 月 ${today.getDate()} 日 · 星期${WEEK[today.getDay()]}`;

export function compositionRows(composition = {}) {
  return [
    ['new', '新题', num(composition.new_fresh) + num(composition.new_backlog)],
    ['review', '复习', num(composition.review)], ['killed_review', '击杀复核', num(composition.killed_review)],
    ['relearn', '重练', num(composition.relearn)], ['early', '提前巩固', num(composition.early)],
  ].filter(([, , count]) => count > 0).map(([kind, label, count]) => ({ kind, label, count }));
}

/** 「今天」卡只读后端建议与完成数，组成文字不重算题位。 */
export function todaySummary({ items = [], data = {}, today = new Date() }) {
  const stamp = dateStamp(today);
  if (!items.length) {
    return { empty: true, stamp, target: 0, done: 0, progress: 0, composition: [], completion: '', note: '先录入几道错题。',
      actions: [{ label: '去录入题目', primary: true, go: 'page', page: 'create' }] };
  }
  const plan = data.review_alert?.plan;
  const target = Math.max(0, num(plan?.suggested_count));
  const done = Math.max(0, num(plan?.capacity?.today_done, num(data.daily_trend?.[dayKey(today)])));
  const composition = compositionRows(plan?.composition);
  const completion = target === 0 ? `今天无需新增计划 · 已完成 ${done} 题`
    : done > target ? `已完成 ${done} 题，超出 ${done - target}` : `已完成 ${done} / ${target}`;
  return { empty: false, stamp, done, target, composition, completion,
    progress: target ? clamp(done / target * 100, 0, 100) : 0,
    note: composition.length ? composition.map(row => `${row.label} ${row.count}`).join(' · ') : '今天暂无新增题目',
    actions: [{ label: '开始', primary: true, go: 'review' }] };
}

export function kpis(data) {
  const d = data || {};
  const total = num(d.total);
  const killed = num(d.killed);
  return [
    { key: 'total', label: '总题数', value: String(total) },
    { key: 'killed', label: '已击杀', value: String(killed), hint: total ? `${(killed / total * 100).toFixed(0)}% 击杀率` : '' },
    { key: 'attack', label: '待攻克', value: String(num(d.attacking)) },
    { key: 'avg', label: '平均掌握度', value: formatMastery(d.avg_mastery) },
    { key: 'low', label: '没掌握', value: String(num(d.low_mastery)), hint: '掌握度低于40%', action: 'lowMastery' },
    { key: 'suspended', label: '停用题目', value: String(num(d.suspended)), hint: '不参与复习' },
  ];
}

/** 近 30 天热力：每天一格，级别 0–4 按当天次数占峰值的比例；另给总数、活跃天数、峰值与首尾两个刻度（两行各 15 格，末格是今天）。 */
export function heatmap(activity, today = new Date()) {
  const days = [];
  for (let i = 29; i >= 0; i -= 1) {
    const dt = new Date(today.getFullYear(), today.getMonth(), today.getDate() - i);
    days.push({ key: dayKey(dt), label: `${dt.getMonth() + 1}/${dt.getDate()}`, count: num((activity || {})[dayKey(dt)]) });
  }
  const max = Math.max(1, ...days.map(d => d.count));
  days.forEach(d => { d.level = d.count ? Math.max(1, Math.ceil(d.count / max * 4)) : 0; });
  const peak = days.reduce((best, d) => (d.count > best.count ? d : best), days[0]);
  return { days, total: days.reduce((s, d) => s + d.count, 0), active: days.filter(d => d.count > 0).length, peak: peak.count,
    ticks: [days[0].label, '今天'] };
}

/** 最薄弱的科目：按掌握度升序，题量 ≥ min 才纳入，最多 6 个。 */
export function weakSubjects(items, min = 5) {
  const groups = {};
  (items || []).filter(item => !item.suspended && !item.archived && masteryOf(item) != null).forEach(item => {
    const key = String(item.subject || '').trim();
    if (!key) return;
    groups[key] ||= { key, count: 0, sum: 0, low: 0 };
    groups[key].count += 1;
    groups[key].sum += masteryOf(item);
    groups[key].low += Number(isLowMastery(item));
  });
  return Object.values(groups).filter(r => r.count >= min).map(r => {
    const avg = r.sum / r.count;
    const pct = Math.floor(clamp(avg * 100, 0, 100) + 1e-9);
    return { key: r.key, count: r.count, low: r.low, avg, pct, tone: avg < .4 ? 'danger' : avg < .8 ? 'warning' : 'success' };
  }).sort((a, b) => a.avg - b.avg || a.key.localeCompare(b.key, 'zh-CN')).slice(0, 6);
}

/** 行动推荐的「展开 / 收起」：默认显示前 4 条。 */
export function visiblePlan(plan, showAll, limit = 4) {
  const rows = showAll ? plan : plan.slice(0, limit);
  return { rows, hidden: plan.length - rows.length, collapsible: showAll && plan.length > limit };
}
