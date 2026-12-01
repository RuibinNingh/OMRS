import { html, each } from '../../core/html.js';
import { formatNumber, formatPercent, formatMastery } from '../../core/format.js';
import { masteryOf, compareValue, VALUE_POOL_LABELS } from '../../domain/items.js';
import { button } from '../../ui/button.js';
import { empty } from '../../ui/empty.js';
import { questionPips } from '../../ui/question-pips.js';
import { segmented } from '../../ui/segmented.js';
import { skeleton } from '../../ui/skeleton.js';
import { stepper } from '../../ui/stepper.js';
import { tag } from '../../ui/tag.js';
import { questionKey } from '../../domain/question/ref.js';
import {
  dayLabel, itemKind, MAX_TODAY_COUNT, readableDays, recallCells, rhythmDays, todayCardId, todayPips, todayWarnings, weekday,
} from './today.js';

const TONES = { new_fresh: 'accent', new_backlog: 'info', relearn: 'warning', review: 'neutral', killed_review: 'success', early: 'neutral' };
const digits = v => formatNumber(v, { digits: 0 });
const adjust = { label: '调整周末题量', action: 'schedule.todayCapacity', size: 'sm' };
const tidy = { label: '整理题目', action: 'schedule.todayTidy', size: 'sm' };

function summary(plan) {
  const history = plan.capacity.weekend_source === 'history';
  const weekendSource = history ? '近 4 周周末平均' : '周末默认值';
  const target = formatPercent(plan.target_recall);
  const [low, high] = plan.target_range;
  const level = Math.min(17, Math.max(0, Math.round((plan.target_recall - .75) * 100)));
  const day = `${weekday(plan.date)} · 建议 ${plan.suggested_count} 题`;
  const backlog = `积压 ${plan.backlog.old} 道 · 约 ${readableDays(plan.backlog.old_days)} 天消化完`;
  const newWait = plan.backlog.new_days == null ? '按当前录入速度排不完' : `约 ${readableDays(plan.backlog.new_days)} 天排完`;
  const details = html`<div class="sch-today__facts">
    <div class="sch-today__fact"><strong>${day}</strong>${plan.is_weekend ? html`<small>${weekendSource}</small>` : ''}</div>
    <div class="sch-today__fact" tabindex="0" title="按你的练习量自动调整：练得多就收紧，练得少就放宽">
      <strong>目标记忆预测 ${target}</strong><span class="sch-today__target" data-level="${level}" aria-hidden="true"></span>
      <small>${formatPercent(low)}–${formatPercent(high)}</small>
    </div>
    <div class="sch-today__fact"><button type="button" class="sch-today__fact-button" data-action="schedule.todayTips">${backlog}</button>
    <small>新题 ${plan.backlog.new} 道 · ${newWait}</small></div>
  </div>`;
  return html`<div id="today-status">
    <div class="sch-today__summary-wide">${details}</div>
    <details class="sch-today__summary-small" data-key="today-status-small"><summary>${target} · 积压 ${plan.backlog.old} · 约 ${readableDays(plan.backlog.old_days)} 天</summary>${details}</details>
  </div>`;
}

function rhythm(plan) {
  return html`<ol id="today-rhythm" class="sch-today__rhythm" aria-label="近 7 天实际、今天和未来 6 天预计">
    ${each(rhythmDays(plan), row => row.date, row => html`<li data-key="${row.date}" data-when="${row.when}" aria-label="${dayLabel(row.date)} ${weekday(row.date)}，${row.when === 'future' ? '预计 ' : '练了 '}${digits(row.count)} 题"${row.when === 'today' ? html` aria-current="date"` : ''}>
      <div class="sch-today__rhythm-track" aria-hidden="true">${row.rest ? html`<span title="这天休息，系统已自动顺延">休</span>` : html`<span class="sch-today__rhythm-bar" data-level="${row.level}"></span>`}</div>
      <span aria-hidden="true">${row.when === 'today' ? '今' : weekday(row.date).slice(1)}</span><strong aria-hidden="true">${row.rest ? '·' : digits(row.count)}</strong>
    </li>`)}
  </ol>`;
}

