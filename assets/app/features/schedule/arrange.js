import { businessToday, daysBetween } from '../../core/date.js';
import { questionKey } from '../../domain/question/ref.js';
import { ENTRY_DATE_DEFAULTS, ENTRY_DATE_SORTS, entryDateChip, entryDateRange } from '../../domain/entry-date.js';
/**
 * 复习调度 ·「安排复习」工作区的状态与纯函数（原 assets/recommend_v2.js，规则与文案原样），node 单测全覆盖。
 * - 候选来自 /api/recommend（到期 due + 掌握度 proficiency，带 _source）；筛选语义与题库、导出共用（domain/items 的 filterAll，
 *   即旧 core.js 的 filterItems），推荐排序下恢复服务端顺序，再按推荐方式排：均衡 = 各来源内按科目轮选、到期优先 = 先到期、
 *   薄弱优先 = 先掌握度来源。
 * - 选择是 uid → 候选 的 Map，筛选变化不清空；重拉时去掉已不可安排的题并报数量。
 */
export const FIELDS = [
  ['subject', '科目'], ['text', '搜索'], ['category', '分类'], ['ktag', '知识点'], ['tag', '状态'], ['due', '复习时间'],
  ['diffMin', '难度 ≥'], ['diffMax', '难度 ≤'], ['masteryMin', '掌握度 ≥'], ['masteryMax', '掌握度 ≤'],
];
export const DUE_OPTIONS = [['', '全部复习状态'], ['due', '需复习'], ['3days', '3 天内'], ['7days', '7 天内'], ['future', '之后'], ['new', '新题']];
export const SORT_OPTIONS = [['value-desc', '价值 ↓'], ['priority', '按推荐方式'], ['mastery-asc', '掌握度从低到高'], ['mastery-desc', '掌握度从高到低'], ['diff-asc', '难度从低到高'],
  ['diff-desc', '难度从高到低'], ['date-desc', '最近复习优先'], ['due-asc', '到期日从近到远'], ['due-desc', '到期日从远到近'], ...ENTRY_DATE_SORTS];
export const MODE_OPTIONS = [['balanced', '均衡复习'], ['due', '需复习优先'], ['weak', '薄弱优先']];
export const VIEW_KEY = 'omrs-schedule-view';

export const emptyFilters = () => ({ subject: '', text: '', mode: 'balanced', category: '', ktag: '', tag: '', due: '', diffMin: '', diffMax: '',
  masteryMin: '', masteryMax: '', sort: 'value-desc', labelMode: 'any', labels: [], ...ENTRY_DATE_DEFAULTS });

export const arrange = {
  data: null, selected: new Map(), onlySelected: false, loading: false, error: '', submitting: false, notice: '',
  view: 'list', filters: emptyFilters(), dateDraft: null, manual: false, more: false, seq: 0,
};

export function readView(storage) { try { return storage?.getItem(VIEW_KEY) === 'gallery' ? 'gallery' : 'list'; } catch (error) { return 'list'; } }
export function writeView(storage, view) { try { storage?.setItem(VIEW_KEY, view); } catch (error) { /* 隐私模式 */ } }

const num = (value, fallback) => (value === '' || value == null ? fallback : Number(value));

/** 页面筛选 → 共享 filterItems 的条件（掌握度仍是 0–100 的百分数，filterCandidates 里再换算）。 */
export function sharedFilters(f, today) {
  return { text: String(f.text || '').trim().toLowerCase(), subject: f.subject, category: f.category, tag: f.tag, knowledgeTag: f.ktag,
    labels: [...(f.labels || [])], labelMode: f.labelMode || 'any', difficultyMin: num(f.diffMin, 1), difficultyMax: num(f.diffMax, 10),
    masteryMin: num(f.masteryMin, null), masteryMax: num(f.masteryMax, null), dueFilter: f.due, suspended: '', sort: f.sort || 'value-desc',
    entryDateRange: entryDateRange(f, today) };
}

export function filterError(sf) {
  if (sf.difficultyMin < 1 || sf.difficultyMax > 10 || sf.difficultyMin > sf.difficultyMax) return '难度范围应为 1–10，且下限不能大于上限。';
  const bad = v => v != null && (v < 0 || v > 100);
  if (bad(sf.masteryMin) || bad(sf.masteryMax) || (sf.masteryMin != null && sf.masteryMax != null && sf.masteryMin > sf.masteryMax)) return '掌握度范围应为 0–100%，且下限不能大于上限。';
  return '';
}

export function roundRobin(items) {
  const groups = new Map();
  for (const item of items) {
    const key = item.subject || '未分类';
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(item);
  }
  const result = [];
  for (let i = 0; result.length < items.length; i += 1) for (const group of groups.values()) if (group[i]) result.push(group[i]);
  return result;
}

export function orderItems(items, mode) {
  const due = items.filter(i => i._source === 'due');
  const prof = items.filter(i => i._source !== 'due');
  if (mode === 'weak') return [...prof, ...due];
  if (mode === 'balanced') return [...roundRobin(due), ...roundRobin(prof)];
  return [...due, ...prof];
}

