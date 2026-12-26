/** 题目状态的只读派生：三态互斥（已击杀 / 练过未掌握 / 没练过），题目页的筛选可以交叉。 */
import { masteryOf } from '../../domain/items.js';

const number = value => Number(value) || 0;
export const killed = item => !!item.is_killed || String(item.tag || '').includes('已击杀');
const never = item => item.recall == null;
export const revived = item => killed(item) && !!item.is_revived;
export const STAGES = [
  { tone: 'mastered', label: '已击杀' },
  { tone: 'weak', label: '练过未掌握' },
  { tone: 'idle', label: '没练过' },
];
const stage = item => (killed(item) ? 0 : never(item) ? 2 : 1);

/** [已击杀, 练过未掌握, 没练过]，三项之和等于题数。 */
export function composition(items) {
  const counts = [0, 0, 0];
  for (const item of items) counts[stage(item)] += 1;
  return counts;
}
export const activeItems = items => (items || []).filter(item => !item.suspended && !item.archived);

/** 反复答错：近期连错（后端判定的顽固题），或练过至少 3 次而掌握度仍低于 40%。 */
export function trouble(item) {
  if (killed(item)) return false;
  const mastery = masteryOf(item);
  return !!item.is_leech || (number(item.attempts) >= 3 && mastery != null && mastery < 0.4);
}
const due = (item, today) => !never(item) && !!item.due_date && item.due_date <= today;

const byText = (a, b) => String(a || '').localeCompare(String(b || ''));
const byMastery = (a, b) => (masteryOf(a) ?? 2) - (masteryOf(b) ?? 2);
const latest = (a, b) => Number(!!b.is_revived) - Number(!!a.is_revived) || byText(b.last_review, a.last_review);
export const FILTERS = [
  { key: 'all', label: '全部', match: () => true, sort: latest },
  { key: 'due', label: '今天到期', match: due, sort: (a, b) => byText(a.due_date, b.due_date) },
  { key: 'trouble', label: '反复答错', match: trouble, sort: (a, b) => number(b.wrong_streak) - number(a.wrong_streak) || byMastery(a, b) },
  { key: 'weak', label: '练过未掌握', match: item => stage(item) === 1, sort: byMastery },
  { key: 'idle', label: '没练过', match: item => stage(item) === 2, sort: (a, b) => byText(a.subject, b.subject) },
  { key: 'killed', label: '已击杀', match: killed, sort: latest },
  { key: 'revived', label: '复燃待复核', match: revived, sort: latest },
];

export const countOf = (items, key, today) => {
  const { match } = FILTERS.find(row => row.key === key);
  return items.filter(item => match(item, today)).length;
};

/** 过滤在分页之前；筛选计数随科目和搜索变化，翻页仍能覆盖完整匹配结果。 */
export function questionRows(items = [], { filter = 'trouble', subject = '', query = '', page = 1 } = {}, today = '', size = 20) {
  const active = activeItems(items);
  const text = query.trim().toLocaleLowerCase();
  const scoped = active.filter(item => (!subject || item.subject === subject)
    && (!text || [item.uid, item.subject, item.category, ...(item.labels || [])].join(' ').toLocaleLowerCase().includes(text)));
  const chosen = FILTERS.find(row => row.key === filter) || FILTERS[0];
  const rows = scoped.filter(item => chosen.match(item, today)).sort((a, b) => chosen.sort(a, b) || byText(a.uid, b.uid));
  const pages = Math.max(1, Math.ceil(rows.length / size));
  const current = Math.max(1, Math.min(pages, Math.trunc(number(page)) || 1));
  return { rows: rows.slice((current - 1) * size, current * size), uids: rows.map(item => item.uid),
    total: rows.length, page: current, pages,
    counts: FILTERS.map(row => ({ key: row.key, label: row.label, count: countOf(scoped, row.key, today) })),
    subjects: [...new Set(active.map(item => item.subject).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'zh-CN')) };
}

export function statusOf(item) {
  if (revived(item)) return '复燃待复核';
  if (killed(item)) return '已击杀';
  if (item.is_leech) return `连错 ${number(item.wrong_streak)} 次`;
  return STAGES[stage(item)].label;
}

/** 战绩：精确次数与最多 10 格的对错条；超过 10 次按比例缩，至少各留一格。 */
export function recordOf(item, cells = 10) {
  const attempts = number(item.attempts);
  const wrong = Math.min(attempts, number(item.fail_count));
  if (attempts <= cells) return { attempts, wrong, pips: [attempts - wrong, wrong] };
  const share = Math.round(wrong / attempts * cells);
  const bad = Math.max(wrong ? 1 : 0, Math.min(wrong < attempts ? cells - 1 : cells, share));
  return { attempts, wrong, pips: [cells - bad, bad] };
}

export const nextReview = (item, today) => {
  const date = item.due_date || item.next_review_date;
  return !date ? '—' : date <= today ? '已到期' : date;
};
