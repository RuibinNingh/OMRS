import { parseDay } from '../../core/date.js';
import { formatNumber, formatPercent } from '../../core/format.js';
import { sharedFilters } from './arrange.js';
import { questionKey } from '../../domain/question/ref.js';
import { PIP_KINDS } from '../../ui/question-pips.js';

export const MAX_TODAY_COUNT = 60;
const WEEKDAYS = ['日', '一', '二', '三', '四', '五', '六'];
const WARN_ORDER = ['capacity_short', 'intake_high', 'plans_pending', 'welcome_back'];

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
export const todayCardId = item => `today-card-${questionKey(item)}`;

export function todayPips(items) {
  return items.map(item => ({ key: questionKey(item), kind: itemKind(item), id: todayCardId(item), label: `${item.uid} · ${PIP_KINDS[itemKind(item)]}` }));
}

export function todayWarnings(warnings, dismissed) {
  return warnings.filter(w => WARN_ORDER.includes(w.code) && !(w.code === 'welcome_back' && dismissed))
    .sort((a, b) => Number(b.level === 'warn') - Number(a.level === 'warn') || a.code.localeCompare(b.code))
    .slice(0, 2);
}

export const readableDays = days => days == null ? '—' : formatNumber(days, { digits: 0 });

export function todayExplanation(plan) {
  const { capacity, backlog, composition } = plan;
  const weekend = capacity.weekend_source === 'history' ? '最近 4 周周末平均练' : '周末默认练';
  const newCount = (composition.new_fresh || 0) + (composition.new_backlog || 0);
  return [
    `你${weekend} ${formatNumber(capacity.weekend, { digits: 0 })} 题，工作日 ${capacity.weekday} 题，未来 14 天预计练 ${readableDays(capacity.horizon_total)} 题。`,
    `当前目标记忆预测为 ${formatPercent(plan.target_recall)}，低于它的旧题有 ${backlog.old} 道。`,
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
