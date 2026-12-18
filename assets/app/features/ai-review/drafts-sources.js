/** 草稿来源工作台：图片选择、正文框与来源维护。 */
import { html, each } from '../../core/html.js';
import { button } from '../../ui/button.js';
import { imageSha, imageUrl } from './drafts-state.js';
import { reviewActions } from './drafts-review.js';
import { fullBox } from './drafts-canvas.js';

const boxState = row => !row.box ? '待框' : fullBox(row.box) ? '整图' : '已框';
function targetName(row, value) {
  const peers = value.blocks.filter(item => item.kind === 'image' && item.section === row.section);
  return `${row.section}图 ${peers.indexOf(row) + 1}`;
}
function cropHint(selected, value, drawNew, section) {
  if (selected) return `在图上拖动，为「${targetName(selected, value)}」框出范围；拖动已有框可移动，拉边角可缩放。`;
  return `在图上拖动，新增一张${drawNew ? section : section || '题目'}配图。`;
}

const boxOrigin = origin => ({ original: '完整原图', manual: '手动', ai: 'AI 建议', ai_edited: 'AI 建议后人工调整' })[origin] || '手动';

export function sourceView(draft, value, readonly) {
  const source = draft.source_images || [];
  const known = new Map([...source, ...(draft.conversation_images || [])].map(image => [imageSha(image), image]));
  const attached = value.source_images.map(sha => known.get(sha) || { sha256: sha });
  const available = (draft.conversation_images || []).filter(image => !image.missing && !value.source_images.includes(imageSha(image)));
  return html`<section class="drf-sources"><div class="drf-section-head"><h3>来源截图</h3><span>${attached.length} 张</span></div>
    ${draft.sources_complete === false ? html`<p class="drf-hint" role="status">旧草稿的来源未完整恢复，请核对并从本次对话截图补关联。</p>` : ''}
    ${attached.length ? html`<div class="drf-image-grid">${each(attached, image => imageSha(image), image => html`
      <figure class="drf-source" data-key="${imageSha(image)}">${image.missing ? html`<span>图片已不存在</span>` : html`<button type="button" class="drf-source__preview" data-action="ai-review.draftPreviewSource" data-arg="${imageSha(image)}" aria-label="预览来源截图 ${image.ref || imageSha(image)?.slice(0, 8)}"><img loading="lazy" src="${imageUrl(imageSha(image))}" alt="来源截图 ${image.ref || imageSha(image)?.slice(0, 8)}"></button>`}
        <figcaption>${image.ref || imageSha(image)?.slice(0, 10)} · ${image.width && image.height ? `${image.width}×${image.height}` : '原图'}
        ${readonly ? '' : draft.source_channel === 'mcp' && source.some(row => imageSha(row) === imageSha(image))
          ? html`<small>MCP 完整原图保留</small>`
          : button({ label: '取消关联', size: 'sm', action: 'ai-review.draftSourceRemove', arg: imageSha(image) })}</figcaption>
      </figure>`)}</div>` : html`<p class="drf-hint">尚未关联来源截图。</p>`}
    ${!readonly && available.length ? html`<div class="drf-source-add"><label for="drf-source-select">补关联本次对话截图</label>
      <select id="drf-source-select" class="ui-select"><option value="">请选择</option>${available.map(image => html`<option value="${imageSha(image)}">${image.ref || imageSha(image)?.slice(0, 10)} · ${image.width || '?'}×${image.height || '?'}</option>`)}</select>
      ${button({ label: '关联', size: 'sm', action: 'ai-review.draftSourceAdd' })}</div>` : ''}
  </section>`;
}

