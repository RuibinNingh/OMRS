/** 审核语义：按服务端工具和领域快照说明动作、影响与批量边界。 */
import { isPending, itemLabel } from './state.js';
import { editValue, commitProblem } from './drafts-state.js';

const ACTIONS = {
  commit_draft: '同意入库', propose_question_update: '同意修改', update_question_section: '同意修改正文',
  set_question_labels: '同意修改标记', set_knowledge_points: '同意修改知识点',
  move_question: '同意移动', suspend_question: '同意停用', resume_question: '同意恢复',
  create_review_session: '同意创建计划', record_feedback: '同意记录反馈',
  propose_label_plan: '同意此方案', create_category: '同意创建分类',
  create_problem: '同意创建问题', update_problem: '同意修改问题',
  link_problem_questions: '同意关联', unlink_problem_questions: '同意解除关联',
  add_reflection_entry: '同意追加错因', revise_reflection_entry: '同意修订错因',
  add_problem_asset: '同意保存附件', delete_board: '同意删除展示板',
  delete_board_folder: '同意删除文件夹', remove_board_items: '同意移出题目',
  create_question_workflow: '同意录入题目并处理问题关联',
};
export const approvalLabel = item => {
  if (item?.kind === 'draft') return '同意入库';
  if (item?.tool === 'create_question_workflow') {
    if (item.result?.status === 'partially_applied') return '继续执行';
    if (!item.preview?.problem) return '同意录入题目';
  }
  return ACTIONS[item?.tool] || '同意执行';
};
export function reviewGuide(item) {
  if (item.tool === 'create_question_workflow') return '同时核对题目草稿和问题提案。批准后先入库题目，再建立问题关系。';
  if (item.kind === 'draft' || item.tool === 'commit_draft') return '核对题目、答案、来源图与分类；格式完整后入库。';
  const tool = item.tool;
  if (tool === 'propose_label_plan') return '核对标记定义、逐题归类与排除项；整份方案作为一项提交。';
  if (tool === 'record_feedback') return '核对用户原话、逐题判定及学习状态变化。';
  if (tool === 'create_review_session') return '核对入选题目、来源与数量，同意后创建正式复习计划。';
  if (tool === 'add_reflection_entry' || tool === 'revise_reflection_entry') return '核对发生日期、错因原文与关联题目；同意写入仍保留 AI 来源。';
  if (item.type === 'problem') return '核对问题内容、业务状态、题目关联与附件；AI 假设不会自动变成用户确认。';
  if (tool === 'set_question_labels') return '核对添加、移除及保留的标记。';
  if (tool === 'set_knowledge_points') return '核对知识点的前后值。';
  if (tool === 'move_question') return '核对当前位置、目标分类与移动原因。';
  if (tool === 'suspend_question' || tool === 'resume_question') return '核对题目状态、理由及是否参与后续复习推荐。';
  if (item.type === 'board') return '核对展示板、板内引用与纸面记录的实际影响。';
  if (tool === 'create_category') return '核对科目与完整分类路径。';
  return item.type === 'question' ? '核对修改前后正文与配图；未修改字段保持。' : '核对实际结果和关联内容。';
}
export function destructive(item) {
  // MCP 的普通展示板写自动执行；进入待审队列的展示板写需明确核对删除／重置后果。
  return isPending(item) && item.type === 'board';
}
export function batchUnavailable(item, full = false) {
  if (item.kind === 'draft') {
    if (!['review', 'cropping'].includes(item.status)) return '草稿已经处理';
    if (item.status !== 'review') return '待完成框选与格式检查';
    if (full) {
      if (!item.draft) return '草稿详情不完整';
      if ((item.draft.jobs || []).some(job => ['queued', 'running'].includes(job.status))) return '草稿后台任务尚未完成';
      return commitProblem(editValue(item.draft));
    }
    return '';
  }
  if (item.tool === 'create_question_workflow') return '请打开联合录入详情核对各步骤';
  return isPending(item) ? '' : '操作已处理或为只读记录';
}
export function impactSummary(item) {
  const p = item.preview || {}, d = item.draft || {};
  if (item.kind === 'draft') return `新增正式题目 · ${[d.subject, d.category].filter(Boolean).join(' / ')}`;
  if (item.tool === 'propose_label_plan') return `${p.counts?.definitions ?? '—'} 项定义操作 · ${p.counts?.changed ?? '—'} 道题变更`;
  if (p.items?.length) return `${itemLabel(item)} · 涉及 ${p.items.length} 道题`;
  return item.summary || p.summary || [p.uid, p.subject, p.category].filter(Boolean).join(' / ') || itemLabel(item);
}
export function targetKeys(item) {
  const p = item.payload || {}, args = p.arguments || p.args || p, preview = item.preview || {};
  if (item.kind === 'draft') return [`draft:${item.id}`];
  const keys = [];
  for (const data of [args, preview]) {
    for (const name of ['question_id', 'draft_id', 'board_id', 'problem_id', 'session_id']) {
      if (data[name]) keys.push(`${name}:${data[name]}`);
    }
    if (data.uid) keys.push(`uid:${data.uid}`);
    for (const row of data.items || []) {
      if (row.question_id) keys.push(`question_id:${row.question_id}`);
      if (row.uid) keys.push(`uid:${row.uid}`);
    }
  }
  if (args.draft_id) keys.push(`draft:${args.draft_id}`);
  if (item.type === 'problem' && args.id) keys.push(`problem:${args.id}`);
  if (item.tool === 'propose_label_plan') keys.push('label-definitions');
  return [...new Set(keys)];
}
