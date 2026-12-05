/** 数据复盘视图。四个分区共用同一分析快照，明细筛选由页面控制器管理。 */
import { html, each } from '../../core/html.js';
import { button } from '../../ui/button.js';
import { icon } from '../../ui/icon.js';
import { progress } from '../../ui/progress.js';
import { table } from '../../ui/table.js';
import { tabs } from '../../ui/tabs.js';
import { empty } from '../../ui/empty.js';
import { status } from '../../ui/status.js';
import { skeleton } from '../../ui/skeleton.js';
import { labelChip } from '../../domain/labels/index.js';
import { pct, accTone, masteryTone } from './state.js';
import { formatMastery } from '../../core/format.js';
import { masteryOf } from '../../domain/items.js';
import { trendSvg, radarSvg, scatterSvg, loadForecastSvg } from './charts.js';
import { questionsView } from './questions-view.js';

const SECTIONS = [
  { id: 'overview', label: '总览' },
  { id: 'mastery', label: '掌握分析' },
  { id: 'practice', label: '练习表现' },
  { id: 'questions', label: '题目明细' },
].map(section => ({ ...section, panel: `dat-section-${section.id}` }));

const PRIMARY_METRICS = [
  ['mastery', 'target'],
  ['accuracy', 'check'],
  ['coverage', 'grid'],
  ['killed', 'bookmark'],
];

const tone = (value, text = pct(value)) => html`<span class="dat-tone" data-tone="${accTone(value)}">${text}</span>`;
const mastery = (value, newLabel = '—') => html`<span class="dat-tone" data-tone="${masteryTone(value)}">${formatMastery(value, { newLabel })}</span>`;
const none = (title, hint) => empty({ icon: 'chart', title, hint, compact: true });

function card(key, title, body, { sub } = {}) {
  return html`<section class="dat-card" data-key="${key}" aria-labelledby="dat-${key}-t">
    <header class="dat-card__head"><h2 class="dat-card__title" id="dat-${key}-t">${title}</h2>${sub ? html`<span class="dat-card__sub">${sub}</span>` : ''}</header>
    ${body}
  </section>`;
}

function barList(rows, noun = '题', { absolute = false } = {}) {
  if (!rows.length || (!absolute && rows.every(row => !row.value))) {
    return none('还没有数据', `有${noun}之后这里按档位列出分布。`);
  }
  return html`<ul class="dat-bars">${each(rows, row => row.key, row => html`<li class="dat-bar">
    <span class="dat-bar__label">${row.label}</span>
    ${progress({ value: absolute ? row.value : row.pct, max: 100, label: `${row.label} ${row.display}`, tone: row.tone, size: 'sm' })}
    <span class="dat-bar__val">${row.display}</span>
  </li>`)}</ul>`;
}

function head(s) {
  const meta = s.phase === 'error' && s.analytics
    ? status({ tone: 'danger', text: `刷新失败：${s.error}` })
    : s.exportError ? status({ tone: 'danger', text: `导出失败：${s.exportError}` })
      : s.analytics ? html`${icon('clock')}全题库 · 数据截至 ${s.analytics.generated_at || '—'}` : '';
  return html`<header class="dat-head" data-key="head">
    <div class="dat-head__meta" id="data-status" role="status">${meta}</div>
    <div class="dat-head__acts">
      ${button({ label: '刷新', icon: 'refresh', action: 'data.refresh', loading: s.phase === 'loading' && !!s.analytics })}
      ${button({ label: '导出复盘报告', icon: 'download', variant: 'primary', action: 'data.export', loading: s.exporting,
        title: '下载含统计、原始历史与 JSON 的 Markdown 报告' })}
    </div>
  </header>`;
}

function metric(row, symbol) {
  return html`<div class="dat-kpi" data-key="${row.key}"><dt>${row.label}${symbol ? icon(symbol) : ''}</dt>
    <dd><span class="dat-kpi__value">${row.value}</span>${row.key === 'killed' ? html`<small>题</small>` : ''}</dd>
    ${row.hint ? html`<dd class="dat-kpi__hint">${row.hint}</dd>` : ''}
  </div>`;
}

