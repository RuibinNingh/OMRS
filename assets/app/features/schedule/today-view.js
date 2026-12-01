import { html, each, cls } from '../../core/html.js';
import { formatNumber, formatMastery } from '../../core/format.js';
import { masteryOf, compareValue, VALUE_ORDER_HINT } from '../../domain/items.js';
import { button } from '../../ui/button.js';
import { empty } from '../../ui/empty.js';
import { segmented } from '../../ui/segmented.js';
import { skeleton } from '../../ui/skeleton.js';
import { stepper } from '../../ui/stepper.js';
import { questionKey } from '../../domain/question/ref.js';
import {
  dayLabel, displayKind, MAX_TODAY_COUNT, rhythmDays, shortReason, TODAY_KINDS,
  todayCardId, todayComposition, todayPips, todayWarnings, weekday,
} from './today.js';

const digits = value => formatNumber(value, { digits: 0 });
const adjust = { label: '调整周末题量', action: 'schedule.todayCapacity', size: 'sm' };
const tidy = { label: '整理题目', action: 'schedule.todayTidy', size: 'sm' };

function summary(plan, items, state, submitting, selectedCount, canUse) {
  const composition = todayComposition(plan.composition);
  const primary = !selectedCount && canUse;
  return html`<div id="today-status" class="sch-today__summary">
    <div class="sch-today__composition"><strong>${weekday(plan.date)} · 今天${state.zero ? 0 : items.length}题</strong>
      <span>${state.zero || !items.length ? '今天没有可新增的题' : composition.map(row => `${row.label}${row.count}`).join(' · ')}</span>
    </div>
    <button type="button" id="today-generate" class="${cls('ui-btn', primary && 'ui-btn--primary')}" data-action="schedule.todayGenerate" data-generate-plan="today" aria-busy="${String(submitting)}"${canUse && !submitting ? '' : html` disabled`}>${submitting ? '正在生成…' : `开始今天的${state.zero ? 0 : items.length}题`}</button>
  </div>`;
}

const rhythmDescription = row => `${dayLabel(row.date)} ${weekday(row.date)}，${row.when === 'future' ? '预计 ' : '已练 '}${digits(row.count)} 题`;

function rhythm(plan, selectedDate) {
  const rows = rhythmDays(plan);
  const selected = rows.find(row => row.date === selectedDate);
  return html`<div class="sch-today__rhythm-wrap">
    <div class="sch-today__rhythm-caption"><span><span class="sch-today__past-label">过去7天已练 · </span>未来6天预计</span><span id="today-rhythm-detail" role="status">${selected ? rhythmDescription(selected) : '点日期查看题量'}</span></div>
    <ol id="today-rhythm" class="sch-today__rhythm" aria-label="近7天实际、今天和未来6天预计">
      ${each(rows, row => row.date, row => html`<li data-key="${row.date}" data-when="${row.when}"${row.when === 'today' ? html` aria-current="date"` : ''}>
        <button type="button" class="sch-today__rhythm-day" data-action="schedule.todayDay" data-arg="${row.date}" aria-label="${rhythmDescription(row)}" aria-controls="today-rhythm-detail" aria-pressed="${String(selectedDate === row.date)}" title="${rhythmDescription(row)}">
          <span class="sch-today__rhythm-track" aria-hidden="true"><span class="sch-today__rhythm-bar" data-level="${row.level}"></span></span>
          <span aria-hidden="true">${row.when === 'today' ? '今' : weekday(row.date).slice(1)}</span><strong aria-hidden="true">${digits(row.count)}</strong>
        </button>
      </li>`)}
    </ol>
  </div>`;
}

