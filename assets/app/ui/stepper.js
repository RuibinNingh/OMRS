/** 控制式整数步进器，模板与键盘解析供工作台和组件画廊共用。 */
import { html } from '../core/html.js';
import { icon } from './icon.js';

export function stepperValue(raw, min, max) {
  if (raw === '' || raw == null) return null;
  const value = Number(raw);
  return Number.isInteger(value) && value >= min && value <= max ? value : null;
}

export function stepperKey(event) {
  const delta = { ArrowUp: 1, ArrowDown: -1, PageUp: 5, PageDown: -5 }[event.key];
  if (!event.target?.matches?.('.ui-stepper__input') || !delta) return 0;
  event.preventDefault();
  return delta;
}

export function stepper({ id, label, value, current = value, min = 0, max = 60, inputAction, stepAction, error = '', disabled = false, focused = false } = {}) {
  const errId = `${id}-error`;
  const control = (delta, name, glyph, blocked) => html`<button class="ui-btn ui-btn--icon" type="button" aria-label="${name}" data-action="${stepAction}" data-arg="${delta}"${disabled || blocked ? ' disabled' : ''}>${icon(glyph)}</button>`;
  return html`<div class="ui-stepper">
    <label class="ui-stepper__label" for="${id}">${label}</label>
    <div class="ui-stepper__controls">
      ${control(-1, '减少 1 题', 'minus', Number(current) <= min)}
      <input class="ui-input ui-stepper__input${focused ? ' is-focus' : ''}" id="${id}" type="number" inputmode="numeric" min="${min}" max="${max}" step="1" value="${value}" data-input="${inputAction}"${disabled ? ' disabled' : ''}${error ? html` aria-invalid="true" aria-describedby="${errId}"` : ''}>
      ${control(1, '增加 1 题', 'plus', Number(current) >= max)}
    </div>
    ${error ? html`<span class="ui-field__error" id="${errId}" role="status">${error}</span>` : ''}
  </div>`;
}