function primaryMetrics(rows, overview) {
  const metrics = new Map(rows.map(row => [row.key, row]));
  const hints = {
    mastery: `已练样本 ${overview.mastery_sample_count ?? 0} 题`,
    accuracy: `答对 ${overview.total_correct ?? 0} / ${overview.total_reviews ?? 0} 次`,
  };
  return html`<dl class="dat-kpis" data-key="kpis" aria-label="关键指标">
    ${PRIMARY_METRICS.map(([key, symbol]) => {
      const row = metrics.get(key);
      return metric({ ...row, hint: hints[key] || row.hint }, symbol);
    })}
  </dl>`;
}

function supportMetrics(rows) {
  const primary = new Set(PRIMARY_METRICS.map(([key]) => key));
  return card('summary', '题库与练习统计', html`<dl class="dat-metrics-secondary">
    ${rows.filter(row => !primary.has(row.key)).map(row => metric(row))}
  </dl>`);
}

function minis(rows) {
  return html`<dl class="dat-mini">${rows.map(([label, value]) => html`<div><dt>${label}</dt><dd>${value}</dd></div>`)}</dl>`;
}

function overview(env) {
  const { a, kpis, trend, alerts, progress } = env;
  const days = a.forecast?.days || [];
  const shortfall = days.filter(day => day.due > day.cap);
  const crowdedDates = shortfall.slice(0, 2).map(day => day.date.slice(5).replace('-', '/')).join('、');
  return html`${primaryMetrics(kpis, a.overview || {})}
  <div class="dat-grid dat-grid--split">
    ${card('trend', '每日练习趋势', trend.total
      ? html`${minis([['期间合计', trend.total], ['最近一天', trend.last], ['单日最高', trend.max]])}${trendSvg(trend)}`
      : none('近 30 天暂无练习', '有练习反馈后可查看每日次数。'), { sub: '近 30 天' })}
    ${card('alerts', '复习预警', html`<dl class="dat-alerts">${each(alerts.rows, row => row.key, row => html`
      <div class="dat-alert"><dt>${row.label}</dt><dd class="dat-alert__value dat-tone" data-tone="${row.tone}">${row.value}<small>题</small></dd>
        <dd class="dat-card__sub">${row.value ? row.detail || '近期连续答错' : '暂无'}</dd>
      </div>`)}</dl>
      ${alerts.warnings.length ? html`<ul class="dat-alert-notes">${alerts.warnings.map(warning => html`<li>${warning.text}</li>`)}</ul>` : ''}
      ${progress.revived ? html`<button type="button" class="dat-revived" data-action="data.revived">
        <span>复燃待复核 <b>${progress.revived} 题</b></span>${icon('arrow-right')}
      </button>` : ''}`)}
    ${card('forecast', '未来 14 天复习负荷', days.length ? html`
      ${loadForecastSvg(days)}
      ${shortfall.length ? html`<p class="dat-card__sub">${crowdedDates}${shortfall.length > 2 ? `等 ${shortfall.length} 天` : ''}
        的到期题数高于预计练习量。</p>` : ''}`
      : none('暂无负荷预测', '录入或完成练习后可查看未来题量。'),
    { sub: days.length ? html`<span class="dat-legend dat-load__legend"><span>需复习</span><span>预计练习量</span></span>` : '' })}
    ${card('cycles', '击杀成绩与复核', html`
      ${minis([['休眠中', progress.dormant], ['复燃待复核', progress.revived], ['累计击杀次数', progress.killCount], ['曾击杀题数', progress.everKilled]])}
      ${barList(progress.stages)}
      <p class="dat-card__sub">复核档位按当前已击杀题统计。累计成绩包含后来回到待攻克的题目。</p>`)}
  </div>
  ${supportMetrics(kpis)}`;
}

const uidCell = row => html`<span class="dat-uid">${row.uid}</span>`;
const actions = row => html`<span class="dat-acts">${button({ label: '查看', size: 'sm', action: 'data.view', arg: row.uid })}${button({ label: '加入展示板', size: 'sm', variant: 'ghost', action: 'data.board', arg: row.uid })}</span>`;

