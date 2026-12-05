/**
 * 数据复盘：模块状态 + 纯函数（把 /api/analytics 与统计快照整理成视图要的行），node 单测全覆盖。
 * 提供攻克概览、分档配色、Top 15、24 小时热力、到期预测、预警、顽固题与屡练不熟。
 * 颜色一律用语气名（success / warning / danger / info / accent / muted），由 CSS 映射到 token，不写行内样式。
 */
import { formatMastery } from '../../core/format.js';
import { masteryOf } from '../../domain/items.js';

export const state = { phase: 'idle', analytics: null, error: '', exporting: false, exportError: '',
  section: 'overview', filter: 'killed', subject: '', query: '', page: 1 };

const num = (value, fallback = 0) => { const n = Number(value); return Number.isFinite(n) ? n : fallback; };
export const pct = value => (value === null || value === undefined ? '—' : `${(num(value) * 100).toFixed(0)}%`);
/** 正确率的语气：≥80% 好、≥50% 中、其余差；没有数据是 muted。 */
export const accTone = value => (value === null || value === undefined ? 'muted' : value >= 0.8 ? 'success' : value >= 0.5 ? 'warning' : 'danger');
/** 记忆预测分布的语气保持独立，不用作掌握度分档。 */
export const recallTone = i => (i < 3 ? 'danger' : i < 6 ? 'warning' : i < 8 ? 'info' : 'success');
export const masteryTone = value => (value == null ? 'muted' : value < 0.4 ? 'danger' : value < 0.8 ? 'warning' : 'success');
export const masteryBandTone = i => (i < 4 ? 'danger' : i < 8 ? 'warning' : 'success');

export function kpis(ov = {}) {
  return [
    { key: 'total', label: '参与复盘的题目', value: String(num(ov.total)), hint: `另有停用 ${num(ov.suspended_count)} 题` },
    { key: 'killed', label: '已击杀', value: String(num(ov.killed)), hint: `击杀率 ${ov.total ? pct(ov.killed / ov.total) : '—'}` },
    { key: 'attacking', label: '待攻克', value: String(num(ov.attacking)), hint: '尚未达到击杀状态' },
    { key: 'coverage', label: '练习覆盖率', value: ov.total ? pct((ov.total - num(ov.never_reviewed)) / ov.total) : '—', hint: `从未复习 ${num(ov.never_reviewed)} 题` },
    { key: 'reviews', label: '总复习次数', value: String(num(ov.total_reviews)), hint: `答对 ${num(ov.total_correct)} / 答错 ${num(ov.total_wrong)}` },
    { key: 'accuracy', label: '总体正确率', value: pct(ov.accuracy) },
    { key: 'streak', label: '当前连续', value: `${num(ov.current_streak)} 天`, hint: `最长 ${num(ov.longest_streak)} 天` },
    { key: 'leech', label: '顽固题', value: String(num(ov.leech)), hint: `从未复习 ${num(ov.never_reviewed)}` },
    { key: 'mastery', label: '平均掌握度', value: formatMastery(ov.avg_mastery) },
    { key: 'active', label: '活跃天数', value: String(num(ov.active_days)), hint: ov.first_review ? `自 ${ov.first_review}` : '' },
    { key: 'recent', label: '近 30 天复习', value: String(num(ov.reviews_last_30)), hint: `近 7 天 ${num(ov.reviews_last_7)}` },
  ];
}

/** 一组横条：rows = [{ key, label, value, display?, tone }]；pct 是相对本组最大值的百分比（整数）。 */
export function bars(rows) {
  const max = Math.max(1, ...rows.map(r => num(r.value)));
  return rows.map(r => ({ ...r, value: num(r.value), display: r.display ?? String(num(r.value)), pct: Math.round(num(r.value) / max * 100) }));
}