function tips(plan, dismissed) {
  return html`<div id="today-tips" class="sch-today__tips" aria-live="polite" tabindex="-1">
    ${each(todayWarnings(plan.warnings, dismissed), tip => tip.code, tip => html`<div class="sch-today__tip" data-key="${tip.code}" data-code="${tip.code}" data-level="${tip.level}">
      <span>${tip.text}</span><div class="sch-today__tip-actions">
      ${tip.code === 'welcome_back' ? button({ label: '关闭', title: '关闭欢迎回来提示', size: 'sm', variant: 'ghost', action: 'schedule.todayDismiss' }) : ''}
      ${tip.code === 'plans_pending' ? button({ label: '去完成已有计划', size: 'sm', action: 'schedule.view', arg: 'plans' }) : ''}
      ${tip.code === 'capacity_short' ? button(adjust) : ''}
      ${tip.code === 'capacity_short' || tip.code === 'intake_high' ? button(tidy) : ''}
      </div>
    </div>`)}
  </div>`;
}

function quantity(state, suggested) {
  const presets = [...new Set([suggested, 20, 25, 30])];
  return html`<div class="sch-today__quantity">
    ${stepper({ id: 'rec-target-count', label: '今日题量', value: state.draft, current: state.count ?? suggested, max: MAX_TODAY_COUNT,
      inputAction: 'schedule.target', stepAction: 'schedule.todayStep', error: state.inputError })}
    <div data-change="schedule.todayPreset">${segmented({ name: 'today-count', label: '题量预设', size: 'sm', value: state.count ?? suggested,
      options: presets.map(value => ({ value, label: value === suggested ? `今日建议 ${suggested}` : String(value) })) })}</div>
  </div>`;
}

function battery(item) {
  return html`<span class="schd-meta">掌握度 ${formatMastery(masteryOf(item), { newLabel: item.recall === null ? '新题' : '—' })}</span>`;
}

function card(item) {
  const kind = itemKind(item), key = questionKey(item);
  const flags = item.reason?.flags || [];
  const leech = flags.some(flag => (flag?.code || flag) === 'leech');
  return html`<article id="${todayCardId(item)}" data-key="${key}" data-card-key="${key}" class="sch-today__card" tabindex="-1">
    <header><strong>${item.uid}</strong>${battery(item)}<span class="schd-meta" title="${item.value_reason || ''}">价值 ${item.value_score ?? '—'} · ${VALUE_POOL_LABELS[item.value_pool] || '—'}</span></header>
    <div class="sch-today__preview" data-preview-uid="${item.uid}" data-key="today-preview-${key}" data-morph="skip"></div>
    <div class="sch-today__reasons">${tag({ label: item.reason?.text, tone: TONES[kind] })}
      ${leech ? tag({ label: `连错 ${item.wrong_streak} 次 · 建议整理`, tone: 'danger' }) : ''}
    </div>
  </article>`;
}

function groupList(items, groups, folded) {
  const byGroup = new Map();
  for (const item of items) {
    if (!byGroup.has(item.group)) byGroup.set(item.group, []);
    byGroup.get(item.group).push(item);
  }
  return html`<div id="today-groups" class="sch-today__groups">
    ${each(groups, group => group.subject, group => html`<details class="sch-today__group" data-key="${group.subject}"${folded.has(group.subject) ? '' : ' open'}>
      <summary data-action="schedule.todayFold" data-arg="${group.subject}">${group.subject} · ${group.count} 题 · 约 ${group.minutes} 分钟</summary>
      <div class="sch-today__cards">${[...(byGroup.get(group.subject) || [])].sort(compareValue).map(card)}</div>
    </details>`)}
  </div>`;
}

