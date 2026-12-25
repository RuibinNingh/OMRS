/** 正式修改的逐字段卡片：行内差异、修改后渲染，以及就地修订、不采纳和恢复 AI 建议。 */
import { html, raw } from '../../core/html.js';
import { button } from '../../ui/button.js';
import { renderMd } from '../../domain/question/index.js';
import { problemMarkdown } from '../../domain/problem-markdown.js';
import { statuses as problemStatuses } from '../../domain/problems.js';
import { changesOf, editInput, isPending, previewValue } from './state.js';
import { fieldLabel, visibleChanges } from './focus-spec.js';
import { diffText, diffUseful, diffList } from './diff.js';

const same = (a, b) => JSON.stringify(a ?? '') === JSON.stringify(b ?? '');
const shown = (field, value) => field === 'status' ? problemStatuses[value] || value : value;

export function readable(value, kind, problem = false) {
  if (kind === 'list' || Array.isArray(value)) return html`<p>${(Array.isArray(value) ? value : []).map(v => typeof v === 'object' ? v.label || v.uid || v.question_id || '关联项目' : v).join('、') || '（空）'}</p>`;
  if (typeof value === 'boolean') return html`<p>${value ? '是' : '否'}</p>`;
  if (typeof value === 'number') return html`<p>${value}</p>`;
  return value ? html`<div class="q-md">${raw((problem ? problemMarkdown : renderMd)(String(value)))}</div>` : html`<p class="arv-muted">（空）</p>`;
}

/** AI 最初提交的字段值；人工修订后用于「恢复 AI 建议」。 */
export function suggestion(item, field) {
  const payload = item?.original_payload || {};
  const source = payload.patch || payload.arguments || payload.args || payload;
  return source && Object.hasOwn(source, field) ? source[field] : undefined;
}

function inlineDiff(before, after) {
  const parts = diffText(before, after);
  if (!diffUseful(parts)) return '';
  return html`<p class="arv-inline-diff" aria-label="原文差异">${parts.map(part => part.op === 'eq' ? part.text
    : part.op === 'del' ? html`<del>${part.text}</del>` : html`<ins>${part.text}</ins>`)}</p>`;
}

function body(change, after, problem) {
  const before = change.before;
  if (same(before, after)) return html`<div class="arv-keep">${readable(shown(change.field, before), change.kind, problem)}</div>`;
  if (change.kind === 'list' || Array.isArray(after)) {
    return html`<p class="arv-chips">${diffList(before, after).map(part => html`<span class="arv-chip" data-op="${part.op}">${part.op === 'del' ? html`<del>${part.text}</del>` : part.op === 'ins' ? html`<ins>${part.text}</ins>` : part.text}</span>`)}</p>`;
  }
  if (typeof after === 'number' || typeof before === 'number' || change.field === 'status' || typeof after === 'boolean') {
    return html`<p class="arv-scalar"><del>${String(shown(change.field, before) ?? '（空）')}</del> → <ins>${String(shown(change.field, after) ?? '（空）')}</ins></p>`;
  }
  const diff = before ? inlineDiff(before, after) : '';
  return diff ? html`${diff}<div class="arv-after-render"><h4>修改后效果</h4>${readable(after, change.kind, problem)}</div>
      <details class="arv-before-render"><summary>查看修改前原文</summary>${readable(before, change.kind, problem)}</details>`
    : html`<div class="arv-diff"><div><h4>当前内容</h4>${readable(before, change.kind, problem)}</div><div class="arv-after"><h4>修改后</h4>${readable(after, change.kind, problem)}</div></div>`;
}

function editor(s, field, value, change) {
  const disabled = s.busy ? html` disabled` : '';
  if (field === 'status' && s.item.preview?.problem_action) {
    return html`<select class="ui-select" aria-label="${fieldLabel(change)}" data-change="ai-review.editField" data-arg="${field}"${disabled}>${Object.entries(problemStatuses).map(([key, name]) => html`<option value="${key}"${value === key ? html` selected` : ''}>${name}</option>`)}</select>`;
  }
  if (typeof value === 'number' || change.kind === 'number') return html`<input class="ui-input" type="number" aria-label="${change.label || field}" value="${value}" data-input="ai-review.editField" data-arg="${field}"${disabled}>`;
  return html`<textarea class="ui-textarea" rows="${Array.isArray(value) ? 2 : Math.min(14, Math.max(4, String(value).split('\n').length + 1))}" aria-label="${change.label || field}" data-input="ai-review.editField" data-arg="${field}"${disabled}>${editInput(value)}</textarea>
    ${Array.isArray(value) ? html`<small class="arv-muted">用逗号或换行分隔。</small>` : ''}`;
}

function card(s, change, count) {
  const item = s.item, field = change.field, problem = !!item.preview?.problem_action;
  const editable = s.edited && Object.hasOwn(s.original || {}, field) && isPending(item);
  const local = editable && !same(s.edited[field], s.original[field]);
  const after = editable ? s.edited[field] : change.after;
  const kept = same(change.before, after);
  const ai = suggestion(item, field);
  const state = kept ? '不采纳 · 保持原值' : local ? '已人工修改 · 未保存' : item.revision > 1 && ai !== undefined && !same(ai, change.after) ? '已人工修订' : 'AI 建议';
  const editing = editable && (s.editing || s.fieldEditing === field);
  return html`<section class="arv-change" data-field="${field}" data-state="${kept ? 'kept' : local ? 'local' : 'proposed'}">
    <header class="arv-change-head"><h3>${fieldLabel(change)}</h3><span class="arv-change-state">${state}</span>
      ${editable ? html`<div class="arv-change-actions">
        ${s.editing ? '' : button({ label: editing ? '完成' : '修改', size: 'sm', variant: 'ghost', action: 'ai-review.fieldEdit', arg: field, pressed: editing, disabled: s.busy })}
        ${!kept && count > 1 ? button({ label: '不采纳', size: 'sm', variant: 'ghost', action: 'ai-review.fieldReject', arg: field, disabled: s.busy }) : ''}
        ${(kept || local) && ai !== undefined && !same(ai, after) ? button({ label: '恢复 AI 建议', size: 'sm', variant: 'ghost', action: 'ai-review.fieldRestore', arg: field, disabled: s.busy }) : ''}</div>` : ''}</header>
    ${editing ? html`<div class="arv-change-edit">${editor(s, field, after, change)}</div>` : ''}
    ${body(change, previewValue(item, after), problem)}</section>`;
}

export function changeCards(s) {
  // 目标编号等内部字段不进编辑区；空字段仍可由用户补写。
  const visible = visibleChanges(s.item), changes = changesOf(s.item).filter(change => visible.includes(change) || Object.hasOwn(s.original || {}, change.field));
  return html`<section class="arv-changes" aria-label="修改前后对照">${changes.map(change => card(s, change, changes.length))}</section>`;
}

/** 只读场景（批量预览、历史记录）沿用简单前后对照。 */
export function operationChanges(item) {
  return html`${changesOf(item).map(change => html`<section class="arv-change"><h3>${fieldLabel(change)}</h3>
    ${body(change, previewValue(item, change.after), !!item.preview?.problem_action)}</section>`)}`;
}
