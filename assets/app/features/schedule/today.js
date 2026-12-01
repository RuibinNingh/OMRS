import { parseDay } from '../../core/date.js';
import { formatDate, formatNumber, formatPercent } from '../../core/format.js';
import { sharedFilters } from './arrange.js';
import { questionKey } from '../../domain/question/ref.js';

export const MAX_TODAY_COUNT = 60;
const WEEKDAYS = ['日', '一', '二', '三', '四', '五', '六'];
const WARN_ORDER = ['capacity_short', 'intake_high', 'plans_pending', 'welcome_back'];
export const TODAY_KINDS = Object.freeze({ new: '新题', review: '复习', killed_review: '击杀复核', relearn: '重练', early: '提前巩固' });

export function weekday(date) {
  const day = parseDay(date);
  return day ? `周${WEEKDAYS[day.getDay()]}` : '今天';
}

export function dayLabel(date) {
  const day = parseDay(date);
  return day ? `${day.getMonth() + 1} 月 ${day.getDate()} 日` : '';
}

export function rhythmLevel(count) {
  return count > 0 ? Math.min(6, Math.ceil(count / 5)) : 0;
}

export function rhythmDays(plan) {
  const { recent = [], next = [], today_done: done } = plan.capacity;
  const past = recent.filter(row => row.date < plan.date).sort((a, b) => a.date.localeCompare(b.date)).slice(-7);
  const future = next.filter(row => row.date > plan.date).sort((a, b) => a.date.localeCompare(b.date)).slice(0, 6);
  const today = { date: plan.date, done: done ?? recent.find(row => row.date === plan.date)?.done ?? 0 };
  return [...past, today, ...future].map(row => {
    const when = row.date === plan.date ? 'today' : row.date < plan.date ? 'past' : 'future';
    const count = when === 'future' ? row.cap : row.done;
    return { ...row, count, when, level: rhythmLevel(count), rest: when === 'past' && count === 0 };
  });
}

export function recallCells(recall) {
  if (recall == null) return null;
  return Math.max(0, Math.min(5, Math.ceil(Number(recall) * 5)));
}

export const itemKind = item => item.reason?.code || item.kind;
export const displayKind = item => ['new_fresh', 'new_backlog'].includes(itemKind(item)) ? 'new' : itemKind(item);
export const todayCardId = item => `today-card-${questionKey(item)}`;

/** 只合并展示类别，不修改后端的组成键或实际选题。 */
export function todayComposition(composition = {}) {
  const counts = { ...composition, new: (composition.new_fresh || 0) + (composition.new_backlog || 0) };
  return Object.entries(TODAY_KINDS).filter(([kind]) => counts[kind] > 0)
    .map(([kind, label]) => ({ kind, label, count: counts[kind] }));
}

export function shortReason(item) {
  if (displayKind(item) === 'killed_review') {
    const stage = Math.max(1, Math.min(5, Number(item.stage ?? item.revive_stage) || 1));
    const last = formatDate(item.last_review, 'short');
    return `已击杀第${stage}档 · ${last !== '—' ? `上次练习${last}` : '练习日期未记录'}`;
  }
  return item.value_reason || item.reason?.text || TODAY_KINDS[displayKind(item)] || '本批推荐';
}

/** 单行摘要与展开题面共用详情缓存；图片保留明确的完整题面入口。 */
export function questionSnippet(detail) {
  if (!detail || detail._fallback) return '预览暂不可用 · 点击展开重试';
  const text = String(detail.question || '').trim();
  if (/!\[\[[^\]]+\]\]|!\[[^\]]*\]\s*\(|<img\b/i.test(text)) return '图片题 · 点击展开';
  return text.replace(/\s+/g, ' ').slice(0, 240) || '题干未记录 · 点击展开';
}

export function todayPips(items) {
  return items.map(item => ({ key: questionKey(item), kind: displayKind(item), id: todayCardId(item), label: `${item.uid} · ${TODAY_KINDS[displayKind(item)] || '推荐'}` }));
}

export function todayWarnings(warnings, dismissed) {
  return warnings.filter(w => WARN_ORDER.includes(w.code) && !(w.code === 'welcome_back' && dismissed))
    .sort((a, b) => Number(b.level === 'warn') - Number(a.level === 'warn') || WARN_ORDER.indexOf(a.code) - WARN_ORDER.indexOf(b.code));
}

export const readableDays = days => days == null ? '—' : formatNumber(days, { digits: 0 });

export function todayExplanation(plan) {
  const { capacity, backlog, composition } = plan;
  const weekend = capacity.weekend_source === 'history' ? '最近 4 周周末平均练' : '周末默认练';
  const newCount = (composition.new_fresh || 0) + (composition.new_backlog || 0);
  return [
    `你${weekend} ${formatNumber(capacity.weekend, { digits: 0 })} 题，工作日 ${capacity.weekday} 题，未来 14 天预计练 ${readableDays(capacity.horizon_total)} 题。`,
    `当前目标记忆预测为 ${formatPercent(plan.target_recall)}，低于它的旧题有 ${backlog.old} 道。`,
    `目标可调范围为 ${formatPercent(plan.target_range?.[0])}–${formatPercent(plan.target_range?.[1])}；旧题积压约 ${readableDays(backlog.old_days)} 天消化完，新题积压约 ${readableDays(backlog.new_days)} 天排完。稳定度等次要信息可在题目详情中查看。`,
    `每天约录入 ${formatNumber(plan.intake_per_day, { digits: 1 })} 道新题，积压 ${backlog.new} 道。今天排了 ${newCount} 道新题，先兼顾这周录入和等得最久的题。`,
    `价值是池内基础顺位；本批还受新旧配额、活动计划占位、重练名额、科目均衡和补位约束，不承诺按价值截取前N题。`,
    `这批有 ${composition.relearn} 道重练题。校准参考最近 ${plan.kappa_samples} 次练习，系数为 ${formatNumber(plan.kappa, { digits: 2 })}。`,
  ];
}

export function todayQuery(filters, count) {
  const sf = sharedFilters(filters);
  const query = new URLSearchParams({ due_count: '0', prof_count: '0' });
  const values = {
    count, subject: sf.subject, category: sf.category, knowledge_tag: sf.knowledgeTag, label_mode: sf.labelMode,
    text: sf.text, tag: sf.tag, due_filter: sf.dueFilter, difficulty_min: sf.difficultyMin, difficulty_max: sf.difficultyMax,
    mastery_min: sf.masteryMin == null ? null : sf.masteryMin / 100,
    mastery_max: sf.masteryMax == null ? null : sf.masteryMax / 100,
    entry_from: sf.entryDateRange?.from, entry_to: sf.entryDateRange?.to,
  };
  for (const [key, value] of Object.entries(values)) if (value != null && value !== '') query.set(key, value);
  for (const label of sf.labels) query.append('label', label);
  return `/api/recommend?${query}`;
}
