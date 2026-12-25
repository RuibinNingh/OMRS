/** 自动录入：审核队列顶部的任务进度，以及草稿详情里的原图截图与候选切换。 */
import { html, each } from '../../core/html.js';
import { button } from '../../ui/button.js';
import { imageUrl } from './drafts-state.js';
import { candidateTitleHtml } from '../../domain/zuoyebang-title.js';

const STEPS = { crop: '截取原图', render: '渲染题目', extract: '识别文字', draft: '生成草稿' };
const kindLabel = item => item.kind === 'switch' ? '换候选' : item.kind === 'crop' ? (item.location == null ? '画框题' : `第 ${item.location + 1} 题 · 原图`) : `第 ${item.location + 1} 题`;
export const activeEntry = items => (items || []).filter(item => ['queued', 'running', 'failed'].includes(item.status));

/** 队列顶部：只显示进行中与失败项；完成的项直接以草稿出现在下方「新题录入」。 */
export function entryTasksView(items) {
  const rows = activeEntry(items);
  if (!rows.length) return html``;
  const running = rows.filter(item => item.status !== 'failed').length, failed = rows.length - running;
  return html`<section class="arv-group arv-entry-tasks" data-key="group-entry-tasks" aria-label="录入任务">
    <h3>录入任务<span>${[running ? `进行中 ${running}` : '', failed ? `失败 ${failed}` : ''].filter(Boolean).join(' · ')}</span></h3>
    <ul>${each(rows, item => item.id, item => html`<li class="arv-entry-task" data-status="${item.status}" data-key="${item.id}">
      <span><strong>${kindLabel(item)}</strong><small>${item.status === 'failed' ? item.error || '录入失败' : item.status === 'running' ? `${STEPS[item.step] || '处理中'}…` : '排队中'}</small></span>
      ${item.status === 'failed' ? html`<span class="arv-entry-task-actions">${button({ label: '重试', size: 'sm', action: 'ai-review.entryRetry', arg: item.id })}${button({ label: '忽略', size: 'sm', variant: 'ghost', action: 'ai-review.entryDismiss', arg: item.id })}</span>` : ''}
    </li>`)}</ul></section>`;
}

const switchState = entry => {
  const items = entry?.items?.filter(item => item.kind === 'switch') || [];
  const pending = items.find(item => ['queued', 'running'].includes(item.status));
  return { pending, failed: !pending && items[0]?.status === 'failed' ? items[0] : null, kept: !pending && items.find(item => item.status === 'done')?.result?.kept_sections || [] };
};
/** 作业帮的全部识别结果；换结果在后台执行。 */
export function entryCandidates(state) {
  const { draft, entry } = state, { pending } = switchState(entry);
  const locked = ['done', 'discarded'].includes(draft.status) || state.busy || pending;
  return html`<div class="drf-entry-list" role="group" aria-label="作业帮结果">${(entry?.candidates || []).map((row, index) => html`<button type="button" class="drf-entry-candidate${row.index === entry.current ? ' on' : ''}"
    data-action="ai-review.draftEntrySwitch" data-arg="${row.index}" aria-pressed="${String(row.index === entry.current)}"${locked || row.index === entry.current ? html` disabled` : ''}>
    <strong>结果 ${index + 1}${row.index === entry.current ? ' · 当前' : ''}</strong><span class="drf-entry-title">${candidateTitleHtml(row.title)}</span></button>`)}</div>`;
}
export function entryNotices(state) {
  const { pending, failed, kept } = switchState(state.draft?.source_channel === 'entry' ? state.entry : null);
  return html`${pending ? html`<p class="drf-message" role="status">正在换成新的结果：${STEPS[pending.step] || '排队中'}…</p>` : ''}
    ${failed ? html`<p class="drf-error" role="alert">换候选失败：${failed.error}${button({ label: '重试', size: 'sm', action: 'ai-review.entryRetry', arg: failed.id })}</p>` : ''}
    ${kept.length ? html`<p class="drf-hint" role="status">已换结果；${kept.join('、')}有人工修改，保留原内容。</p>` : ''}`;
}

/** 草稿编辑器：作业帮原图截图、当前候选与其它候选。 */
export function entryPanel(state) {
  const draft = state.draft;
  if (draft?.source_channel !== 'entry' || !draft.entry) return html``;
  const origin = draft.entry, candidates = state.entry?.candidates || [];
  const where = origin.location == null ? '原图画框' : `第 ${origin.location + 1} 题`;
  return html`<section class="drf-entry" data-key="draft-entry" aria-label="自动录入来源">
    <div class="drf-section-head"><h3>自动录入 · 作业帮${where}</h3><span>${candidates.length ? `${candidates.length} 个结果` : '按原图截取'}</span></div>
    <div class="drf-entry-body">${origin.crop_sha ? html`<figure class="drf-entry-crop"><button type="button" class="drf-source__preview" data-action="ai-review.draftPreviewSource" data-arg="${origin.crop_sha}" aria-label="放大原图截图"><img loading="lazy" src="${imageUrl(origin.crop_sha)}" alt="作业帮题框截取的原图"></button><figcaption>原图截图</figcaption></figure>` : ''}
      <div class="drf-entry-candidates">${candidates.length ? html`<p class="drf-hint">内容来自所选结果；换一个结果会重新渲染与识别，人工改过的题目或答案保留。</p>${entryCandidates(state)}`
        : html`<p class="drf-hint">${draft.note?.startsWith('待补答案') ? '这道题按原图截取，没有作业帮答案；请补充答案或确认留空。' : '这道题没有可切换的作业帮结果。'}</p>`}
      ${entryNotices(state)}</div></div>
  </section>`;
}
