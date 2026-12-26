/** 数据复盘视图：总览 / 分析 / 题目三个分区共用同一份分析快照。 */
import { html, each } from '../../core/html.js';
import { button } from '../../ui/button.js';
import { icon } from '../../ui/icon.js';
import { tabs } from '../../ui/tabs.js';
import { empty } from '../../ui/empty.js';
import { segmented } from '../../ui/segmented.js';
import { status } from '../../ui/status.js';
import { skeleton } from '../../ui/skeleton.js';
import { labelChip } from '../../domain/labels/index.js';
import { pct, ratio } from './state.js';
import { STAGES } from './progress.js';
import { stackBar, columnChart, weeklyChart, dueChart } from './charts.js';
import { questionsView } from './questions-view.js';

const SECTIONS = [
  { id: 'overview', label: '总览' },
  { id: 'analysis', label: '分析' },
  { id: 'questions', label: '题目' },
].map(section => ({ ...section, panel: `dat-section-${section.id}` }));

const none = (title, hint) => empty({ icon: 'chart', title, hint, compact: true });
const key = (tone, text) => html`<span class="dat-key" data-tone="${tone}">${text}</span>`;
const stageKeys = () => html`<span class="dat-keys">${STAGES.map(row => key(row.tone, row.label))}</span>`;

function card(id, title, body, side = '') {
  return html`<section class="dat-card" data-key="${id}" aria-labelledby="dat-${id}-t">
    <header class="dat-card__head"><h2 class="dat-card__title" id="dat-${id}-t">${title}</h2>${side ? html`<div class="dat-card__side">${side}</div>` : ''}</header>
    ${body}
  </section>`;
}

function bar(s) {
  const failed = s.phase === 'error' ? `刷新失败：${s.error}` : s.exportError ? `导出失败：${s.exportError}` : '';
  const at = String(s.analytics?.generated_at || '');
  return html`<div class="dat-bar" data-key="bar">
    ${tabs({ label: '数据复盘分区', items: SECTIONS, value: s.section, idPrefix: 'dat-tab' })}
    <div class="dat-status" id="data-status" role="status"${failed ? html` data-failed="1"` : html` title="数据截至 ${at || '—'}"`}>${failed ? status({ tone: 'danger', text: failed }) : at ? `${at.slice(11, 16)} 更新` : ''}</div>
    <div class="dat-bar__acts">
      ${button({ label: '刷新', icon: 'refresh', iconOnly: true, variant: 'ghost', action: 'data.refresh', loading: s.phase === 'loading' && !!s.analytics })}
      ${button({ label: '导出报告', icon: 'download', action: 'data.export', loading: s.exporting, title: '导出报告：含统计、原始历史与 JSON 的 Markdown' })}
    </div>
  </div>`;
}

/** 下钻到题目页对应筛选；没有题时只写数字，不给空入口。 */
const link = (arg, text, count) => (count ? html`<button type="button" class="dat-link" data-action="data.list" data-arg="${arg}">${text}</button>`
  : html`<span class="dat-note">${text}</span>`);
const figure = (value, label, before = '') => html`<div><dt>${label}</dt><dd>${value}${before ? html` <small>${before}</small>` : ''}</dd></div>`;

function library(env) {
  const { counts, total, a, tally } = env;
  if (!total) return card('library', '题库进度', none('题库里还没有题目', '录入题目后，这里按击杀、未掌握和没练过显示进度。'));
  const days = a.review_alert?.plan?.backlog?.new_days;
  const notes = [
    link('revived', `复燃待复核 ${tally.revived}`, tally.revived),
    link('trouble', `反复答错 ${tally.trouble}`, tally.trouble),
    !counts[2] ? '' : html`<span class="dat-note">${days == null ? '按现在的录入速度练不完' : `按现在的节奏约 ${Math.ceil(days)} 天练完`}</span>`,
  ];
  const suspended = a.overview?.suspended_count;
  return card('library', '题库进度', html`${stackBar(counts, { size: 'lg' })}
    <dl class="dat-parts">${STAGES.map((row, i) => html`<div class="dat-part" data-part="${row.tone}"><dt>${key(row.tone, row.label)}</dt>
      <dd class="dat-part__value"><b>${counts[i]}</b><span>${pct(ratio(counts[i], total))}</span></dd><dd>${notes[i]}</dd></div>`)}</dl>`,
  `共 ${total} 题${suspended ? `，另有停用 ${suspended} 题` : ''}`);
}

function overview(env) {
  const { a, weeks, recent, days, tally } = env;
  const before = recent.before.reviews ? recent.before : null;
  const clear = a.review_alert?.plan?.backlog?.old_days;
  const overdue = Number(a.forecast?.overdue) || 0;
  return html`${library(env)}
  <div class="dat-grid dat-grid--2">
    ${card('weekly', '每周练习', weeks.some(week => week.reviews) ? html`<dl class="dat-figures">
        ${figure(pct(recent.now.accuracy), '近 4 周正确率', before && `前 4 周 ${pct(before.accuracy)}`)}
        ${figure(`${recent.now.reviews} 次`, '近 4 周练习（含本周）', before && `前 4 周 ${before.reviews} 次`)}
      </dl>${weeklyChart(weeks)}` : none('近 12 周没有练习', '提交练习反馈后，这里按周显示次数和正确率。'), '上：正确率　下：练习次数')}
    ${card('due', '未来 14 天到期', days.length ? html`<dl class="dat-figures">
        ${figure(`${tally.due} 题`, overdue ? `今天该复习，其中 ${overdue} 题已逾期` : '今天该复习')}
        ${tally.due ? figure(clear == null ? '练不完' : `${Math.ceil(clear)} 天`, clear == null ? '到期比练得快' : '预计清完') : ''}
      </dl>${dueChart(days)}` : none('暂无到期预测', '完成练习后可查看未来题量。'),
    tally.due ? link('due', `查看这 ${tally.due} 题`, tally.due) : '')}
  </div>`;
}