function masteryAnalysis(env) {
  const a = env.a;
  const b = env.bars;
  const subjects = env.subjects;
  return html`
    ${card('subjects', '科目对比', html`<div class="dat-subjects${subjects.length >= 3 ? ' dat-subjects--chart' : ''}">${subjects.length >= 3 ? radarSvg(subjects) : html`<p class="dat-card__sub">科目少于 3 个，不画雷达图。</p>`}${table({ rowKey: 'subject', stack: true, empty: '暂无数据', rows: a.subjects || [], columns: [
    { key: 'subject', label: '科目', render: r => html`<b>${r.subject}</b>` }, { key: 'total', label: '题数', num: true }, { key: 'killed', label: '击杀', num: true },
    { key: 'attacking', label: '待攻克', num: true }, { key: 'leech', label: '顽固', num: true, render: r => (r.leech ? html`<span class="dat-tone" data-tone="danger">${r.leech}</span>` : '0') },
    { key: 'avg_mastery', label: '平均掌握度', num: true, render: r => mastery(r.avg_mastery) },
    { key: 'accuracy', label: '正确率', num: true, render: r => tone(r.accuracy) }] })}</div>`, { sub: '按平均掌握度从低到高' })}
    ${card('categories', '分类薄弱项', table({ rowKey: 'key', stack: true, empty: '暂无数据', rows: (a.categories || []).slice(0, 15).map(c => ({ ...c, key: `${c.subject}/${c.category}` })), columns: [
    { key: 'category', label: '分类' }, { key: 'subject', label: '科目' }, { key: 'total', label: '题数', num: true },
    { key: 'avg_mastery', label: '平均掌握度', num: true, render: r => mastery(r.avg_mastery) }, { key: 'reviews', label: '复习', num: true },
    { key: 'accuracy', label: '正确率', num: true, render: r => tone(r.accuracy) }, { key: 'leech', label: '顽固', num: true, render: r => String(r.leech || 0) }] }), { sub: '掌握度最低的 15 个分类' })}
    <div class="dat-grid dat-grid--split">
      ${card('scatter', '难度与掌握度', env.scatter.length
    ? html`${scatterSvg(env.scatter)}<p class="dat-legend"><span data-tone="danger">低</span><span data-tone="warning">中</span><span data-tone="success">高</span><span>圆越大题目越多，颜色是该格的平均掌握度；新题不计入</span></p>`
    : none('还没有已练题目', '完成练习后，这里按难度和掌握度把题目聚成气泡。'))}
      ${card('mastery', '掌握度分布', barList(b.mastery))}
    </div>
    <div class="dat-grid dat-grid--pair">
      ${card('stability', '稳定度分布', barList(b.stability))}
      ${card('difficulty', '难度分布', barList(b.difficulty))}
    </div>`;
}

function timeOfDay(hours) {
  return html`<div class="dat-heat" role="img" aria-label="按小时的复习次数">
    ${[0, 12].map(start => html`<div>
      <ol class="dat-heat__grid">${each(hours.slice(start, start + 12), hour => hour.label, hour => html`
        <li class="dat-heat__cell" data-level="${hour.level}" title="${hour.label}:00 · ${hour.count} 次"></li>`)}</ol>
      <div class="dat-heat__axis" aria-hidden="true">${[start, start + 6, start + 11].map(hour => html`<span>${hours[hour].label}:00</span>`)}</div>
    </div>`)}
  </div>`;
}

