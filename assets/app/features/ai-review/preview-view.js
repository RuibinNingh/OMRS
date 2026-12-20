/** 领域影响预览：只使用服务端已经核对的快照。 */
import { html, raw } from '../../core/html.js';
import { button } from '../../ui/button.js';
import { renderMd } from '../../domain/question/index.js';
import { questionImagePreview } from '../../domain/ai-review.js';
import { draftSvgView } from './drafts-svg.js';
import { imageSha, imageUrl } from './drafts-state.js';
import { masteryChangeText } from '../../domain/question/next-review.js';

const list = values => (values || []).join('、') || '（无）';
const text = value => value ? html`<div class="q-md">${raw(renderMd(value))}</div>` : html`<p class="arv-muted">（空）</p>`;
export function snapshotImage(block, images) {
  const source = images.find(image => (image.sha256 || image.image_sha) === block.image_sha) || {};
  if (source.missing) return html`<span class="arv-effect">图片已不存在</span>`;
  const width = source.width || 1, height = source.height || 1, box = block.box || { x: 0, y: 0, w: 1, h: 1 };
  return html`<svg class="arv-draft-image" role="img" aria-label="${block.section}裁图预览" viewBox="${box.x * width} ${box.y * height} ${box.w * width} ${box.h * height}">
    <image href="/api/drafts/image?sha=${encodeURIComponent(block.image_sha)}" width="${width}" height="${height}"></image></svg>`;
}
function sources(images = []) {
  const rows = images.filter(imageSha);
  return rows.length ? html`<details class="arv-context arv-source-proof">
    <summary>对照来源原图 · ${rows.length} 张</summary>
    ${rows.map((row, i) => row.missing ? html`<p class="arv-effect">原图 ${i + 1} 已不存在</p>`
      : html`<img loading="lazy" src="${imageUrl(imageSha(row))}" alt="来源原图 ${i + 1}">`)}
  </details>` : '';
}
export function draftSnapshot(preview, compact = false) {
  if (compact) return html`<section class="arv-proof-draft">
    <p class="arv-muted">${[preview.subject, preview.category, preview.difficulty && `难度 ${preview.difficulty}`].filter(Boolean).join(' / ')}
      ${preview.knowledge_points?.length ? ` · ${list(preview.knowledge_points)}` : ''}${preview.labels?.length ? ` · 标记 ${list(preview.labels)}` : ''}</p>
    ${(preview.blocks || []).map((block, i) => html`<div>${preview.blocks[i - 1]?.section !== block.section && block.section !== '题目' ? html`<h4>${block.section}</h4>` : ''}
      ${block.kind === 'svg' ? html`<figure class="arv-proof-art"><img src="${block.svg?.src}" alt="${block.svg?.title || '题目配图'}">
        ${(block.svg?.warnings || []).map(warning => html`<p class="arv-effect">${warning}</p>`)}</figure>`
        : block.kind === 'image' ? block.box ? snapshotImage(block, preview.source_images || []) : html`<span class="arv-effect">请先单独审核并框选图片。</span>` : text(block.text)}
      ${block.note ? html`<p class="arv-muted">${block.note}</p>` : ''}</div>`)}
    ${preview.cause ? html`<div><h4>错因</h4>${text(preview.cause)}</div>` : ''}
    ${preview.note ? html`<div><h4>补充备注</h4>${text(preview.note)}</div>` : ''}
    ${sources(preview.source_images)}
    ${preview.draft_id ? html`<p class="arv-muted">草稿 ${preview.draft_id} · 第 ${preview.revision} 版</p>` : ''}</section>`;
  return html`<section class="arv-draft-snapshot"><h3>草稿 ${preview.draft_id} · 第 ${preview.revision} 版</h3>
    <dl class="arv-facts"><div><dt>科目 / 分类</dt><dd>${preview.subject} / ${preview.category}</dd></div><div><dt>难度</dt><dd>${preview.difficulty}</dd></div>
      <div><dt>知识点</dt><dd>${list(preview.knowledge_points)}</dd></div><div><dt>标记</dt><dd>${list(preview.labels)}</dd></div></dl>
    <h4>错因</h4>${text(preview.cause)}<h4>补充备注</h4>${text(preview.note)}
    <div class="arv-draft-blocks">${(preview.blocks || []).map(block => html`<section class="arv-draft-block"><h4>${block.section} · ${block.kind === 'svg' ? 'SVG配图' : block.kind === 'image' ? '图片' : '文字'}</h4>
      ${block.kind === 'svg' ? draftSvgView(block) : block.kind === 'image' ? snapshotImage(block, preview.source_images || []) : text(block.text)}${block.note ? html`<p class="arv-muted">${block.note}</p>` : ''}</section>`)}</div>
    <p class="arv-muted">只审批此版本；编辑草稿后须重新发起入库审核。</p>
    ${button({ label: '打开草稿编辑器', action: 'ai-review.openDraft', arg: preview.draft_id })}</section>`;
}
export function relatedPreview(item) {
  const p = item.preview || {}, rows = p.items || [];
  return html`${p.uid ? html`<p>题目：${p.uid}${p.path ? ` · ${p.path}` : ''}</p>` : ''}
    ${item.tool === 'create_question_workflow' && p.draft ? html`<section class="arv-related"><h3>待录入题目</h3>
      <p>${p.draft.subject || ''} / ${p.draft.category || ''} · 难度 ${p.draft.difficulty ?? 5} · 草稿 ${p.draft.draft_id || p.draft_id || ''}</p>
      <p>知识点：${list(p.draft.knowledge_points)} · 标记：${list(p.draft.labels)}</p>
      ${p.draft.cause ? html`<h4>草稿错因</h4>${text(p.draft.cause)}` : ''}
      ${(p.draft.blocks || []).map(block => html`<section class="arv-change"><h4>${block.section} · ${block.kind === 'image' ? '图片' : block.kind === 'svg' ? 'SVG配图' : '文字'}</h4>${block.kind === 'image' ? snapshotImage(block, p.draft.source_images || []) : block.kind === 'svg' ? draftSvgView(block) : text(block.text)}</section>`)}
    </section>` : ''}
    ${item.tool === 'create_question_workflow' && p.problem ? html`<section class="arv-related"><h3>问题提案</h3>
      <p>${p.problem.kind === 'existing' ? `关联已有问题 · ${p.problem_snapshot?.title || p.problem.id}` : p.problem.title || '新建问题'}</p>
      ${p.problem.description_md ? text(p.problem.description_md) : ''}
    </section>` : ''}
    ${item.tool === 'create_question_workflow' && p.reflection ? html`<section class="arv-related"><h3>错因记录</h3>${text(p.reflection.content_md)}
      ${p.reflection.occurred_at ? html`<p>发生日期：${p.reflection.occurred_at}</p>` : html`<p class="arv-muted">发生日期：未知</p>`}
    </section>` : ''}
    ${p.asset ? html`<section class="arv-change"><h3>问题附件预览</h3><img class="md-img" src="${p.asset.src}" alt="待审核问题附件"><p>${p.asset.mime} · ${p.asset.bytes} 字节</p></section>` : ''}
    ${questionImagePreview(p.image_edits)}
    ${(p.diagrams || []).length ? html`<section class="arv-diagrams" aria-label="SVG配图审核"><h3>SVG配图 · 双栏阅读检查</h3>
      <p class="arv-muted">按90mm宽检查，整图打印。请核对图意、标注位置和信息密度；修改会保留旧附件。</p>
      ${p.diagrams.map(diagram => html`<section class="arv-change"><h4>${diagram.section} · ${diagram.title}</h4>
        <div class="arv-diff">${diagram.before_src ? html`<div><h4>当前配图</h4><img class="md-img" src="${diagram.before_src}" width="340" alt="当前配图"></div>` : ''}
          <div class="arv-after"><h4>${diagram.replace ? '替换后' : '新增配图'}</h4><img class="md-img" src="${diagram.src}" width="340" alt="${diagram.title}"></div></div>
        <p>图高 ${diagram.print_height_mm}mm${diagram.min_font_pt != null ? ` · 最小文字 ${diagram.min_font_pt.toFixed(1)}pt` : ''}</p>
        ${(diagram.warnings || []).map(warning => html`<p class="arv-muted">${warning}</p>`)}</section>`)}
    </section>` : ''}
    ${p.subject || p.category ? html`<p>科目 / 分类：${p.subject || ''} / ${p.category || ''}</p>` : ''}
    ${p.from || p.to ? html`<div class="arv-diff"><div><h4>当前位置</h4><p>${p.from}</p></div><div class="arv-after"><h4>移至</h4><p>${p.to}</p></div></div>` : ''}
    ${p.reason || item.payload?.reason || item.actor?.reason ? html`<p>原因：${p.reason || item.payload?.reason || item.actor.reason}</p>` : ''}${p.message ? html`<p>${p.message}</p>` : ''}
    ${p.problem_action && ['add_reflection_entry', 'revise_reflection_entry'].includes(item.tool) ? html`<p class="arv-muted">AI 提供的错因仍保留原来源；发生日期为空时记为未知，不自动回填记录时间。</p>` : ''}
    ${p.user_statement ? html`<blockquote>${p.user_statement}</blockquote>` : ''}
    ${p.session_id ? html`<p>复习计划：${p.session_id}${p.session_left != null ? `；提交后剩余 ${p.session_left} 道待反馈` : ''}</p>` : ''}
    ${rows.length ? html`<section class="arv-related"><h3>涉及 ${rows.length} 道题目</h3>${rows.map(row => html`<section class="arv-change"><h4>${row.uid || row.question_id || row.label || '关联题目'}</h4>
      ${row.subject || row.category ? html`<p>${row.subject || ''} / ${row.category || ''}${row.source ? ` · ${row.source === 'proficiency' ? '巩固' : '到期推荐'}` : ''}</p>` : ''}
      ${row.before || row.after ? html`<div class="arv-diff"><div><h4>当前标记</h4><p>${list(row.before)}</p></div><div class="arv-after"><h4>修改后标记</h4><p>${list(row.after)}</p></div></div>` : ''}
      ${Array.isArray(row.before) && Array.isArray(row.after) ? html`<p class="arv-muted">添加：${list(row.after.filter(value => !row.before.includes(value)))}；移除：${list(row.before.filter(value => !row.after.includes(value)))}</p>` : ''}
      ${row.is_correct != null ? html`<p>${row.is_correct ? '答对' : '答错'} · 自评分 ${row.sub_score}</p>` : ''}
      ${row.is_correct != null ? html`<p>${masteryChangeText(row)}</p><p>当前基础价值 ${row.value_score ?? '—'}${row.value_reason ? ` · ${row.value_reason}` : ''}</p>` : ''}
      ${row.pre_recall != null && row.post_recall != null ? html`<p>预计记忆预测：${Math.round(row.pre_recall * 100)}% → ${Math.round(row.post_recall * 100)}%${row.state ? ` · ${row.state}` : ''}</p>` : ''}</section>`)}</section>` : ''}`;
}