export function canvasPanel({ draft, value, canvasSha, selectedBlock, drawSection, drawNew, canvasZoom: zoom, busy, job }) {
  const images = (draft.source_images || []).filter(image => value.source_images.includes(imageSha(image)));
  if (!images.length || draft.status === 'discarded') return '';
  const current = images.find(image => imageSha(image) === canvasSha) || images[0];
  const sha = imageSha(current);
  const bodyBlocks = value.blocks.filter(row => row.kind === 'image' && row.image_sha === sha);
  const bodyReadonly = draft.status === 'done' || busy;
  const selected = bodyBlocks.find(row => (row.id || row._key) === selectedBlock);
  return html`<section class="drf-canvas"><div class="drf-canvas-head"><h3>原图框选</h3>
      <span class="drf-hint">${current.ref || sha.slice(0, 10)} · ${current.width}×${current.height}</span></div>
    ${images.length > 1 ? html`<div class="drf-canvas-tabs drf-canvas-images" role="group" aria-label="来源图">
      ${images.map((image, index) => html`<button type="button" class="drf-canvas-image" data-action="ai-review.draftCanvasImage"
        data-arg="${imageSha(image)}" aria-pressed="${String(sha === imageSha(image))}" aria-label="选择来源图 ${image.ref || index + 1}">
        ${image.missing ? html`<span>缺图</span>` : html`<img loading="lazy" src="${imageUrl(imageSha(image))}" alt="">`}<span><strong>${image.ref || `来源图 ${index + 1}`}</strong><small>${image.width} × ${image.height}</small></span></button>`)}
    </div>` : ''}
    ${current.missing ? html`<p role="status">图片已不存在</p>` : html`
    ${bodyReadonly && !bodyBlocks.length ? html`<p class="drf-hint">${draft.status === 'done' ? '正文已入库且只读。' : '处理中，请稍候。'}</p>`
    : html`<div class="drf-crop-targets" role="group" aria-label="框选目标">
      ${bodyBlocks.map(row => { const key = row.id || row._key;
        return html`<button type="button" class="drf-crop-target" data-role="${row.section === '答案' ? 'answer' : 'question'}" data-action="ai-review.draftCanvasBlock" data-arg="${key}"
          aria-pressed="${String(key === selectedBlock)}"${bodyReadonly ? html` disabled` : ''}>${targetName(row, value)}<small>${boxState(row)}</small></button>`; })}
      ${bodyReadonly ? '' : ['题目', '答案'].map(section => html`<button type="button" class="drf-crop-target is-new" data-role="${section === '答案' ? 'answer' : 'question'}" data-action="ai-review.draftNewBox" data-arg="${section}"
          aria-pressed="${String(Boolean(drawNew && !selectedBlock && drawSection === section))}">+ ${section}配图</button>`)}</div>`}
    <div class="drf-canvas-wrap" data-zoom="${zoom || 'fit'}"><div class="ib-stage-img" id="drf-stage-img" data-morph="skip" tabindex="-1"></div></div>
    <div class="drf-canvas-foot"><div class="drf-zoom" role="group" aria-label="原图缩放">
      ${[['fit', '整页'], ['width', '适宽'], ['zoom', '放大']].map(([mode, label]) => button({ label, size: 'sm', variant: 'ghost', action: 'ai-review.draftZoom', arg: mode, pressed: (zoom || 'fit') === mode }))}<span class="drf-hint" id="drf-canvas-zoom"></span></div>
      <p class="drf-hint" role="status">${bodyReadonly ? '正文只读。' : cropHint(selected, value, drawNew, drawSection)}</p>
</div>
    ${selected && !bodyReadonly ? html`<div class="drf-canvas-tools">
      ${selected.box && !fullBox(selected.box) ? button({ label: '改回整图', size: 'sm', action: 'ai-review.draftWhole', arg: selected.id || selected._key }) : ''}
      ${!selected.box ? button({ label: '使用整图', size: 'sm', action: 'ai-review.draftWhole', arg: selected.id || selected._key }) : ''}
      ${selected.box ? button({ label: '删除当前框', size: 'sm', variant: 'danger', action: 'ai-review.draftClearBox', arg: selected.id || selected._key }) : ''}
      ${selected.box ? button({ label: job ? '正在转文字…' : '转为文字', size: 'sm', action: 'ai-review.draftExtract', arg: selected.id || selected._key,
        disabled: busy || Boolean(job) || !selected.id }) : ''}
      ${selected.box && !selected.id ? html`<small>先暂存新配图，再转文字。</small>` : ''}</div>` : ''}
    ${job ? html`<p class="drf-message" role="status">转文字任务：${job.status === 'queued' ? '排队中' : '处理中'} · ${job.processed || 0}/${job.total || 1}</p>` : ''}
    `}
  </section>`;
}

export function sourceWorkspace(state, readonly) {
  return html`<div class="drf-source-workspace"><section class="drf-source-content">${canvasPanel(state)}</section>
    <aside class="drf-source-inspector" aria-label="来源 Inspector">${sourceView(state.draft, state.value, readonly || state.busy)}
      ${reviewActions(state)}</aside>
  </div>`;
}
