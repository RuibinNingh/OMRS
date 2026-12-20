/** 拼块和清单共用同一份摘要。保留题号、影响数量与实际改动，不从题号猜题意。 */
import { html, raw } from '../../core/html.js';
import { renderMdInline } from '../../domain/question/index.js';
import { itemsNow } from '../../domain/data.js';
import { itemLabel, itemSummary, FIELD_LABELS, changesOf, previewValue } from './state.js';
import { snapshotImage } from './preview-view.js';
import { diffList, diffText } from './diff.js';

const shortNames = {
  commit_draft: '录入新题', propose_question_update: '修改题目', update_question_section: '修改正文',
  set_question_labels: '修改标记', propose_label_plan: '整理标记', create_review_session: '创建计划',
  record_feedback: '记录反馈', add_reflection_entry: '追加错因', revise_reflection_entry: '修订错因',
  create_question_workflow: '联合录入', link_problem_questions: '关联题目', unlink_problem_questions: '解除关联',
};
export const actionTitle = item => item.kind === 'draft' ? '录入新题' : shortNames[item.tool] || itemLabel(item);
const join = (...parts) => parts.filter(Boolean).join(' · ');
const plain = value => Array.isArray(value) ? value.map(plain).join('、') : typeof value === 'boolean' ? (value ? '是' : '否')
  : value && typeof value === 'object' ? value.label || value.uid || value.question_id || '关联项目' : String(value ?? '').trim();
const lines = (draft, section) => (draft.blocks || []).filter(block => block.section === section && block.kind === 'text')
  .map(block => block.text).join(' ').trim();
const field = change => FIELD_LABELS[change.field] || change.label || change.field;
export const previewText = value => {
  const text = plain(value).replace(/!\[\[.+?\]\]|!\[.*?\]\(.*?\)/g, '〔配图〕').replace(/\s+/g, ' ');
  return raw(renderMdInline(text.length > 150 ? text.slice(0, 149) + '…' : text));
};
const questionName = row => row.uid || row.label || row.question_id || '关联题目';
const rowName = row => row.category || questionName(row);
const outcome = row => row.is_correct == null ? '待确认' : row.is_correct ? '答对' : '答错';
const lesson = source => ({ due: '到期复习', proficiency: '巩固练习' })[source] || '';
const changeValue = (item, name) => changesOf(item).find(row => row.field === name)?.after;

function draftInfo(draft) {
  const blocks = draft.blocks || [], question = lines(draft, '题目'), answer = lines(draft, '答案');
  const figure = blocks.find(row => row.section === '题目' && ['image', 'svg'].includes(row.kind));
  const title = draft.knowledge_points?.[0] || figure?.svg?.title || (!figure && question) || draft.category || '新题';
  return { title, meta: join(draft.subject, draft.category !== title && draft.category), question, answer, figure,
    draft, detail: join(question !== title && question, answer && `答案 ${answer}`) || (figure ? '查看题图' : '') };
}
function labelsInfo(item, p, rows) {
  const op = p.label_changes?.find(row => row.enabled), args = item.payload || {};
  const name = op?.before?.name || op?.after?.name;
  const action = ({ create: '创建', update: '修改', merge: '合并', delete: '删除' })[op?.action];
  const title = name && action ? `${action}「${name}」` : args.add?.length ? `添加「${plain(args.add)}」`
    : args.remove?.length ? `移除「${plain(args.remove)}」` : '逐题整理标记';
  const total = p.counts?.changed ?? rows.length;
  const items = rows.filter(row => row.changed !== false);
  const same = name && items.every(row => row.after?.length === 1 && row.after[0] === name);
  return { title, meta: p.scope?.subject, count: `${total} 题`, detail: p.reason || join(`涉及 ${rows.length} 题`, p.message),
    rows: items.map(row => [questionName(row), same ? '' : plain(row.after) || '无标记']) };
}
export function digest(item) {
  const p = item.preview || {}, a = item.payload || {}, rows = p.items || [];
  const meta = p.uid || a.uid || p.session_id || p.subject || '';
  const reason = p.reason || a.reason || item.actor?.reason;
  const fallback = itemSummary(item) || p.message || '';
  const title = p.title || p.category || p.question || p.summary || actionTitle(item);
  if (item.kind === 'draft' || item.tool === 'commit_draft') return draftInfo(item.draft || p);
  if (item.tool === 'create_question_workflow') {
    const steps = ['录入新题', p.problem && '关联问题', p.reflection && '追加错因', p.asset && '保存附件',
      a.include_labels && p.post_actions?.labels?.length && '添加标记', a.include_review && p.post_actions?.review && '创建计划'].filter(Boolean);
    return { title: p.draft?.knowledge_points?.[0] || p.problem?.title || p.problem_snapshot?.title || p.draft?.category || title,
      meta: `${steps.length} 步`, detail: steps.join('、') };
  }
  if (item.tool === 'record_feedback') return { title: p.session_id ? '计划反馈' : '练习反馈', meta, count: `${rows.length} 题`,
    detail: p.user_statement, rows: rows.map(row => [questionName(row), outcome(row),
      row.is_correct == null ? '' : row.is_correct ? 'good' : 'bad', row.sub_score != null ? `${row.sub_score} 分` : '']) };
  if (item.tool === 'create_review_session') {
    const names = [...new Set(rows.map(row => row.category).filter(Boolean))];
    return { title: names.length === 1 ? `${names[0]}复习` : '复习计划', meta: rows[0]?.subject && rows.every(row => row.subject === rows[0].subject) ? rows[0].subject : '',
      count: `${rows.length} 题`, detail: names.join('、') || rows.map(questionName).join('、'),
      rows: rows.map(row => [rowName(row) === questionName(row) || names.length === 1 ? questionName(row) : row.category, lesson(row.source)]) };
  }
  if (['propose_label_plan', 'set_question_labels'].includes(item.tool)) return labelsInfo(item, p, rows);
  if (item.tool === 'suspend_question' || item.tool === 'resume_question') {
    return { title: p.path || meta || title, meta: p.path ? meta : '', detail: reason, effect: item.tool === 'suspend_question' ? '停止复习推荐' : '恢复复习推荐' };
  }
  if (item.tool === 'move_question') return { title: p.to, meta, detail: `${p.from} → ${p.to}` };
  if (item.type === 'problem') {
    const date = changeValue(item, 'occurred_at') || a.occurred_at;
    const question = a.question_id && itemsNow().find(row => row.question_id === a.question_id);
    return { title: a.title || changeValue(item, 'title') || question?.uid || title, meta: a.question_id || meta,
      detail: a.content_md || a.description_md || plain(a.question_ids) || reason || fallback, image: p.asset,
      footnote: date ? `${date} · 保留原记录` : '' };
  }
  const changes = changesOf(item).map(row => ({ ...row, after: previewValue(item, row.after, true) }));
  const edit = p.image_edits?.[0];
  const image = p.diagrams?.[0] || (edit && { src: edit.after_src || edit.before_src,
    title: `${edit.section} · ${({ remove: '移除图片', crop: '裁剪图片', replace: '替换图片' })[edit.action] || '图片修改'}` });
  if (changes.length || image) {
    const fields = changes.map(field).join('、') || '配图';
    return { title: p.question || changeValue(item, 'question_text') || image?.title || fields, meta, image, changes,
      detail: join(fields, reason || image?.title) };
  }
  return { title, meta, detail: reason || p.message || (title !== fallback ? fallback : '') };
}

