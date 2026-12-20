/** 单批的只读正文，长说明按需展开。预览只读冻结详情，不调用修订或撤销动作。 */
import { html } from '../../core/html.js';
import { masteryChangeText, nextReviewText } from '../../domain/question/next-review.js';
import { changesOf, FIELD_LABELS, previewValue } from './state.js';
import { draftSnapshot, relatedPreview } from './preview-view.js';
import { impactView } from './operation-view.js';
import { readable, operationChanges } from './change-view.js';
import { labelPlanView } from './label-plan-view.js';
import { diffText } from './diff.js';

function feedback(p) {
  return html`<section class="arv-proof-rows" aria-label="逐题反馈">
    ${p.user_statement ? html`<blockquote>${p.user_statement}</blockquote>` : ''}
    ${p.session_id ? html`<p class="arv-muted">复习计划 ${p.session_id}${p.session_left != null ? ` · 反馈后剩余 ${p.session_left} 题` : ''}</p>` : ''}
    ${(p.items || []).map(row => html`<div class="arv-proof-row">
      <strong>${row.uid || row.question_id}</strong><small>${masteryChangeText(row)}</small>
      <span data-tone="${row.is_correct ? 'good' : 'bad'}">${row.is_correct ? '答对' : '答错'} · ${row.sub_score} 分</span>
      <details><summary>${nextReviewText(row) || '查看预计影响'}</summary>
        <p>当前基础价值 ${row.value_score ?? '—'}${row.value_reason ? ` · ${row.value_reason}` : ''}</p>
        ${row.pre_recall != null && row.post_recall != null ? html`<p>预计记忆率 ${Math.round(row.pre_recall * 100)}% → ${Math.round(row.post_recall * 100)}%</p>` : ''}
        ${row.state ? html`<p>预计状态 ${row.state}</p>` : ''}</details>
    </div>`)}
    <p class="arv-muted">这些反馈将影响下次复习时间。</p></section>`;
}

function diagrams(rows) {
  return rows.map(row => html`<div class="arv-proof-figure">
    <div>${row.before_src ? html`<figure><img src="${row.before_src}" alt="原配图"><figcaption>原配图</figcaption></figure>` : ''}
      <figure><img src="${row.src}" alt="${row.title}"><figcaption>${row.section} · ${row.replace ? '替换' : '新增'}「${row.title}」</figcaption></figure>
    </div>
    ${(row.warnings || []).map(warning => html`<p class="arv-effect">${warning}</p>`)}
    <small>打印宽 90 mm · 高 ${row.print_height_mm} mm${row.min_font_pt != null ? ` · 最小文字 ${row.min_font_pt.toFixed(1)} pt` : ''}</small>
  </div>`);
}
function shortDiff(item, change) {
  const before = change.before, after = previewValue(item, change.after, true);
  const label = FIELD_LABELS[change.field] || change.label || change.field;
  if (typeof before !== 'string' || typeof after !== 'string' || !after || !before || before === after ||
    before.length + after.length > 520 || /[\\$*!\n]/.test(before + after)) {
    return operationChanges({ ...item, preview: { ...item.preview, changes: [change] } });
  }
  const parts = diffText(before, after);
  return html`<section class="arv-change"><h3>${label}</h3>
    <div class="arv-proof-line"><small>原文</small><span>${parts.map(part => part.op === 'eq' ? part.text : part.op === 'del' ? html`<del>${part.text}</del>` : '')}</span></div>
    <div class="arv-proof-line"><small>建议</small><span>${parts.map(part => part.op === 'eq' ? part.text : part.op === 'ins' ? html`<ins>${part.text}</ins>` : '')}</span></div></section>`;
}

export function batchPreview(item, b) {
  const p = item.preview || {};
  if (item.kind === 'draft') return draftSnapshot(item.draft || {}, true);
  if (item.tool === 'commit_draft') return draftSnapshot(p, true);
  if (item.tool === 'propose_label_plan') return labelPlanView({ item: { ...item, history_readonly: true }, edited: {},
    batchPreview: true, labelPage: b.labelPages.get(item.id) || 0 });
  if (item.tool === 'record_feedback') return feedback(p);
  const changes = changesOf(item);
  return html`${item.tool === 'suspend_question' ? html`<p class="arv-effect">停用后，这道题将退出复习推荐。</p>` : ''}
    ${item.tool === 'resume_question' ? html`<p>恢复后，这道题将重新参与复习推荐。</p>` : ''}
    ${relatedPreview({ ...item, preview: { ...p, diagrams: [] } })}
    ${!changes.length ? impactView(p) : item.type === 'question' ? changes.map(row => shortDiff(item, row)) : operationChanges(item)}
    ${diagrams(p.diagrams || [])}
    ${p.question || p.answer ? html`<details class="arv-context"><summary>对照完整题目与答案</summary>${readable(p.question)}${readable(p.answer)}</details>` : ''}`;
}