export function tidyList(items, inFlight) {
  return items.length ? html`<ul class="sch-today__tidy">
    ${each(items, questionKey, item => html`<li data-key="${questionKey(item)}">
      <div><strong>${item.uid}</strong> · ${item.subject}<br><small>连错 ${item.wrong_streak} 次${item.last_wrong_at ? ` · 最近答错 ${item.last_wrong_at}` : ''}</small></div>
      <div>${button({ label: '打开', size: 'sm', action: 'schedule.todayOpenTidy', arg: questionKey(item) })}
      ${button({ label: '停用', size: 'sm', action: 'schedule.todaySuspend', arg: questionKey(item), disabled: inFlight.has(questionKey(item)) })}</div>
    </li>`)}
  </ul>` : empty({ icon: 'check', title: '目前没有建议整理的题目', compact: true });
}

export function todayView(state, submitting, filterProblem) {
  const { data, loading, error, showLoading, dismissed, zero } = state;
  if (!data && !showLoading && !error) return html`<section id="today-panel" class="sch-today" data-key="today" aria-busy="${String(loading)}"><h2>今日推荐</h2></section>`;
  const plan = data?.plan;
  const items = data?.items || [];
  const remaining = plan?.pending_in_plans || 0;
  const canUse = items.length && !zero && !error && !loading && !filterProblem && !submitting;
  const disabled = canUse ? '' : html` disabled`;
  return html`<section id="today-panel" class="sch-today" data-key="today" aria-labelledby="today-title" aria-busy="${String(loading)}">
    <header class="sch-today__head"><h2 id="today-title">今日推荐</h2>
      <button type="button" id="today-why" class="ui-btn ui-btn--ghost ui-btn--sm" data-action="schedule.todayWhy"${plan ? '' : ' disabled'}>为什么？</button>
    </header>
    ${plan ? html`${summary(plan)}${rhythm(plan)}${tips(plan, dismissed)}${quantity(state, plan.suggested_count)}` : ''}
    ${error ? html`<div class="sch-today__tip" role="alert">未能更新今日推荐，请重试 ${button({ label: '重试', size: 'sm', action: 'schedule.todayRetry' })}</div>`
      : filterProblem ? html`<p class="schd-meta">${filterProblem}</p>` : ''}
    ${!plan && showLoading ? skeleton({ lines: 3, block: true, label: '正在读取今日推荐' }) : ''}
    ${plan && zero ? html`<p class="schd-meta"${items.length || state.leaving.length ? '' : html` id="today-pips"`}>今天休息也没关系</p>` : ''}
    ${items.length || state.leaving.length ? questionPips(todayPips(items), { id: 'today-pips', composition: plan.composition,
      action: 'schedule.todayPip', busy: loading, leaving: state.leaving }) : ''}
    ${items.length && !zero ? groupList(items, data.groups || [], state.folded)
      : plan && !zero ? empty({ icon: 'calendar', title: '今天没有需要安排的题。可以录入新错题，或在下方手动挑题',
          hint: remaining ? `已有计划还剩 ${remaining} 题` : '', compact: true,
          action: remaining ? { label: '去完成已有计划', action: 'schedule.view', arg: 'plans' } : undefined }) : ''}
    ${plan ? html`<div class="sch-today__actions">
      <button type="button" id="today-generate" class="ui-btn ui-btn--primary" data-action="schedule.todayGenerate"${disabled}>${submitting ? '正在生成…' : `生成今日计划（${zero ? 0 : items.length} 题）`}</button>
      <button type="button" id="rec-suggest" class="ui-btn" data-action="schedule.smart"${disabled}>放入已选再微调</button>
      <button type="button" id="today-tidy" class="ui-btn ui-btn--ghost" data-action="schedule.todayTidy">建议整理 ${plan.backlog.leech}</button>
    </div>` : ''}
  </section>`;
}
