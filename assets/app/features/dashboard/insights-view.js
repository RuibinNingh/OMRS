/** 仪表盘的可选日期、科目分类与真实负荷预览。 */
import { html, each } from '../../core/html.js';
import { button } from '../../ui/button.js';
import { progress } from '../../ui/progress.js';
import { empty } from '../../ui/empty.js';
import { formatNumber } from '../../core/format.js';

const quantity = value => formatNumber(value, { digits: Number.isInteger(value) ? 0 : 1 });

export function activityDetail(day) {
  if (!day) return '';
  return html`<div class="dsh-day-detail" data-key="day-detail">
    <p role="status" aria-live="polite"><strong>${day.key}</strong> · ${day.count} 次练习${day.correct == null ? '' : ` · ${day.correct} 对 · ${day.wrong} 错`}</p>
    <p>${day.subjects.length ? day.subjects.map(([name, count]) => `${name} ${count} 次`).join(' · ') : day.count ? '暂无科目摘要' : '当天暂无练习记录'}</p>
    ${day.questions.length ? button({ label: '看练过的题', size: 'sm', variant: 'ghost', iconRight: 'arrow-right', action: 'dashboard.dayQuestions' }) : ''}
  </div>`;
}

export function categories(subjects, selected, rows = []) {
  if (!subjects?.length) return '';
  return html`<div class="dsh-subjects" role="group" aria-label="切换薄弱科目">${each(subjects, row => row.key, row => html`<button type="button" class="ui-btn ui-btn--ghost ui-btn--sm" data-action="dashboard.subject" data-arg="${row.key}" aria-pressed="${String(row.key === selected)}">${row.key}</button>`)}</div>
    ${rows.length ? html`<ul class="dsh-categories">${each(rows, row => row.key, (row, index) => html`<li><button type="button" class="dsh-category__row" data-action="dashboard.category" data-arg="${index}" aria-label="${selected} · ${row.key}，已练 ${row.count} 题，没掌握 ${row.low} 道，掌握度 ${row.pct}%">
      <span>${row.key}</span><strong>${row.pct}%</strong>${progress({ value: row.pct, label: `${row.key} 掌握度`, tone: row.tone, size: 'sm' })}<small>已练 ${row.count} · 没掌握 ${row.low} →</small>
    </button></li>`)}</ul>` : empty({ title: '该科目还没有足够的分类样本', hint: '每个分类已练至少 5 题后显示。', compact: true })}`;
}

export function forecastCard(forecast) {
  const { days = [], selected, detail } = forecast || {};
  return html`<section class="dsh-card dsh-forecast" data-key="forecast" aria-labelledby="dsh-forecast-title">
    <div class="dsh-card__head dsh-card__head--row"><h2 class="dsh-card__title" id="dsh-forecast-title">未来 7 天负荷</h2>${button({ label: '查看安排', size: 'sm', variant: 'ghost', action: 'dashboard.openReview' })}</div>
    ${days.length ? html`<div class="dsh-forecast__legend"><span data-series="due">待复习旧题</span><span data-series="cap">预计练习量</span><span>单位：题</span></div>
      <ol class="dsh-forecast__days" aria-label="未来七天旧题负荷与预计练习量">${each(days, row => row.date, row => html`<li><button type="button" class="dsh-forecast__day" data-action="dashboard.forecastDay" data-arg="${row.date}" aria-pressed="${String(selected === row.date)}" aria-controls="dsh-forecast-detail" aria-label="${row.date} ${row.label}，旧题 ${quantity(row.due)} 题，预计练习量 ${quantity(row.cap)} 题">
        <span class="dsh-forecast__value">${row.due}</span><svg viewBox="0 0 40 100" preserveAspectRatio="none" aria-hidden="true"><rect class="dsh-forecast__due" x="3" y="${100 - row.dueHeight}" width="14" height="${row.dueHeight}"></rect><rect class="dsh-forecast__cap" x="23" y="${100 - row.capHeight}" width="14" height="${row.capHeight}"></rect></svg><span>${row.label}</span>
      </button></li>`)}</ol>
      <p class="dsh-card__foot" id="dsh-forecast-detail" role="status" aria-live="polite">${detail ? `${detail.date} · 旧题 ${quantity(detail.due)} 题 · 预计练 ${quantity(detail.cap)} 题${detail.due > detail.cap ? ` · 旧题多 ${quantity(detail.due - detail.cap)} 题` : ''}` : ''}</p>
      <p class="dsh-card__foot">按当前到期日与练习节奏估计，后续会随作答更新。</p>` : empty({ icon: 'calendar', title: '暂时没有负荷预测', hint: '刷新统计后再试。', compact: true })}
  </section>`;
}