function groupRow(row, max, name, { tag = 'div', sub = false, attrs = '' } = {}) {
  const cells = html`<span class="dat-row__name">${name}</span>
    <span class="dat-row__bar">${stackBar(row.counts, { width: row.total / max * 100, size: sub ? 'sm' : 'md' })}</span>
    <span class="dat-row__n"><span class="dat-hide">题数 </span>${row.total}</span><span class="dat-row__n"${row.counts[1] ? '' : html` data-zero="1"`}><span class="dat-hide">未掌握 </span>${row.counts[1]}</span>
    <span class="dat-row__n"><span class="dat-hide">正确率 </span>${pct(row.accuracy)}</span>`;
  return tag === 'button' ? html`<button type="button" class="dat-row"${attrs}>${cells}</button>` : html`<div class="dat-row${sub ? ' dat-row--sub' : ''}">${cells}</div>`;
}

function groups(env) {
  const { s, subjects, labels } = env;
  const byLabel = s.group === 'label';
  const rows = byLabel ? labels : subjects;
  const max = Math.max(1, ...rows.map(row => row.total));
  const open = s.open ?? subjects[0]?.name;
  const list = rows.length ? html`<div><div class="dat-row dat-row--head" aria-hidden="true"><span>${byLabel ? '标记' : '科目'}</span><span class="dat-row__bar"></span><span class="dat-row__n">题数</span><span class="dat-row__n">未掌握</span><span class="dat-row__n">正确率</span></div>
    <ul class="dat-rows">${each(rows, row => row.name, row => {
      if (byLabel) return html`<li data-key="${row.name}">${groupRow(row, max, labelChip(row.name))}</li>`;
      const on = row.name === open;
      return html`<li data-key="${row.name}">${groupRow(row, max, html`${icon(on ? 'chevron-down' : 'chevron-right')}${row.name}`, { tag: 'button',
        attrs: html` data-action="data.toggle" data-arg="${row.name}" aria-expanded="${on ? 'true' : 'false'}"` })}
        ${on ? html`<ul class="dat-subrows">${each(row.categories, c => c.name, c => html`<li data-key="${c.name}">${groupRow(c, max, c.name, { sub: true })}</li>`)}</ul>` : ''}</li>`;
    })}</ul></div>` : byLabel ? none('还没有用户标记', '在题目上打标记后，这里按标记对比。') : none('题库里还没有题目', '录入题目后，这里按科目和分类对比。');
  return card('groups', byLabel ? '标记' : '科目与分类', list, html`${stageKeys()}${segmented({ name: 'dat-group', label: '对比方式', size: 'sm', value: s.group,
    options: [{ value: 'subject', label: '科目' }, { value: 'label', label: '标记' }] })}`);
}

function analysis(env) {
  const { a, dist, killCount } = env;
  const ov = a.overview || {};
  const plot = (rows, options, title = '还没有练习记录') => (rows.some(row => row.parts.some(([value]) => value)) ? columnChart(rows, options) : none(title));
  return html`${groups(env)}
  <div class="dat-grid dat-grid--3">
    ${card('difficulty', '难度', plot(dist.difficulty, { label: '难度分布' }, '还没有题目'), stageKeys())}
    ${card('stability', '记忆稳定度', plot(dist.stability, { label: '记忆稳定度分布', thin: true }), '天')}
    ${card('stages', '复核档位', plot(dist.stages, { label: '已击杀题的复核档位', thin: true }, '还没有击杀的题'), killCount ? `累计击杀 ${killCount} 次` : '')}
    ${card('score', '自评分', plot(dist.score, { label: '自评分与对错' }), html`<span class="dat-keys">${key('bar', '对')}${key('soft', '错')}</span>`)}
    ${card('weekday', '星期', plot(dist.weekday, { label: '按星期的练习次数', thin: true }), ov.active_days ? `练过 ${ov.active_days} 天，最长连续 ${ov.longest_streak} 天` : '')}
    ${card('hour', '时段', plot(dist.hour, { label: '按小时的练习次数', showTick: i => i % 6 === 0 || i === 23 }), '点')}
  </div>`;
}

const panes = { overview, analysis, questions: env => questionsView(env.s, env.questions, env.today) };

export function view(env) {
  const s = env.s;
  let body;
  if (!s.analytics && s.phase === 'error') {
    body = html`<div class="dat-state" data-key="state">${status({ tone: 'danger', text: `数据复盘没有加载成功：${s.error}`, block: true })}${button({ label: '重试', variant: 'primary', icon: 'refresh', action: 'data.refresh' })}</div>`;
  } else if (!s.analytics) {
    body = html`<div class="dat-state" data-key="state">${s.phase === 'loading' ? skeleton({ lines: 6 }) : ''}</div>`;
  } else {
    body = html`${bar(s)}${each(SECTIONS, section => section.id, section => html`<div class="dat-pane" role="tabpanel" id="${section.panel}"
      aria-labelledby="dat-tab-${section.id}" tabindex="0"${s.section === section.id ? '' : html` hidden`}>${panes[section.id](env)}</div>`)}`;
  }
  return html`<div class="dat" data-key="dat"${s.analytics ? html` data-dat-ready="1"` : ''}>${body}</div>`;
}