const keysOf = obj => Object.keys(obj || {});
export function barSets(a) {
  const d = a.distributions || {};
  const recall = d.recall_histogram || {};
  const mastery = d.mastery_histogram || {};
  const stability = d.stability_histogram || {};
  const difficulty = d.difficulty_histogram || {};
  const bs = a.accuracy?.by_score || {};
  const wd = a.behavior?.by_weekday || {};
  return {
    mastery: bars(keysOf(mastery).map((key, i) => ({ key, label: `${key}%`, value: mastery[key], tone: masteryBandTone(i) }))),
    recall: bars(keysOf(recall).map((key, i) => ({ key, label: `${key}%`, value: recall[key], tone: recallTone(i) }))),
    stability: bars(keysOf(stability).map(key => ({ key, label: `${key} 天`, value: stability[key], tone: 'accent' }))),
    difficulty: bars(keysOf(difficulty).map(key => ({ key, label: key, value: difficulty[key], tone: 'info' }))),
    score: bars(keysOf(bs).filter(s => bs[s].count).map(s => ({ key: s, label: `${s}分`, value: Math.round(num(bs[s].accuracy) * 100),
      display: `${pct(bs[s].accuracy)} (${bs[s].count})`, tone: accTone(bs[s].accuracy) }))),
    weekday: bars(keysOf(wd).map(k => ({ key: k, label: k, value: wd[k], tone: 'accent' }))),
  };
}

/** 24 小时热力：级别 0–4 按该小时次数占峰值的比例。 */
export function hours(byHour) {
  const counts = Array.from({ length: 24 }, (_, h) => num((byHour || {})[h] ?? (byHour || {})[String(h)]));
  const max = Math.max(1, ...counts);
  return counts.map((count, h) => ({ hour: h, label: String(h).padStart(2, '0'), count, level: count ? Math.max(1, Math.ceil(count / max * 4)) : 0 }));
}

export function alerts(reviewAlert = {}) {
  const { backlog = {}, warnings = [] } = reviewAlert.plan || {};
  const days = n => n == null ? '按当前录入速度排不完' : `约 ${Math.ceil(n)} 天`;
  return {
    rows: [
      { key: 'old', label: '旧题积压', value: num(backlog.old), detail: days(backlog.old_days), tone: 'warning' },
      { key: 'new', label: '未练新题', value: num(backlog.new), detail: days(backlog.new_days), tone: 'info' },
      { key: 'leech', label: '顽固题', value: num(backlog.leech), tone: 'accent' },
    ],
    warnings,
  };
}

/** 标记分布（来自统计快照）：未停用题上的用户标记计数，降序，同数按名称。 */
export function labelCounts(items) {
  const counts = {};
  (items || []).filter(item => !item.suspended).forEach(item => (item.labels || []).forEach(label => {
    const name = String(label || '').trim();
    if (name) counts[name] = (counts[name] || 0) + 1;
  }));
  const rows = Object.entries(counts).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'zh-CN'));
  const max = Math.max(1, ...rows.map(r => r[1]));
  return rows.map(([name, count]) => ({ name, count, pct: Math.round(count / max * 100) }));
}

/** 每日练习趋势（统计快照的 daily_trend）：日期升序，另给合计、最后一天、单日最高。 */
export function trend(daily) {
  const dates = keysOf(daily).sort();
  const points = dates.map(date => ({ date, value: num(daily[date]) }));
  return { points, total: points.reduce((s, p) => s + p.value, 0), last: points.length ? points[points.length - 1].value : 0,
    max: Math.max(0, ...points.map(p => p.value)) };
}

/** 难度 × 掌握度气泡：新题无数值，不计入分档和均值。 */
export function scatterBins(items, bands = 5) {
  const bins = {};
  (items || []).filter(p => p && !p.suspended && !p.archived && p.difficulty != null && masteryOf(p) != null).forEach(p => {
    const d = Math.max(1, Math.min(10, Math.round(num(p.difficulty, 5))));
    const m = Math.max(0, Math.min(1, masteryOf(p)));
    const b = Math.min(bands - 1, Math.floor(m * bands));
    const key = `${d}_${b}`;
    bins[key] ||= { key, d, b, count: 0, sum: 0 };
    bins[key].count += 1;
    bins[key].sum += m;
  });
  return Object.values(bins).map(o => ({ ...o, avg: o.sum / o.count })).sort((a, b) => b.count - a.count || a.key.localeCompare(b.key));
}

export const subjectsSorted = rows => [...(rows || [])].filter(s => s && s.subject && s.avg_mastery != null).sort((a, b) => String(a.subject).localeCompare(String(b.subject), 'zh-CN'));
