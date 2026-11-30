/** 今日推荐和仪表盘共享题位形状。只接收编排好的顺序和数量。 */
import { html, each } from '../core/html.js';

export const PIP_KINDS = Object.freeze({
  new_fresh: '新错题', new_backlog: '积压新题', relearn: '重练', review: '复习', killed_review: '击杀复核', early: '提前巩固',
});

const symbol = kind => html`<span class="ui-question-pips__mark" data-kind="${kind}" aria-hidden="true"></span>`;

export function questionPips(items, { composition, action = '', id = '', busy = false, leaving = [] } = {}) {
  const legend = Object.entries(PIP_KINDS).filter(([key]) => composition?.[key] > 0);
  return html`<div class="ui-question-pips" id="${id}" aria-busy="${String(busy)}">
    <ul class="ui-question-pips__list" aria-label="题位">
    ${each([...items, ...leaving], (item, i) => item.key || i, (item, i) => html`<li data-key="${item.key || i}"${item.leaving ? html` data-leaving aria-hidden="true" inert` : ''}>
      ${action && !item.leaving ? html`<button type="button" class="ui-question-pips__btn" data-action="${action}" data-arg="${item.key}" data-pip-key="${item.key}" aria-label="${item.label}" aria-controls="${item.id}">${symbol(item.kind)}</button>`
        : html`<span class="ui-question-pips__btn" role="img" aria-label="${item.label || PIP_KINDS[item.kind]}">${symbol(item.kind)}</span>`}
    </li>`)}
    </ul>
    ${legend.length ? html`<ul class="ui-question-pips__legend" aria-label="题位图例">${legend.map(([key, label]) => html`<li>${symbol(key)}${label} ${composition[key]}</li>`)}</ul>` : ''}
  </div>`;
}
