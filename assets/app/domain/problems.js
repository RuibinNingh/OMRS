/** 问题领域接口；幂等编号由草稿保存并用于失败重试。 */
import { get, post } from '../core/api.js';
export { requestId } from '../core/request-id.js';
import { requestId } from '../core/request-id.js';
import { problemMarkdown } from './problem-markdown.js';
export const statuses = { analyzing: '待分析', working: '处理中', verifying: '待验证', resolved: '已解决', parked: '搁置' };
export async function read(path) {
  const res = await get(path);
  if (!res.ok) throw new Error(res.error?.message || '读取失败');
  return res.data;
}
export async function write(action, data) {
  const res = await post('/api/problems/write', { action, data });
  if (!res.ok) throw new Error(res.error?.message || '保存失败');
  return res.data;
}
export const markdown = problemMarkdown;
export async function upload(file) {
  if (file.size > 8 * 1024 * 1024) throw new Error('附件超过8MiB');
  const data = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(',')[1]);
    reader.onerror = () => reject(new Error('附件读取失败'));
    reader.readAsDataURL(file);
  });
  return (await write('add_problem_asset', { data_base64: data, request_id: requestId() })).asset;
}
/** 图谱颜色档位：已解决／搁置优先显示为已结束，其次关联题全部击杀为疑似解决，其余按服务端重要程度。 */
export const tones = { high: '重要', medium: '关注', low: '一般', suspect: '疑似解决', quiet: '已结束' };
export function tone(p) {
  if (p.status === 'resolved' || p.status === 'parked') return 'quiet';
  if (p.progress?.suspected_resolved) return 'suspect';
  return tones[p.progress?.importance] ? p.progress.importance : 'low';
}
/** 重要程度文案：服务端按近 90 天作答算出 0–100 分；疑似解决、已解决、搁置时没有分数。 */
export function importanceText(p) {
  const g = p.progress;
  return g && g.score != null && tones[g.importance] ? `${tones[g.importance]} · ${g.score}分` : '';
}
/** 进度文案：计入题只含未归档、未停用的关联题。 */
export function progressText(p) {
  const g = p.progress;
  if (!g) return '';
  if (!g.total) return (p.question_count ?? p.questions?.length ?? 0) ? '题目均不可用' : '未关联题目';
  return g.suspected_resolved ? `疑似解决 · ${g.killed}/${g.total}` : `击杀 ${g.killed}/${g.total}`;
}
