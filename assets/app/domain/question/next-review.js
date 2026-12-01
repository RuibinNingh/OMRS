import { parseDay } from '../../core/date.js';
import { formatMastery } from '../../core/format.js';

export function masteryChangeText(row) {
  if (row?.mastery_semantics !== 'answer-v1') return '掌握度 — → —';
  return `掌握度 ${formatMastery(row.old_mastery ?? row.mastery_before, { newLabel: '新题' })} → ${formatMastery(row.new_mastery ?? row.mastery_after)}`;
}

export function reviewDayLabel(value) {
  const day = parseDay(value);
  return day ? `${day.getMonth() + 1} 月 ${day.getDate()} 日` : '';
}

export function nextReviewText(row) {
  const date = reviewDayLabel(row.next_review_date);
  if (!date || row.next_review_days == null) return row.reused ? '已录，沿用原反馈' : '';
  const timing = `约 ${row.next_review_days} 天后${feedbackKind(row) === 'relearn' ? '重练' : ''}`;
  return `下次见：${timing}（${date}）${row.stage ? ` · 第 ${row.stage} 档` : ''}`;
}

function feedbackKind(row) {
  const label = row.label || '';
  if (row.stage || label.includes('击杀')) return 'kill';
  if (label.includes('磨合')) return 'practice';
  if (/粗心|陷阱|真不会|答错|重练/.test(label)) return 'relearn';
  return '';
}

export function nextReviewSummary(rows) {
  const totals = { kill: 0, practice: 0, relearn: 0 };
  let first = '';
  for (const row of rows) {
    if (row.status !== 'ok' || row.reused) continue;
    const kind = feedbackKind(row);
    if (kind) totals[kind] += 1;
    if (row.next_review_date && (!first || row.next_review_date < first)) first = row.next_review_date;
  }
  const parts = [[totals.kill, '击杀'], [totals.practice, '磨合'], [totals.relearn, '重练']].filter(([count]) => count).map(([count, label]) => `${label} ${count}`);
  if (first) parts.push(`最早 ${reviewDayLabel(first)} 再见`);
  return parts.length ? `这批：${parts.join(' · ')}` : '';
}
