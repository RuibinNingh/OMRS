/** 操作记录详情：只读内容、结果与追溯信息；待审核画面见 focus-view.js。 */
import { html } from '../../core/html.js';
import { button } from '../../ui/button.js';
import { status } from '../../ui/status.js';
import { itemLabel, itemSummary, sourceLabel, reviewStatus, isPending, changesOf, FIELD_LABELS, editInput } from './state.js';
import { draftSnapshot, relatedPreview } from './preview-view.js';
import { labelPlanView } from './label-plan-view.js';
import { isLabelPlan } from './label-plan-state.js';
import { resultView } from './result-view.js';
import { operationChanges, readable } from './change-view.js';
export { operationChanges } from './change-view.js';
import { impactSummary } from './operation-meta.js';
import { statuses as problemStatuses } from '../../domain/problems.js';

export function impactView(preview) {
  const impact = preview?.impact || preview || {};
  return html`${(impact.reasons || []).length ? html`<p>${impact.reasons.join('、')}</p>` : ''}
    ${(impact.boards || []).map(board => html`<p>${board.name}：${board.deleted ? '删除展示板' : `${board.items_before} → ${board.items_after} 道题`}${board.paper_reset ? '；清除纸面记录' : ''}</p>`)}
    ${impact.folder ? html`<p>文件夹「${impact.folder.name}」：${impact.keep_boards ? '保留展示板，移到未归档' : '同时删除展示板'}</p>` : ''}`;
}
export function actionChoices(s) {
  const actions = s.item.preview?.post_actions || {};
  const options = {
    labels: actions.labels?.length ? '添加标记 · ' + actions.labels.join('、') : '',
    review: actions.review ? '创建复习计划' : '',
  };
  const entries = Object.entries(options).filter(([, label]) => label);
  const archived = actions.board && s.item.payload?.include_board && !s.item.result?.post_actions?.board;
  return entries.length || archived ? html`<section class="arv-related"><h3>入库后整理</h3>${archived ? html`<p class="arv-muted">展示板已归档，提交后会跳过此项。</p>` : ''}${entries.map(([name, label]) => {
    const field = 'include_' + name;
    return html`<label class="arv-label-check"><input type="checkbox" data-change="ai-review.workflowAction" data-arg="${field}"${s.edited[field] ? html` checked` : ''}${s.busy || s.item.result?.applied_steps?.length ? html` disabled` : ''}>${label}</label>`;
  })}</section>` : '';
}
export function editForm(s) {
  return html`<section class="arv-edit" aria-label="人工修订提案">
    ${Object.entries(s.edited).filter(([field]) => !field.startsWith('include_') && !changesOf(s.item).some(row => row.field === field)).map(([field, value]) => {
      const change = null;
      const label = change?.label || FIELD_LABELS[field] || field;
      const numeric = typeof value === 'number' || change?.kind === 'number';
      return html`<label class="arv-field">${label}${field === 'status' && s.item.preview?.problem_action
        ? html`<select class="ui-select" data-change="ai-review.editField" data-arg="${field}"${s.busy ? html` disabled` : ''}>${Object.entries(problemStatuses).map(([key, name]) => html`<option value="${key}"${value === key ? html` selected` : ''}>${name}</option>`)}</select>` : numeric
        ? html`<input class="ui-input" type="number" value="${value}" data-input="ai-review.editField" data-arg="${field}"${s.busy ? html` disabled` : ''}>`
        : html`<textarea class="ui-textarea" rows="${Array.isArray(value) ? 2 : 5}" data-input="ai-review.editField" data-arg="${field}"${s.busy ? html` disabled` : ''}>${editInput(value)}</textarea>`}
        ${Array.isArray(value) ? html`<small class="arv-muted">用逗号或换行分隔。</small>` : ''}</label>`;
    })}</section>`;
}
/** 编号、版本和身份只在需要追查时展开。 */
export function traceView(s) {
  const item = s.item, reviewer = item.decision?.actor || {};
  return html`<details class="arv-context arv-trace"${s.traceOpen ? html` open` : ''}><summary>来源、版本与审核记录 · 第 ${item.revision} 版</summary><dl class="arv-facts"><div><dt>操作编号</dt><dd>${item.id}</dd></div><div><dt>提案版本</dt><dd>第 ${item.revision} 版</dd></div><div><dt>提交时间</dt><dd>${time(item.created_at)}</dd></div><div><dt>来源</dt><dd>${item.actor?.name || item.actor?.key_name || sourceLabel(item)}</dd></div>
      ${item.actor?.key_id || item.key_id ? html`<div><dt>MCP 密钥编号</dt><dd>${item.actor?.key_id || item.key_id}</dd></div>` : ''}
      ${item.actor?.request_id ? html`<div><dt>来源请求</dt><dd>${item.actor.request_id}</dd></div>` : ''}
      ${item.actor?.run_id ? html`<div><dt>来源运行</dt><dd>${item.actor.run_id}</dd></div>` : ''}
      ${item.actor?.tool_call_id || item.actor?.runtime_seq ? html`<div><dt>来源调用</dt><dd>${item.actor.tool_call_id || item.actor.runtime_seq}</dd></div>` : ''}
      ${item.permission?.mode ? html`<div><dt>权限模式</dt><dd>${({ manual: '手动模式', hold: '滞留模式', danger: '危险模式' })[item.permission.mode]}</dd></div>` : ''}
      ${item.permission?.channel === 'center' ? html`<div><dt>送审原因</dt><dd>${({ hold: '滞留模式直接送审', manual: '手动送审', timeout: '10 分钟未处理', mode_change: '切换滞留模式', restart: '服务重启后保留' })[item.permission.reason] || '已移交审核中心'} · 长期待审</dd></div>` : ''}
      ${reviewer.kind || reviewer.access ? html`<div><dt>审核身份</dt><dd>${reviewer.kind === 'permission_mode' ? '危险模式 · 自动同意' : reviewer.kind === 'web' ? 'Web' : reviewer.kind || ''}${reviewer.access ? ` · ${({ direct: '本机访问', session: '登录会话' })[reviewer.access] || reviewer.access}` : ''}</dd></div>` : ''}
      ${reviewer.selected_by ? html`<div><dt>模式设置来源</dt><dd>${reviewer.selected_by.access === 'session' ? '登录会话' : '本机访问'}${reviewer.selected_by.client_ip ? ` · ${reviewer.selected_by.client_ip}` : ''}</dd></div>` : ''}
      ${reviewer.client_ip ? html`<div><dt>审核来源 IP</dt><dd>${reviewer.client_ip}</dd></div>` : ''}
      ${item.expires_at ? html`<div><dt>有效期至</dt><dd>${time(item.expires_at)}</dd></div>` : ''}<div><dt>操作范围</dt><dd>${impactSummary(item)}</dd></div></dl></details>
    ${item.revision > 1 && isPending(item) ? html`<p class="arv-muted">内容已人工修改过，上面显示的是当前版本。</p>` : ''}
    ${item.original_payload && item.revision > 1 ? html`<details class="arv-context"><summary>查看原始提案</summary><pre>${JSON.stringify(item.original_payload, null, 2)}</pre></details>` : ''}`;
}