/** 候选筛选与排序；filterAll 是共享筛选（旧 filterItems）。条件不合法时返回空。 */
export function filterCandidates(items, f, filterAll, today) {
  const sf = sharedFilters(f, today);
  if (filterError(sf)) return [];
  const day = today || businessToday();
  const adaptiveDue = ['due', '3days', '7days', 'future', 'new'].includes(sf.dueFilter);
  const list = adaptiveDue ? (items || []).filter(item => matchDue(item, sf.dueFilter, day)) : items || [];
  const result = filterAll(list, { ...sf, dueFilter: adaptiveDue ? '' : sf.dueFilter, masteryMin: sf.masteryMin == null ? null : sf.masteryMin / 100, masteryMax: sf.masteryMax == null ? null : sf.masteryMax / 100 });
  if (sf.sort !== 'priority') return result;
  const rank = new Map(list.map((item, i) => [item.uid, i]));
  return orderItems([...result].sort((a, b) => rank.get(a.uid) - rank.get(b.uid)), f.mode);
}

function matchDue(item, filter, today) {
  const fresh = 'recall' in item ? item.recall == null : !item.due_date;
  if (filter === 'new') return fresh;
  if (fresh) return false;
  if (filter === 'due' && 'recall' in item) return item._source === 'due';
  const days = daysBetween(today, item.next_review_date || item.due_date);
  if (days == null) return false;
  if (filter === 'due') return days <= 0;
  if (filter === 'future') return days > 7;
  return days > 0 && days <= (filter === '3days' ? 3 : 7);
}

/** /api/recommend 的响应 → 带来源的候选；已选里不再可安排的去掉，其余换成新对象。 */
export function mergeLoaded(raw, selected) {
  const data = [...(raw?.due || []).map(i => ({ ...i, _source: 'due' })), ...(raw?.proficiency || []).map(i => ({ ...i, _source: 'proficiency' }))];
  const available = new Map(data.map(i => [questionKey(i), i]));
  const next = new Map();
  let removed = 0;
  for (const uid of selected.keys()) {
    if (available.has(uid)) next.set(uid, available.get(uid));
    else removed += 1;
  }
  return { data, selected: next, removed };
}

/** 选题理由：复燃 → 掌握度来源 → 到期天数。 */
export function reason(item, days) {
  if (item.is_revived) return item.next_revive_date ? `复燃 · 第 ${Number(item.revive_stage) || 1} 档复核到期` : '复燃 · 待复核';
  if (item._source === 'proficiency') return `提前巩固${days == null ? '' : ` · ${days} 天后到期`}`;
  if (days == null) return '待安排复习';
  return days <= 0 ? '需复习' : `${days} 天后需复习`;
}
/** 复核文案共用题目领域的格式化器。 */
export { reviewCycle as revive } from '../../domain/question/review-cycle.js';

/** 已生效的筛选 → 可单独移除的 chip。 */
export function chips(f) {
  const dueLabel = Object.fromEntries(DUE_OPTIONS);
  const out = FIELDS.filter(([key]) => f[key] !== '' && f[key] != null)
    .map(([key, label]) => ({ key, label: `${label} ${key === 'due' ? dueLabel[f.due] || f.due : f[key]}` }));
  const date = entryDateChip(f);
  if (date) out.push({ key: 'entryDate', label: date });
  (f.labels || []).forEach(name => out.push({ key: `label:${name}`, label: `标记 ${name}` }));
  return out;
}

export function clearField(f, key) {
  if (key.startsWith('label:')) return { ...f, labels: f.labels.filter(n => n !== key.slice(6)) };
  if (key === 'entryDate') return { ...f, ...ENTRY_DATE_DEFAULTS };
  return { ...f, [key]: '' };
}
export const resetFilters = f => ({ ...emptyFilters(), mode: f.mode });

export function mergeSelection(selected, items) {
  const out = new Map(selected);
  for (const item of items) out.set(questionKey(item), item);
  return out;
}

/** 今日成员只在候选的展示副本排末，原候选／今日响应与复选框选择均独立。 */
export function candidateDisplayOrder(items, todayItems) {
  const today = new Set((todayItems || []).map(questionKey));
  return [...items].sort((a, b) => Number(today.has(questionKey(a))) - Number(today.has(questionKey(b))));
}
export const estimateMinutes = items => items.reduce((sum, i) => sum + Math.max(3, Math.round((Number(i.difficulty) || 5) * 1.5)), 0);
export const hiddenSelected = (selected, filtered) => { const shown = new Set(filtered.map(questionKey)); return [...selected.keys()].filter(uid => !shown.has(uid)).length; };

/** 候选区为空时的提示与主操作（'plans' 查看已有计划 / 'reset' 清除筛选 / null）。 */
export function emptyState(a, problem, activePlans) {
  let title = a.loading ? '正在读取可安排的题目…' : a.error ? '未能更新推荐，请重试。'
    : problem || (a.onlySelected ? '当前筛选内没有已选题。可关闭「只看已选」或清除筛选。' : a.data?.length ? '没有符合这些条件的题目，试试放宽筛选。' : '目前没有可安排的新题。');
  const noData = !a.loading && !a.error && !a.data?.length;
  if (noData && activePlans) title += ` 还有 ${activePlans} 个计划待完成，可以接着复习。`;
  const action = a.loading || a.error ? null : noData && activePlans ? 'plans' : 'reset';
  return { title, action };
}
