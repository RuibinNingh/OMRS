import { dueDays } from '../items.js';
import { formatDate } from '../../core/format.js';
/** 复核状态文案：档位决定间隔，累计击杀次数只表示成绩。 */
export function reviewCycle(item) {
  if (!item || item.suspended || !(item.is_killed || item.is_revived || String(item.tag || '').includes('已击杀'))) return null;
  const stage = Math.max(1, Math.min(5, Number(item.stage ?? item.revive_stage) || 1));
  const date = item.next_review_date || item.next_revive_date || item.due_date;
  const interval = Number(item.dormant_days) || Number(item.interval);
  const shortDate = formatDate(date, 'short');
  return {
    label: `第 ${stage} 档`,
    shortDate: shortDate === '—' ? '' : shortDate,
    title: `复核第 ${stage} 档${interval ? ` · 间隔 ${interval} 天` : ''} · ${date ? `下次复核 ${date}` : '待复核'} · 累计击杀 ${Number(item.kill_count) || 0} 次`,
  };
}

/** 短到期文案，各页复用同一日期与击杀判断。 */
export function dueLabel(item, today) {
  const days = dueDays(item, today);
  const cycle = reviewCycle(item);
  const date = item?.next_review_date || item?.next_revive_date || item?.due_date;
  if (cycle && days > 0 && date) return `${formatDate(date, 'short')} 复核`;
  if (days != null) return days < 0 ? `逾期 ${-days} 天` : days === 0 ? '今日到期' : `${days} 天后`;
  return item?.recall === null ? '新题' : '—';
}