function tips(plan, state) {
  const warnings = todayWarnings(plan.warnings || [], state.dismissed);
  if (!warnings.length) return '';
  return html`<details id="today-tips" class="sch-today__tips" data-key="today-tips"${state.tipsOpen ? ' open' : ''}>
    <summary data-action="schedule.todayWarnings" aria-expanded="${String(!!state.tipsOpen)}" aria-controls="today-tips-body"><span class="sch-today__tip-text">${warnings[0].text}</span><span class="sch-today__tip-count">${warnings.length > 1 ? `共${warnings.length}条提示` : '查看提示'}</span></summary>
    <div id="today-tips-body" class="sch-today__tips-body">
      ${each(warnings, tip => tip.code, tip => html`<div class="sch-today__tip" data-key="${tip.code}" data-code="${tip.code}" data-level="${tip.level}">
        <span>${tip.text}</span><div class="sch-today__tip-actions">
          ${tip.code === 'welcome_back' ? button({ label: '关闭', title: '关闭欢迎回来提示', size: 'sm', variant: 'ghost', action: 'schedule.todayDismiss' }) : ''}
          ${tip.code === 'plans_pending' ? button({ label: '去完成已有计划', size: 'sm', action: 'schedule.view', arg: 'plans' }) : ''}
          ${tip.code === 'capacity_short' ? button(adjust) : ''}
          ${tip.code === 'capacity_short' || tip.code === 'intake_high' ? button(tidy) : ''}
        </div>
      </div>`)}
    </div>
  </details>`;
}

function quantity(state, suggested) {
  const presets = [...new Set([suggested, 20, 25, 30])];
  return html`<div class="sch-today__quantity">
    <div data-change="schedule.todayPreset">${segmented({ name: 'today-count', label: '题量预设', size: 'sm', value: state.count ?? suggested,
      options: presets.map(value => ({ value, label: value === suggested ? `建议${suggested}` : String(value) })) })}</div>
    ${stepper({ id: 'rec-target-count', label: '今日题量', value: state.draft, current: state.count ?? suggested, max: MAX_TODAY_COUNT,
      inputAction: 'schedule.target', stepAction: 'schedule.todayStep', error: state.inputError })}
  </div>`;
}

const kindMark = kind => html`<span class="sch-today__kind" data-kind="${kind}" aria-hidden="true"></span>`;

function pips(items, plan, state) {
  const composition = todayComposition(plan.composition);
  const multiple = composition.length > 1;
  return html`<div class="ui-question-pips sch-today__pips" id="today-pips" aria-busy="${String(state.loading)}">
    ${multiple ? html`<ul class="ui-question-pips__list" aria-label="题位">
      ${each([...todayPips(items), ...state.leaving], (pip, index) => pip.key || index, pip => html`<li data-key="${pip.key}"${pip.leaving ? html` data-leaving aria-hidden="true" inert` : ''}>
        <button type="button" class="ui-question-pips__btn" data-action="schedule.todayPip" data-arg="${pip.key}" data-pip-key="${pip.key}" aria-label="${pip.label}" aria-controls="${pip.id}"${pip.leaving ? html` disabled tabindex="-1"` : ''}>${kindMark(pip.kind)}</button>
      </li>`)}
    </ul>` : ''}
    ${composition.length ? html`<ul class="ui-question-pips__legend" aria-label="题位图例">${composition.map(row => html`<li>${kindMark(row.kind)}${row.label} ${row.count}</li>`)}</ul>` : ''}
  </div>`;
}

function card(item, expandedKey) {
  const kind = displayKind(item), key = questionKey(item);
  const expanded = expandedKey === key;
  const id = todayCardId(item);
  const reason = shortReason(item);
  const flags = item.reason?.flags || [];
  const leech = flags.some(flag => (flag?.code || flag) === 'leech');
  return html`<article id="${id}" data-key="${key}" data-card-key="${key}" class="sch-today__card" tabindex="-1" data-expanded="${String(expanded)}">
    <button type="button" class="sch-today__row" data-action="schedule.todayExpand" data-arg="${key}" aria-expanded="${String(expanded)}" aria-controls="${id}-body">
      <span class="sch-today__lead"><span class="sch-today__identity"><span class="sch-today__category" data-kind="${kind}">${TODAY_KINDS[kind] || '推荐'}</span><strong title="${item.uid}">${item.uid}</strong></span>
        <span class="sch-today__snippet" data-preview-uid="${item.uid}" data-question-id="${item.question_id || ''}" data-preview-kind="snippet" data-key="today-snippet-${key}:${item.uid}" data-morph="skip">正在读取题干…</span></span>
      <span class="sch-today__metrics"><span>掌握度 ${formatMastery(masteryOf(item), { newLabel: item.recall === null ? '新题' : '—' })}</span><span title="${VALUE_ORDER_HINT} · ${item.value_reason || ''}">价值 ${item.value_score ?? '—'}</span></span>
      <span class="sch-today__reason" title="${reason}${leech ? `；连错${item.wrong_streak}次，建议整理` : ''}">${reason}${leech ? ' · 建议整理' : ''}</span>
      <span class="sch-today__chevron" aria-hidden="true">${expanded ? '−' : '+'}</span>
    </button>
    <div id="${id}-body" class="sch-today__body"${expanded ? '' : html` hidden`}>
      ${expanded ? html`<p class="schd-meta">${reason}${leech ? `；连错${item.wrong_streak}次，建议整理` : ''}</p><div class="sch-today__preview" data-preview-uid="${item.uid}" data-question-id="${item.question_id || ''}" data-preview-kind="full" data-key="today-preview-${key}:${item.uid}" data-morph="skip"></div>` : ''}
    </div>
  </article>`;
}

