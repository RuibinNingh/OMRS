import { isLabelPlan, labelPlanValues } from './label-plan-state.js';
/** 审核列表与人工修订的纯投影；读取工具不由前端名称猜测。 */
export const STATUS_LABELS = Object.freeze({ pending_confirmation: '待审核', pending: '待审核',
  review: '待审核', cropping: '待框选', applying: '执行中', running: '执行中',
  applied: '已执行', success: '已执行', done: '已入库', rejected: '已拒绝', discarded: '已丢弃',
  expired: '已过期', conflict: '有冲突', failure: '失败', failed: '失败', interrupted: '已中断',
  invalidated: '已失效', approved: '已批准，等待执行', cancelled: '已中止', partial: '部分成功', recorded: '已记录', unchanged: '无实际变更' });
export const reviewStatus = item => STATUS_LABELS[item?.status] || item?.status || '未知状态';
export const sourceLabel = item => ({ mcp: 'MCP', agent: 'AI 助手', entry: '自动录入', legacy: '旧草稿' })[item?.source || item?.source_channel] || '来源未确认';
export const isPending = item => item?.kind === 'operation' && !item.history_readonly && ['pending_confirmation', 'pending'].includes(item.status);
export const itemLabel = item => item?.label || (item?.kind === 'draft' ? '新题草稿' : item?.tool) || 'AI 写操作';
export const itemSummary = item => item?.summary || item?.preview?.summary || '';
export const changesOf = item => Array.isArray(item?.preview?.changes) ? item.preview.changes
  : item?.preview && Object.hasOwn(item.preview, 'before') && Object.hasOwn(item.preview, 'after')
    ? [{ field: item.tool === 'set_knowledge_points' ? 'points' : 'content', label: item.preview.section || '知识点',
      before: item.preview.before, after: item.preview.after, kind: Array.isArray(item.preview.after) ? 'list' : 'text' }] : [];

/** 新附件在批准后才可按文件名读取。正文只标注位置，预览区显示已核对的图，不改待提交原文。 */
export function previewValue(item, value, compact = false) {
  const p = item?.preview;
  if (typeof value !== 'string' || !value.includes('![[') || !p) return value;
  const text = value.replace(/!\[\[([^\]|]+)(?:\|\d+)?\]\]/g, (token, name) => {
    const diagram = p.diagrams?.find(row => row.sha256 && name === `${item.payload?.question_id}-svg-${row.sha256}.svg`);
    const image = p.image_edits?.find(row => row.after_src && row.name === name && row.name !== row.target);
    if (!diagram && !image) return token;
    return compact ? '' : diagram ? '〔配图见预览〕' : '〔改图见预览〕';
  }).trim();
  // 纯图段落保留提示，不能把新增图片概括为清空正文。
  return compact && !text && value.trim() ? previewValue(item, value) : text;
}
export const FIELD_LABELS = Object.freeze({ question: '题目', answer: '答案解析', cause: '错因', note: '补充备注',
  question_text: '题目', answer_text: '答案解析', content: '修改内容', knowledge_points: '知识点', points: '知识点',
  labels: '人工标记', subject: '科目', category: '分类', difficulty: '难度', title: '标题', reason: '原因',
  problem_title: '问题标题', problem_description_md: '问题描述', reflection_content_md: '错因记录',
  reflection_occurred_at: '发生日期',
  id: '目标编号', question_id: '关联题目', expected_revision: '目标版本', description_md: '问题描述',
  content_md: '错因内容', status: '问题状态', question_ids: '关联题目', problem_ids: '关联问题',
  occurred_at: '发生日期', recurrence_of: '再次发生于', withdrawn: '撤回此记录' });
export function editableValues(item) {
  if (isLabelPlan(item)) return labelPlanValues(item);
  const fields = Array.isArray(item?.editable_fields) ? item.editable_fields : [];
  const payload = item?.payload?.patch || item?.payload?.arguments || item?.payload?.args || item?.payload || {};
  return Object.fromEntries(fields.filter(field => field !== 'refresh_draft')
    .map(field => [field, payload[field] ?? changesOf(item).find(row => row.field === field)?.after ?? ''])
    .filter(([, value]) => value == null || typeof value !== 'object' || Array.isArray(value) && value.every(v => typeof v !== 'object')));
}
export function editInput(value) { return Array.isArray(value) ? value.join('，') : String(value ?? ''); }
export function editedValue(original, input, kind) {
  if (typeof original === 'boolean') return input === true;
  if (Array.isArray(original) || kind === 'list') return String(input).split(/[,，\n]/).map(text => text.trim()).filter(Boolean);
  if (typeof original === 'number' || kind === 'number') return input === '' ? '' : Number(input);
  return String(input);
}
export function changedPatch(original, edited) {
  return Object.fromEntries(Object.entries(edited).filter(([key, value]) => JSON.stringify(value) !== JSON.stringify(original[key])));
}
export function mergePage(existing, incoming) {
  return [...new Map([...existing, ...incoming].map(item => [`${item.kind}:${item.id}`, item])).values()];
}