function practice(env) {
  const a = env.a;
  const b = env.bars;
  return html`
    <div class="dat-grid dat-grid--split">
      ${card('weekly', '按周正确率', table({ rowKey: 'week', stack: true, empty: '暂无数据', rows: a.accuracy?.weekly || [], columns: [
    { key: 'week', label: '周' }, { key: 'reviews', label: '复习', num: true }, { key: 'correct', label: '答对', num: true },
    { key: 'accuracy', label: '正确率', num: true, render: r => tone(r.accuracy) }] }), { sub: '近 12 周' })}
      ${card('score', '各主观分正确率', barList(b.score, '反馈', { absolute: true }), { sub: '括号内为反馈次数' })}
    </div>
    <div class="dat-grid dat-grid--pair">
      ${card('weekday', '按星期复习量', barList(b.weekday, '练习'))}
      ${card('hour', '按时段复习量', timeOfDay(env.hours), { sub: '每格一小时，颜色越深复习越多' })}
    </div>
    <div class="dat-grid dat-grid--split">
      ${card('label-acc', '按标记正确率与平均分', table({ rowKey: 'label', stack: true, empty: '还没有带标记的反馈', rows: a.accuracy?.by_label || [], columns: [
    { key: 'label', label: '标记', render: r => labelChip(r.label) }, { key: 'questions', label: '题数', num: true }, { key: 'reviews', label: '复习', num: true },
    { key: 'correct', label: '答对', num: true }, { key: 'accuracy', label: '正确率', num: true, render: r => tone(r.accuracy) },
    { key: 'avg_score', label: '平均分', num: true, render: r => (r.avg_score == null ? '—' : String(r.avg_score)) }] }))}
      ${card('labels', '标记分布', env.labels.length
    ? html`<ul class="dat-bars dat-bars--labels">${each(env.labels, r => r.name, r => html`<li class="dat-bar">${labelChip(r.name)}${progress({ value: r.pct, max: 100, label: `${r.name} ${r.count} 题`, size: 'sm' })}<span class="dat-bar__val">${r.count}</span></li>`)}</ul>`
    : none('还没有用户标记', '在题目上打标记后，这里按题数排出来。'))}
    </div>`;
}

function questions(env) {
  const a = env.a;
  return html`
    ${card('question-status', '题目状态明细', questionsView(env.s, env.questions), { sub: '复燃待复核优先' })}
    ${card('leeches', '顽固题', table({ rowKey: 'uid', stack: true, empty: '没有顽固题：最近没有连续答错的题', rows: a.weak_spots?.leeches || [], columns: [
    { key: 'uid', label: 'UID', render: uidCell }, { key: 'subject', label: '科目' }, { key: 'category', label: '分类' },
    { key: 'wrong_streak', label: '连错', num: true, render: r => html`<span class="dat-tone" data-tone="danger">${r.wrong_streak}</span>` },
    { key: 'mastery', label: '掌握度', num: true, render: r => mastery(masteryOf(r)) }, { key: 'attempts', label: '复习', num: true },
    { key: 'act', label: '操作', render: actions }] }), { sub: '最近连续答错' })}
    ${card('struggling', '屡练不熟', table({ rowKey: 'uid', stack: true, empty: '没有屡练不熟的题', rows: a.weak_spots?.struggling || [], columns: [
    { key: 'uid', label: 'UID', render: uidCell }, { key: 'subject', label: '科目' }, { key: 'category', label: '分类' },
    { key: 'mastery', label: '掌握度', num: true, render: r => mastery(masteryOf(r)) }, { key: 'attempts', label: '复习', num: true },
    { key: 'fail_count', label: '答错', num: true, render: r => (r.fail_count ? html`<span class="dat-tone" data-tone="danger">${r.fail_count}</span>` : '0') },
    { key: 'act', label: '操作', render: actions }] }), { sub: '复习 ≥3 次且掌握度 <40%' })}`;
}

const panes = { overview, mastery: masteryAnalysis, practice, questions };

function analysisViews(env) {
  const active = env.s.section;
  return html`<div class="dat-tabs" data-key="tabs">${tabs({ label: '数据复盘分区', items: SECTIONS, value: active, idPrefix: 'dat-tab' })}</div>
    ${each(SECTIONS, section => section.id, section => html`<div class="dat-pane" role="tabpanel" id="${section.panel}"
      aria-labelledby="dat-tab-${section.id}" tabindex="0"${active === section.id ? '' : html` hidden`}>${panes[section.id](env)}</div>`)}`;
}

export function view(env) {
  const s = env.s;
  let body;
  if (!s.analytics && s.phase === 'error') {
    body = html`<div class="dat-state" data-key="state">${status({ tone: 'danger', text: `数据复盘没有加载成功：${s.error}`, block: true })}${button({ label: '重试', variant: 'primary', icon: 'refresh', action: 'data.refresh' })}</div>`;
  } else if (!s.analytics) {
    body = html`<div class="dat-state" data-key="state">${s.phase === 'loading' ? skeleton({ lines: 6 }) : ''}</div>`;
  } else {
    body = analysisViews(env);
  }
  return html`<div class="dat" data-key="dat"${s.analytics ? html` data-dat-ready="1"` : ''}>${head(s)}${body}</div>`;
}
