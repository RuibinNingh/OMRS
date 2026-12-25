/** 待审核请求：一句问题、理由、原题与改动、同意后的结果。编辑时换成逐字段修订。 */
import { html, each } from '../../core/html.js';
import { button } from '../../ui/button.js';
import { status } from '../../ui/status.js';
import { nextReviewText } from '../../domain/question/next-review.js';
import { statuses as problemStatuses } from '../../domain/problems.js';
import { approvalLabel } from './operation-meta.js';
import { previewValue } from './state.js';
import { focusSpec, questionTargets, targetKey, visibleChanges, fieldLabel } from './focus-spec.js';
import { pair, fact, chips, marked, text, excerpt } from './compare-view.js';
import { draftCompare, draftMeta } from './draft-card.js';
import { relatedPreview } from './preview-view.js';
import { impactView, actionChoices, editForm, extraFields, traceView } from './operation-view.js';
import { changeCards } from './change-view.js';
import { labelPlanView } from './label-plan-view.js';
import { isLabelPlan, pageOf } from './label-plan-state.js';
import { resultView } from './result-view.js';

const detailOf = (s, row) => s.questions?.get(targetKey(row));
const LONG = new Set(['question_text', 'answer_text', 'cause', 'note', 'content', 'description_md', 'content_md']);
const SECTION = { question_text: '题目', answer_text: '答案', cause: '错因', note: '备注' };

/** 单题操作先给出题干；题干本身就是改动时不重复。 */
function context(s, { answer = false } = {}) {
  const target = questionTargets(s.item)[0];
  if (!target) return '';
  const detail = detailOf(s, target);
  const name = detail?.uid || target.uid || target.question_id;
  return html`<section class="arv-ask"><small>${name}</small>${!detail ? html`<p class="arv-muted" role="status">正在读取题目…</p>`
    : detail._fallback ? html`<p class="arv-effect">题目读取失败，请先到题库核对。</p>`
      : html`${text(detail.question)}${answer && detail.answer ? html`<details class="arv-more"><summary>看答案</summary>${text(detail.answer)}</details>` : ''}`}</section>`;
}

function questionRows(s, rows, right, note = () => '') {
  return html`<div class="arv-list">${each(rows, (row, i) => `${targetKey(row)}:${i}`, row => {
    const detail = detailOf(s, { uid: row.uid || '', question_id: row.question_id || '' });
    const name = detail?.uid || row.uid || row.question_id, line = detail && !detail._fallback && detail.question;
    return html`<div class="arv-line"><div><div class="arv-line-text">${line ? excerpt(line) : name}</div>
      <small>${[line ? name : '', note(row)].filter(Boolean).join(' · ')}</small></div><div class="arv-line-value">${right(row)}</div></div>`;
  })}</div>`;
}

const picture = (src, alt, notes = []) => html`<figure class="arv-figure"><img src="${src}" alt="${alt}">${notes.map(note => html`<figcaption class="arv-effect">${note}</figcaption>`)}</figure>`;
/** 新增、替换、裁剪和移除的图片，按所在章节并入正文对照。 */
function pictures(item) {
  const p = item.preview || {};
  return [...(p.diagrams || []).map(row => ({ section: row.section, left: row.before_src ? picture(row.before_src, '原来的配图') : '',
    right: picture(row.src, row.title || '新配图', row.warnings) })),
  ...(p.image_edits || []).map(row => ({ section: row.section, left: picture(row.before_src, '原来的图片'),
    right: row.after_src ? picture(row.after_src, '修改后的图片') : html`<p class="arv-effect">移除这张图片，原附件保留</p>` }))];
}

function changesView(s, { created = false } = {}) {
  const item = s.item, problem = !!item.preview?.problem_action, images = pictures(item), used = new Set();
  const changes = visibleChanges(item).filter(change => change.field !== 'question_ids');
  const isText = change => LONG.has(change.field) && !Array.isArray(change.after);
  const long = changes.filter(isText), short = changes.filter(change => !isText(change));
  const many = long.length > 1;
  const shown = (field, value) => field === 'status' ? problemStatuses[value] || value : typeof value === 'boolean' ? value ? '是' : '否' : value;
  return html`${long.map(change => {
    const section = SECTION[change.field] || change.label, after = previewValue(item, change.after, true);
    const own = images.filter(image => image.section === section && !used.has(image) && used.add(image));
    const view = change.before ? marked(change.before, after, problem) : { before: '', after: text(after, problem) };
    const left = change.before || own.some(image => image.left) ? html`${view.before}${own.map(image => image.left)}` : '';
    return pair({ label: many ? fieldLabel(change) : '', left, rightLabel: left ? '改成' : many ? '' : fieldLabel(change),
      right: html`${after || !own.length ? view.after : ''}${own.map(image => image.right)}` });
  })}
  ${images.filter(image => !used.has(image)).map(image => pair({ label: `${image.section}配图`, left: image.left, rightLabel: image.left ? '改成' : '新增', right: image.right }))}
  ${short.length ? html`<div class="arv-facts-list">${short.map(change => fact(fieldLabel(change), Array.isArray(change.after) ? chips(change.before, change.after)
    : change.before === '' || change.before == null || created ? String(shown(change.field, change.after))
      : html`<span class="arv-marks"><del>${String(shown(change.field, change.before))}</del><ins>${String(shown(change.field, change.after) || '清空')}</ins></span>`))}</div>` : ''}`;
}

