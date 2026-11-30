/** 复核状态文案：档位决定间隔，累计击杀次数只表示成绩。 */
export function reviewCycle(item) {
  if (!item || item.suspended || !(item.is_killed || item.is_revived || String(item.tag || '').includes('已击杀'))) return null;
  const stage = Math.max(1, Math.min(5, Number(item.stage ?? item.revive_stage) || 1));
  const date = item.next_review_date || item.next_revive_date || item.due_date;
  const interval = Number(item.dormant_days) || Number(item.interval);
  return {
    label: `第 ${stage} 档`,
    title: `复核第 ${stage} 档${interval ? ` · 间隔 ${interval} 天` : ''} · ${date ? `下次复核 ${date}` : '待复核'} · 累计击杀 ${Number(item.kill_count) || 0} 次`,
  };
}
