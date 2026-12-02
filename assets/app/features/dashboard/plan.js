/**
 * 仪表盘：只保留今日安排之外的整理、低掌握与练习量提示，纯函数由 Node 验证。
 * 输入 env = { items, data, sessions, dueDays(item), today }；每条建议 { key, level, icon, metric, title, detail, actions }，
 * actions 里是跳转描述 { label, primary, go, preset|page|session }，由 index.js 执行（不再是闭包）：
 *   go:'questions' 带题库预设（键沿用旧元素 id）；go:'instant' 带练习预设；go:'review' 打开复习调度的安排；
 *   go:'feedback' 带 Session；go:'page' 切到某页。
 */
import { masteryOf, isLowMastery } from '../../domain/items.js';
import { daysBetween, dayKey } from '../../core/date.js';
export { dayKey };
export const LEVELS = {
  urgent: { label: '紧急', rank: 0, tone: 'danger' },
  warn: { label: '建议', rank: 1, tone: 'warning' },
  info: { label: '可选', rank: 2, tone: 'info' },
  good: { label: '状态良好', rank: 3, tone: 'success' },
};

const num = (value, fallback = 0) => { const n = Number(value); return Number.isFinite(n) ? n : fallback; };

/** 'YYYY-MM-DD' 或 'YYYY/MM/DD' → 距 today 的整天数（不小于 0）；无法解析时给 fallback。与旧 daysSinceReview 一致。 */
export function daysSince(value, today, fallback = 30) {
  const diff = daysBetween(value, today);
  return diff === null ? fallback : Math.max(0, diff);
}
export const isKilled = item => String(item.tag || '').includes('已击杀');
export const activeItems = items => (items || []).filter(item => !item.suspended && !item.archived);
export const openSessions = sessions => (sessions || []).filter(session => (session.status || 'active') === 'active');

export function recentReviewCount(trend, today, days) {
  let sum = 0;
  for (let offset = 0; offset < days; offset++) {
    sum += num((trend || {})[dayKey(new Date(today.getFullYear(), today.getMonth(), today.getDate() - offset))]);
  }
  return sum;
}
export function daysSinceLastReview(trend, today) {
  const keys = Object.keys(trend || {}).filter(key => num(trend[key]) > 0).sort();
  return keys.length ? daysSince(keys[keys.length - 1], today, 0) : null;
}
/** 按维度找最薄弱的一组：题量够多才有参考价值；只有一组时不算「最薄弱」。 */
export function weakestGroup(items, field, minCount) {
  const groups = {};
  items.forEach(item => {
    const key = String(item[field] || '').trim();
    if (!key || masteryOf(item) == null) return;
    groups[key] ||= { key, count: 0, sum: 0 };
    groups[key].count += 1;
    groups[key].sum += masteryOf(item);
  });
  const rows = Object.values(groups).filter(row => row.count >= minCount)
    .map(row => ({ ...row, avg: row.sum / row.count })).sort((a, b) => a.avg - b.avg);
  return rows.length > 1 ? rows[0] : null;
}
/** 题库预设会重置过滤条件；这里显式列出低掌握入口需要清除的冲突。 */
export const lowMasteryPreset = (subject = '', category = '') => ({
  'q-search': '', 'q-filter-subj': subject, 'q-filter-category': category, 'q-filter-ktag': '',
  'q-filter-tag': '', 'q-filter-due': '', 'q-filter-suspended': '',
  'q-filter-mastery-min': '0', 'q-filter-mastery-max': '100', 'q-filter-low-mastery': '1',
  'q-filter-entry-date': '', 'q-filter-entry-date-from': '', 'q-filter-entry-date-to': '',
  'q-sort': 'mastery-asc',
});

export function buildPlan({ items = [], data = {} }) {
  const active = activeItems(items), plan = [];
  const leeches = active.filter(item => item.is_leech);
  if (leeches.length) {
    plan.push({ key: 'leech', level: 'urgent', icon: 'refresh', metric: String(leeches.length),
      title: `${leeches.length} 道顽固题待整理`,
      detail: '补前置知识，或把反复出错的步骤写进错因。',
      actions: [{ label: '去整理', go: 'page', page: 'data' }] });
  }
  const low = active.filter(isLowMastery);
  if (low.length) {
    plan.push({ key: 'low_mastery', level: 'warn', icon: 'target', metric: String(low.length),
      title: `${low.length} 道题还没掌握`, detail: '这些题已经练过，掌握度仍低于 40%。',
      actions: [{ label: '看题目', go: 'questions', preset: lowMasteryPreset() }] });
  }
  const capacity = data.review_alert?.plan?.warnings?.find(row => row.code === 'capacity_short');
  if (capacity) {
    plan.push({ key: 'capacity_short', level: 'warn', icon: 'calendar', metric: '',
      title: '当前练习量不足', detail: capacity.text,
      actions: [{ label: '调整题量', go: 'page', page: 'settings?section=data&focus=weekday_capacity' }] });
  }
  return plan.sort((a, b) => LEVELS[a.level].rank - LEVELS[b.level].rank);
}