function labelPlan(s) {
  const p = s.item.preview || {}, page = pageOf((p.items || []).filter(row => row.changed), s.labelPage);
  const verb = { create: '新建标记', update: '修改标记', merge: '合并标记', delete: '删除标记' };
  const on = (p.label_changes || []).filter(op => op.enabled), off = (p.label_changes || []).filter(op => !op.enabled && op.cross_scope);
  return html`${on.length ? html`<div class="arv-facts-list">${on.map(op => fact(verb[op.action] || '标记', html`<span class="arv-marks">${op.action === 'create' ? html`<ins>${op.after?.name}</ins>`
      : op.action === 'delete' ? html`<del>${op.before?.name}</del>` : html`<del>${op.before?.name}</del><ins>${op.action === 'merge' ? op.target_name || op.target_id : op.after?.name}</ins>`}</span>${op.cross_scope ? html` <span class="arv-effect">会影响其他科目</span>` : ''}`))}</div>` : ''}
    ${off.length ? html`<p class="arv-effect">另有 ${off.length} 项会影响其他科目，默认不执行；需要时点「改一下」勾选。</p>` : ''}
    ${p.counts?.uncertain ? html`<p class="arv-effect">有 ${p.counts.uncertain} 道题 AI 拿不准，这次不改。</p>` : ''}
    ${questionRows(s, page.items, row => chips(row.before, row.after), row => row.reason || '')}
    ${page.pages > 1 ? html`<nav class="arv-pager" aria-label="逐题分页">${button({ label: '上一页', size: 'sm', action: 'ai-review.labelPage', arg: String(page.page - 1), disabled: !page.page })}<span>${page.page + 1} / ${page.pages}</span>${button({ label: '下一页', size: 'sm', action: 'ai-review.labelPage', arg: String(page.page + 1), disabled: page.page + 1 >= page.pages })}</nav>` : ''}`;
}

function workflow(s) {
  const p = s.item.preview || {}, draft = p.draft || {};
  const extra = html`${p.reflection ? html`<section class="arv-part"><small>错因${p.reflection.occurred_at ? ` · ${p.reflection.occurred_at}` : ''}</small>${text(p.reflection.content_md)}</section>` : ''}
    ${p.problem ? html`<section class="arv-part"><small>${p.problem.kind === 'existing' ? '关联到已有问题' : '新建问题'}</small><p>${p.problem.kind === 'existing' ? p.problem_snapshot?.title || p.problem.id : p.problem.title || '未命名'}</p>
      ${p.problem.description_md ? text(p.problem.description_md, true) : ''}</section>` : ''}
    ${p.asset ? html`<section class="arv-part"><small>问题附件</small>${picture(p.asset.src, '问题附件')}</section>` : ''}`;
  return html`${draftCompare(draft, { extra })}${actionChoices(s)}`;
}

const problemName = item => item.preview?.problem_title ? html`<section class="arv-ask"><small>问题</small><p>${item.preview.problem_title}</p></section>` : '';
const BODY = {
  commit_draft: s => draftCompare(s.item.preview || {}),
  create_question_workflow: workflow,
  propose_label_plan: labelPlan,
  record_feedback: s => questionRows(s, s.item.preview?.items || [], row => row.is_correct == null ? '待确认'
    : html`<strong data-tone="${row.is_correct ? 'good' : 'bad'}">${row.is_correct ? '对' : '错'}${row.sub_score != null ? ` · ${row.sub_score} 分` : ''}</strong>`,
  row => (nextReviewText(row).match(/约 \d+ 天后/) || [''])[0].replace(/^约/, '下次约')),
  create_review_session: s => questionRows(s, s.item.preview?.items || [], row => row.source === 'proficiency' ? '巩固' : row.source === 'due' ? '到期' : ''),
  set_question_labels: s => questionRows(s, s.item.preview?.items || [], row => chips(row.before, row.after)),
  suspend_question: s => context(s, { answer: true }), resume_question: s => context(s, { answer: true }),
  move_question: s => html`${context(s)}${pair({ leftLabel: '现在', left: html`<p>${s.item.preview?.from}</p>`, rightLabel: '移到', right: html`<p>${s.item.preview?.to}</p>` })}`,
  create_category: s => pair({ rightLabel: '新分类', right: html`<p>${[s.item.preview?.subject, s.item.preview?.category].filter(Boolean).join(' / ')}</p>` }),
  add_reflection_entry: s => html`${context(s)}${changesView(s)}`, revise_reflection_entry: s => html`${context(s)}${changesView(s)}`,
  add_problem_asset: s => s.item.preview?.asset ? pair({ rightLabel: '附件', right: picture(s.item.preview.asset.src, '待保存的附件') }) : '',
  create_problem: s => html`${changesView(s, { created: true })}${linked(s)}`,
  update_problem: s => html`${problemName(s.item)}${changesView(s)}${linked(s)}`,
  link_problem_questions: s => html`${problemName(s.item)}${linked(s)}`, unlink_problem_questions: s => html`${problemName(s.item)}${linked(s)}`,
};
function linked(s) {
  const rows = questionTargets(s.item);
  return rows.length ? questionRows(s, rows, () => '') : '';
}
function fallback(s) {
  if (!visibleChanges(s.item).length && !pictures(s.item).length) return html`${relatedPreview(s.item)}${impactView(s.item.preview)}`;
  const own = visibleChanges(s.item).some(change => change.field === 'question_text' || change.label === '题目');
  return html`${own ? '' : context(s)}${changesView(s)}`;
}