function groupList(items, groups, state) {
  const byGroup = new Map();
  for (const item of items) {
    if (!byGroup.has(item.group)) byGroup.set(item.group, []);
    byGroup.get(item.group).push(item);
  }
  return html`<div id="today-groups" class="sch-today__groups">
    ${each(groups, group => group.subject, group => html`<details class="sch-today__group" data-key="${group.subject}"${state.folded.has(group.subject) ? '' : ' open'}>
      <summary data-action="schedule.todayFold" data-arg="${group.subject}" aria-expanded="${String(!state.folded.has(group.subject))}" aria-controls="today-subject-${group.subject}">${group.subject} · ${group.count} 题 · 约${group.minutes}分钟</summary>
      <div id="today-subject-${group.subject}" class="sch-today__cards">${[...(byGroup.get(group.subject) || [])].sort(compareValue).map(item => card(item, state.expanded))}</div>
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

export function todayView(state, submitting, filterProblem, selectedCount = 0) {
  const { data, loading, error, showLoading, zero } = state;
  if (!data && !showLoading && !error) return html`<section id="today-panel" class="sch-today" data-key="today" aria-busy="${String(loading)}"><h2>今日推荐</h2></section>`;
  const plan = data?.plan;
  const items = data?.items || [];
  const remaining = plan?.pending_in_plans || 0;
  const canUse = !!items.length && !zero && !error && !loading && !filterProblem;
  return html`<section id="today-panel" class="sch-today" data-key="today" aria-labelledby="today-title" aria-busy="${String(loading)}">
    <header class="sch-today__head"><h2 id="today-title">今日推荐</h2>
      <button type="button" id="today-why" class="ui-btn ui-btn--ghost ui-btn--sm" data-action="schedule.todayWhy"${plan ? '' : html` disabled`}>为什么？</button>
    </header>
    ${plan ? html`${summary(plan, items, state, submitting, selectedCount, canUse)}${tips(plan, state)}${rhythm(plan, state.rhythmDate)}${quantity(state, plan.suggested_count)}` : ''}
    ${error ? html`<div class="sch-today__tip" role="alert">未能更新今日推荐，请重试 ${button({ label: '重试', size: 'sm', action: 'schedule.todayRetry' })}</div>`
      : filterProblem ? html`<p class="schd-meta">${filterProblem}</p>` : ''}
    ${!plan && showLoading ? skeleton({ lines: 3, block: true, label: '正在读取今日推荐' }) : ''}
    ${plan && zero ? html`<p class="schd-meta">今天休息也没关系</p>` : ''}
    ${plan && !zero && items.length ? pips(items, plan, state) : ''}
    ${items.length && !zero ? groupList(items, data.groups || [], state)
      : plan && !zero ? empty({ icon: 'calendar', title: '今天没有需要安排的题。可以录入新错题，或在下方手动挑题',
          hint: remaining ? `已有计划还剩 ${remaining} 题` : '', compact: true,
          action: remaining ? { label: '去完成已有计划', action: 'schedule.view', arg: 'plans' } : undefined }) : ''}
    ${plan ? html`<div class="sch-today__actions">
      <button type="button" id="rec-suggest" class="ui-btn ui-btn--sm" data-action="schedule.smart"${canUse && !submitting ? '' : html` disabled`}>放入已选再微调</button>
      <button type="button" id="today-tidy" class="ui-btn ui-btn--ghost ui-btn--sm" data-action="schedule.todayTidy">建议整理 ${plan.backlog.leech}</button>
    </div>` : ''}
  </section>`;
}