function compactChange(change) {
  const { before, after } = change;
  if (Array.isArray(before) && Array.isArray(after)) {
    const diff = diffList(before, after).filter(part => part.op !== 'eq');
    return html`<div class="arv-delta"><small>${field(change)}</small><span>${diff.length ? diff.map(part => part.op === 'ins'
      ? html`<ins>＋ ${part.text}</ins>` : html`<del>－ ${part.text}</del>`) : '未变化'}</span></div>`;
  }
  const old = plain(before), next = plain(after);
  if (old === next) return html`<div class="arv-delta"><small>${field(change)}</small><span>未变化</span></div>`;
  // 对短修订只显示变化处及其前文。保留负号，避免手机只看见删除的旧值。
  if (old && next && old.length + next.length < 400 && !/[$\\!]/.test(old + next)) {
    const parts = diffText(old, next), pairs = [];
    for (let i = 0; i < parts.length; i++) {
      if (parts[i].op !== 'del' || parts[i + 1]?.op !== 'ins') continue;
      const label = parts[i - 1]?.text.split(/[，。；\n]/).pop()?.replace(/^当\s*/, '').trim().slice(-7);
      pairs.push({ label, from: parts[i].text, to: parts[i + 1].text });
    }
    if (pairs.length && pairs.length <= 2 && pairs.length * 2 === parts.filter(part => part.op !== 'eq').length
      && pairs.every(pair => pair.from.length + pair.to.length <= 16)) {
      return pairs.map(pair => html`<div class="arv-delta"><small>${pair.label || field(change)}</small><span><del>${pair.from}</del> → <ins>${pair.to}</ins></span></div>`);
    }
  }
  return html`<div class="arv-delta"><small>${field(change)}</small><span>${old && old.length + next.length < 16 ? html`<del>${previewText(before)}</del> → ` : ''}<ins>${next ? previewText(after) : '清空'}</ins></span></div>`;
}

export function digestBody(info) {
  const { figure, image, rows, changes } = info;
  const art = figure?.svg || image;
  const picture = figure?.kind === 'image' ? figure.box ? snapshotImage(figure, info.draft.source_images || []) : html`<span class="arv-effect">待框选</span>`
    : art?.src ? html`<img src="${art.src}" alt="${art.title || '配图'}">` : '';
  return html`<div class="arv-piece-title"><strong>${previewText(info.title)}</strong>${info.count ? html`<small>${info.count}</small>` : ''}</div>
    ${info.draft && info.title === info.question && !picture ? '' : html`<div class="arv-piece-body"><div class="arv-piece-text">
      ${info.draft ? html`<span class="arv-excerpt">${previewText(info.question)}</span>`
      : rows?.length ? rows.slice(0, 4).map(([name, value, tone, score]) => html`<span class="arv-piece-line"><span>${name}</span><small data-tone="${tone}">${value}${score ? html`<span class="arv-feedback-score"> · ${score}</span>` : ''}</small></span>`)
      : changes?.length ? changes.slice(0, 3).map(compactChange)
      : html`<span class="arv-excerpt">${previewText(info.detail)}</span>`}
      ${(rows?.length > 4 || changes?.length > 3) ? html`<small>另有 ${rows?.length > 4 ? `${rows.length - 4} 题` : `${changes.length - 3} 处改动`}</small>` : ''}
    </div>${picture ? html`<div class="arv-piece-art">${picture}</div>` : ''}</div>`}
    ${info.answer ? html`<div class="arv-piece-answer"><small>答案</small><strong>${previewText(info.answer)}</strong></div>` : ''}
    ${info.footnote ? html`<small>${info.footnote}</small>` : ''}
    ${info.effect ? html`<span class="arv-effect">${info.effect}</span>` : ''}`;
}
