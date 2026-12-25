/** 新题草稿的默认审核画面：来源与将录入的内容左右对照，编辑收进「改一下」。 */
import { html } from '../../core/html.js';
import { button } from '../../ui/button.js';
import { commitProblem } from './drafts-state.js';
import { draftCompare, draftMeta } from './draft-card.js';
import { focusFooter } from './focus-view.js';
import { entryCandidates, entryNotices } from './entry-view.js';

export const showsFocus = state => Boolean(state.embedded && state.draft && state.value && !state.editor && state.draft.status === 'review');

export function draftFocus(state) {
  const { draft, value, busy, dirty, message, conflict, detailError } = state;
  const current = { ...draft, ...value.fields, blocks: value.blocks, source_images: (draft.source_images || []).filter(image => value.source_images.includes(image?.sha256 || image)) };
  const problem = commitProblem(value);
  const others = draft.source_channel === 'entry' && (state.entry?.candidates || []).length > 1;
  return html`<main class="drf-detail arv-focus-item" data-key="focus-${draft.id}" data-draft-id="${draft.id}" data-revision="${draft.revision}">
    <div class="arv-focus-body"><div class="arv-focus-in"><h2>这道题录对了吗？</h2><p class="arv-why">${draftMeta(current)}</p>
      ${detailError ? html`<div class="drf-error" role="alert">读取草稿失败：${detailError}；当前内容保留。${button({ label: '重试', size: 'sm', action: 'ai-review.draftRetry' })}</div>` : ''}
      ${message ? html`<p class="drf-message" role="status">${message} ${conflict ? button({ label: '重新读取并放弃本地修改', size: 'sm', action: 'ai-review.draftReloadDetail' }) : ''}</p>` : ''}
      ${draftCompare(current, { zoom: true })}
      ${others ? html`<div class="arv-swap"><p>不是同一道题？<button type="button" class="arv-link" data-action="ai-review.draftCandidates" aria-expanded="${String(Boolean(state.candidatesOpen))}">换一个识别结果</button></p>
        ${state.candidatesOpen ? entryCandidates(state) : ''}</div>` : ''}${entryNotices(state)}</div></div>
    ${focusFooter(problem ? `还不能入库：${problem}。` : dirty ? '有修改还没保存，入库时会一起保存。' : '题目进入题库。', html`
      ${button({ label: '不要', size: 'lg', action: 'ai-review.draftDiscard', disabled: busy })}
      ${button({ label: '改一下', size: 'lg', action: 'ai-review.draftEditor', arg: 'open', disabled: busy })}
      ${button({ label: '入库', variant: 'primary', size: 'lg', action: 'ai-review.draftCommit', loading: busy, disabled: Boolean(problem) })}`, problem ? 'warn' : '')}</main>`;
}