function editBody(s) {
  if (isLabelPlan(s.item)) return labelPlanView(s);
  return html`${extraFields(s) ? editForm(s) : ''}${changeCards(s)}
    ${s.item.tool === 'create_question_workflow' ? html`<div class="arv-detail-tools">
      ${button({ label: '编辑题目草稿', action: 'ai-review.openDraft', arg: s.item.preview?.draft_id, disabled: s.busy })}
      ${button({ label: '载入最新草稿', action: 'ai-review.workflowRefresh', disabled: s.busy || s.dirty })}</div>` : ''}`;
}

export function focusFooter(note, buttons, tone = '') {
  return html`<footer class="arv-foot" data-key="focus-foot"><div><p${tone ? html` data-tone="${tone}"` : ''}>${note}</p><div class="arv-foot-actions">${buttons}</div></div></footer>`;
}

function footer(s, spec, unread) {
  const item = s.item, preview = item.preview || {}, partial = item.result?.applied_steps?.length;
  const cropping = item.tool === 'create_question_workflow' && preview.draft?.status === 'cropping';
  const approve = label => button({ label, variant: 'primary', size: 'lg', action: 'ai-review.approve', loading: s.busy, disabled: unread || cropping || isLabelPlan(item) && s.dirty });
  if (s.dirty) return focusFooter('有修改还没保存，同意时会一起保存。', html`${button({ label: '放弃修改', size: 'lg', action: 'ai-review.discardEdits', disabled: s.busy })}
    ${button({ label: '仅保存', size: 'lg', action: 'ai-review.save', disabled: s.busy })}${approve(`保存并${approvalLabel(item)}`)}`);
  if (s.editing) return focusFooter('改完可以直接同意，也可以先保存再看一遍。', html`${button({ label: '返回', size: 'lg', action: 'ai-review.edit', disabled: s.busy })}${approve(spec.yes)}`);
  const editable = !partial && Object.keys(s.original || {}).some(field => !field.startsWith('include_'));
  return focusFooter(cropping ? '配图还没框选，点「改一下」编辑题目草稿。' : spec.after, html`${button({ label: '不要', size: 'lg', action: 'ai-review.reject', disabled: s.busy || unread })}
    ${item.tool === 'commit_draft' ? button({ label: '改一下', size: 'lg', action: 'ai-review.openDraft', arg: preview.draft_id, disabled: s.busy })
      : editable ? button({ label: '改一下', size: 'lg', action: 'ai-review.edit', disabled: s.busy }) : ''}${approve(spec.yes)}`, cropping ? 'warn' : '');
}

export function focusView(s) {
  const item = s.item, spec = focusSpec(item), draft = item.tool === 'commit_draft' ? item.preview : item.tool === 'create_question_workflow' ? item.preview?.draft : null;
  const unread = !!s.detailError || !!s.error?.startsWith('详情刷新失败');
  return html`<article class="arv-operation arv-focus-item arv-operation-focus" data-key="operation-${item.id}" data-tool="${item.tool}">
    <div class="arv-focus-body"><div class="arv-focus-in"><h2>${spec.title}</h2>
      ${draft ? html`<p class="arv-why">${draftMeta(draft)}</p>` : ''}${spec.why ? html`<p class="arv-why">${spec.why}</p>` : ''}
      ${s.error ? status({ tone: 'danger', text: s.error }) : ''}${unread ? button({ label: '重试详情', action: 'ai-review.retry', disabled: s.busy }) : ''}
      ${s.note ? status({ tone: 'success', text: s.note }) : ''}
      ${item.error_code ? status({ tone: 'danger', text: `上次没有执行成功：${item.error_code}` }) : ''}
      ${s.editing ? editBody(s) : (Object.hasOwn(BODY, item.tool) ? BODY[item.tool] : fallback)(s)}
      ${resultView(item)}${traceView(s)}</div></div>
    ${footer(s, spec, unread)}</article>`;
}