/** 已处理或历史记录：只读显示内容、审核结果与回执。 */
export function operationView(s) {
  const item = s.item, preview = item.preview || {}, changes = changesOf(item), summary = itemSummary(item);
  return html`<article class="arv-operation" data-key="operation-${item.id}">
    <header class="arv-detail-head"><div><p class="arv-muted">${sourceLabel(item)} · ${reviewStatus(item)}</p><h2>${preview.title || itemLabel(item)}</h2></div></header>
    ${summary && summary !== preview.title && summary !== itemLabel(item) ? html`<p class="arv-why">${summary}</p>` : ''}
    ${item.permission?.automatic ? status({ tone: 'warning', text: '危险模式 · 自动同意；实际执行结果以下方状态和回执为准。' }) : ''}
    ${item.history_incomplete ? status({ tone: 'warning', text: '历史信息不完整；只显示可以验证的记录。' }) : ''}
    ${item.decision ? html`<p class="arv-muted">${item.decision.decision === 'approve' ? '已批准' : '已拒绝'} · ${time(typeof item.decision.decided_at === 'number' ? item.decision.decided_at * 1000 : item.decision.decided_at)}</p>` : ''}
    ${s.error ? status({ tone: 'danger', text: s.error }) : ''}${s.detailError || s.error?.startsWith('详情刷新失败') ? button({ label: '重试详情', action: 'ai-review.retry', disabled: s.busy }) : ''}${s.note ? status({ tone: 'success', text: s.note }) : ''}
    ${item.error_code && item.result?.status !== 'partially_applied' ? status({ tone: 'danger', text: `未应用：${item.error_code === 'feature_archived' ? '展示板功能已归档' : item.error_code}` }) : ''}
    ${isLabelPlan(item) ? html`${labelPlanView(s)}<p class="arv-muted">本批提交 ${item.commits?.length || 0} 条原生事实，原历史保留。</p>`
      : html`${resultView(item)}${item.tool === 'commit_draft' ? draftSnapshot(preview) : ''}${relatedPreview(item)}${changes.length ? operationChanges(item) : impactView(preview)}`}
    ${preview.question || preview.answer ? html`<details class="ui-disclosure arv-context"><summary>对照完整题目与答案</summary><h3>题目</h3>${readable(preview.question)}<h3>答案解析</h3>${readable(preview.answer)}</details>` : ''}
    <p class="arv-muted" role="status">当前状态：${reviewStatus(item)}。${['approved', 'applying', 'running'].includes(item.status) ? '等待实际执行结果。' : '详情只读。'}</p>${traceView(s)}
  </article>`;
}
const time = value => value && Number.isFinite(new Date(value).getTime()) ? new Date(value).toLocaleString('zh-CN') : '—';
export const extraFields = s => Object.keys(s.original || {}).some(field => !field.startsWith('include_') && !changesOf(s.item).some(row => row.field === field)) && !isLabelPlan(s.item);
