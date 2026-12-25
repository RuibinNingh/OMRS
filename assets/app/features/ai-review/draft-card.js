/** 一道待录入题目：来源图对照、题目、答案及附带内容。草稿、入库提案和联合录入共用。 */
import { html } from '../../core/html.js';
import { imageSha, imageUrl } from './drafts-state.js';
import { snapshotImage } from './preview-view.js';
import { pair, text } from './compare-view.js';

export const draftMeta = draft => [[draft.subject, draft.category].filter(Boolean).join(' / ') || '还没填科目和分类',
  `难度 ${draft.difficulty || '未填'}`, (draft.knowledge_points || []).join('、'), (draft.labels || []).length ? `标记 ${draft.labels.join('、')}` : ''].filter(Boolean).join(' · ');

function piece(block, draft) {
  const note = block.note && draft.source_channel !== 'entry' ? html`<p class="arv-muted">${block.note}</p>` : '';
  if (block.kind === 'text') return block.text?.trim() ? text(block.text) : html`<p class="arv-effect">这段文字是空的</p>`;
  if (block.kind === 'svg') return html`<figure class="arv-figure"><img src="${block.svg?.src || ''}" alt="${block.svg?.title || '题目配图'}">
    ${(block.svg?.warnings || []).map(warning => html`<figcaption class="arv-effect">${warning}</figcaption>`)}</figure>${note}`;
  return html`<figure class="arv-figure">${block.box ? snapshotImage(block, draft.source_images || []) : html`<p class="arv-effect">配图还没框选</p>`}</figure>${note}`;
}

/** 将录入的内容；extra 放联合录入的错因与问题。 */
export function draftContent(draft, extra = '') {
  const section = name => (draft.blocks || []).filter(block => block.section === name).map(block => piece(block, draft));
  const answers = section('答案');
  return html`<div class="arv-paper">${section('题目')}</div>
    <section class="arv-part"><small>答案</small>${answers.length ? answers : html`<p class="arv-effect">没有答案</p>`}</section>
    ${draft.cause ? html`<section class="arv-part"><small>错因${draft.cause_verification === 'client_asserted' ? ' · 外部助手提供，请核对' : ''}</small>${text(draft.cause)}</section>` : ''}
    ${draft.note ? html`<section class="arv-part"><small>备注</small>${text(draft.note)}</section>` : ''}${extra}`;
}

/** 自动录入只放用户拍的那一块；其它来源依次列出原图。 */
export function draftSources(draft, { zoom = false } = {}) {
  const crop = draft.source_channel === 'entry' && draft.entry?.crop_sha;
  const images = crop ? [{ sha256: crop }] : (draft.source_images || []).filter(imageSha);
  if (!images.length) return '';
  return html`${images.map((image, i) => {
    const alt = crop ? '你拍的题目' : `原图 ${i + 1}`;
    if (image.missing) return html`<p class="arv-effect">${alt}已不存在</p>`;
    const picture = html`<img loading="lazy" src="${imageUrl(imageSha(image))}" alt="${alt}">`;
    return zoom ? html`<button type="button" class="arv-source" data-action="ai-review.draftPreviewSource" data-arg="${imageSha(image)}" aria-label="放大${alt}">${picture}</button>`
      : html`<span class="arv-source">${picture}</span>`;
  })}`;
}

export const draftCompare = (draft, { extra = '', zoom = false } = {}) => pair({
  leftLabel: draft.source_channel === 'entry' ? '你拍的' : '原图', left: draftSources(draft, { zoom }),
  rightLabel: '将录入', right: draftContent(draft, extra) });
