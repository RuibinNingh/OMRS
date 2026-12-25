/** 每类请求问用户的那一句话、理由和同意后的结果。只描述服务端已核对的动作。 */
import { approvalLabel } from './operation-meta.js';
import { changesOf, FIELD_LABELS } from './state.js';

export const fieldLabel = change => /^[a-z_]*$/.test(change.label || '') ? FIELD_LABELS[change.field] || change.label || change.field : change.label;
const same = (a, b) => JSON.stringify(a ?? '') === JSON.stringify(b ?? '');
/** 真正改变的字段；目标编号和版本由界面用原题代替。 */
const INTERNAL = new Set(['id', 'question_id', 'expected_revision', 'expected_content_hash', 'reason', 'recurrence_of']);
export const visibleChanges = item => changesOf(item).filter(change => !INTERNAL.has(change.field)
  && !same(change.before, change.after) && !(Array.isArray(change.after) && !change.after.length && !change.before?.length));

function changedNames(item) {
  const p = item.preview || {}, rows = visibleChanges(item);
  const main = rows.filter(row => ['question_text', 'answer_text', 'cause', 'content'].includes(row.field));
  const names = [...new Set((main.length ? main : rows).map(fieldLabel))];
  if (names.length) return names.slice(0, 3).join('、') + (names.length > 3 ? '等内容' : '');
  return p.diagrams?.length || p.image_edits?.length ? '配图' : '这道题';
}
const count = item => item.preview?.items?.length || 0;

const SPECS = {
  commit_draft: () => ['这道题录对了吗？', '题目进入题库。', '入库'],
  propose_question_update: item => [`要这样改${changedNames(item)}吗？`, '只改上面标出的内容，其余不变。'],
  update_question_section: item => [`要这样改${changedNames(item)}吗？`, '只改上面标出的内容，其余不变。'],
  set_knowledge_points: () => ['要这样改知识点吗？', '只改知识点，题目和答案不变。'],
  set_question_labels: item => [`要改这 ${count(item)} 道题的标记吗？`, '只改标记，题目和答案不变。'],
  propose_label_plan: item => ['要这样整理标记吗？', `共 ${item.preview?.counts?.changed ?? count(item)} 道题的标记会改变，题目和答案不变。`, '同意整理'],
  move_question: () => ['要移动这道题吗？', '题目换到新分类，内容和练习记录保留。'],
  suspend_question: () => ['要停用这道题吗？', '这道题不再进入复习和统计。题目和记录都保留，可以恢复。'],
  resume_question: () => ['要恢复这道题吗？', '这道题重新进入复习和统计。'],
  create_review_session: item => [`要用这 ${count(item)} 道题建复习计划吗？`, '生成一份正式复习计划。'],
  record_feedback: item => [`这 ${count(item)} 道题的对错记对了吗？`, '写入练习记录，并更新下次复习时间。', '同意记录'],
  create_category: () => ['要新建这个分类吗？', '新建后不能自动撤销。'],
  create_problem: () => ['要新建这个问题吗？', '问题加入问题工作台，复习安排不变。'],
  update_problem: () => ['要这样改这个问题吗？', '只改上面标出的内容，复习安排不变。'],
  link_problem_questions: () => ['要把这些题关联到这个问题吗？', '只增加关联，题目和复习安排不变。'],
  unlink_problem_questions: () => ['要把这些题从这个问题移出吗？', '只解除关联，题目和复习安排不变。'],
  add_reflection_entry: () => ['要记下这条错因吗？', '这道题多一条错因记录，复习安排不变。', '同意记录'],
  revise_reflection_entry: () => ['要这样改这条错因吗？', '更新这条错因，复习安排不变。', '同意修改'],
  add_problem_asset: () => ['要保存这个附件吗？', '附件存入问题工作台。'],
  create_question_workflow(item) {
    const p = item.preview || {};
    const also = [p.reflection && '记下错因', p.problem && (p.problem.kind === 'existing' ? '关联问题' : '新建问题')].filter(Boolean);
    return [also.length ? `要录入这道题，并${also.join('、')}吗？` : '这道题录对了吗？',
      also.length ? `题目进入题库，再${also.join('、')}。` : '题目进入题库。', item.result?.status === 'partially_applied' ? '继续执行' : '同意录入'];
  },
};

export function focusSpec(item) {
  const [title, after, yes] = (Object.hasOwn(SPECS, item.tool) ? SPECS[item.tool](item) : [`要${item.label || '执行这项操作'}吗？`, item.preview?.message || '']);
  const p = item.preview || {}, reason = p.reason || item.payload?.reason || item.actor?.reason;
  return { title, after, yes: yes || approvalLabel(item),
    why: p.user_statement ? `你说：“${p.user_statement}”` : reason ? `理由：${reason}` : '' };
}

/** 请求涉及的题目：详情需要显示题干，不让用户凭题号判断。 */
export function questionTargets(item) {
  const p = item?.preview || {}, args = item?.payload || {};
  if (['commit_draft', 'create_question_workflow'].includes(item?.tool)) return [];
  const rows = [];
  const add = (uid, question_id) => { if ((uid || question_id) && !rows.some(row => question_id ? row.question_id === question_id : row.uid === uid)) rows.push({ uid: uid || '', question_id: question_id || '' }); };
  if (p.items?.length) p.items.forEach(row => add(row.uid, row.question_id));
  else if (args.question_ids?.length) args.question_ids.forEach(id => add('', id));
  else add(p.uid || args.uid, args.question_id || p.question_id || p.target_question_id);
  return rows;
}
export const targetKey = row => row.question_id || row.uid;
