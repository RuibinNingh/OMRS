/** 批量确认展示冻结的完整预览；结果逐项呈现，不把批准当作执行成功。 */
import { html } from '../../core/html.js';
import { button } from '../../ui/button.js';
import { itemLabel, changesOf } from './state.js';
import { batchBusy } from './batch.js';
import { batchUnavailable, destructive, impactSummary } from './operation-meta.js';
import { draftSnapshot, relatedPreview } from './preview-view.js';
import { operationChanges, impactView } from './operation-view.js';
import { labelPlanView } from './label-plan-view.js';

export function batchToolbar(s) {
  if (s.embedded || s.view !== 'pending' || !s.batch) return '';
  const b = s.batch, busy = batchBusy(b), count = b.selected.length;
  if (s.item?.kind === 'draft' && !b.explicit && !count && b.stage === 'idle') return '';
  const rows = s.items.filter(item => !batchUnavailable(item) && !destructive(item));
  const checked = rows.length > 0 && rows.every(item => b.selected.some(row => row.id === item.id));
  return html`<section class="arv-bulk" aria-label="批量审核"><div class="arv-bulk-actions">
    <label class="arv-bulk-check"><input type="checkbox" data-change="ai-review.batchLoaded"${checked ? html` checked` : ''}${busy || !rows.length ? html` disabled` : ''}>选择已加载项</label>
    <span role="status">${count ? `已选 ${count} 项（保留跨页选择）` : '未选择'}</span>
    ${button({ label: '清空选择', action: 'ai-review.batchClear', variant: 'ghost', disabled: busy || !count })}
    ${button({ label: count ? `批量同意（${count}）` : '批量同意', action: 'ai-review.batchPrepare', variant: 'primary', disabled: busy || !count || s.busy })}</div>
    ${s.hasMore ? button({ label: busy ? '正在读取…' : '选择当前筛选的全部可处理项', action: 'ai-review.batchAll', variant: 'ghost', disabled: busy || s.busy }) : ''}
    <p class="arv-muted">全选不包含待框选草稿及删除、清空、重置类操作；此类操作请逐项核对。</p>
    ${b.error ? html`<p class="arv-bulk-error" role="alert">${b.error}</p>` : ''}</section>`;
}
function preview(item, s) {
  if (item.kind === 'draft') return draftSnapshot({ ...item.draft, draft_id: item.id });
  if (item.tool === 'propose_label_plan') return labelPlanView({ item, edited: {}, labelPage: s.labelPage || 0 });
  return html`${item.tool === 'commit_draft' ? draftSnapshot(item.preview) : ''}${relatedPreview(item)}${changesOf(item).length ? operationChanges(item) : impactView(item.preview)}`;
}
export function batchPanel(s) {
  if (s.embedded || !s.batch) return '';
  const b = s.batch;
  if (['preparing', 'running', 'selecting'].includes(b.stage)) return html`<section class="arv-batch-panel" role="status"><h3>${b.stage === 'running' ? '正在逐项执行' : b.stage === 'selecting' ? '正在读取筛选结果' : '正在核对所选版本'}</h3><p>${b.stage === 'selecting' ? '原选择在完整读取成功前保持。' : `${b.progress} / ${b.stage === 'running' ? b.entries.length : b.selected.length} 项`}</p><p class="arv-muted">请等待本批结果；每项执行前仍会检查当前状态。</p></section>`;
  if (b.stage === 'confirm') {
    const ready = b.entries.filter(row => !row.error), dangers = ready.filter(row => row.dangerous);
    const groups = [...new Map(ready.map(({ item }) => [item.type, ready.filter(row => row.item.type === item.type).length])).entries()];
    return html`<section class="arv-batch-panel" aria-label="批量同意确认"><h3>同意 ${ready.length} 项提交？${b.entries.length > ready.length ? `另有 ${b.entries.length - ready.length} 项需处理` : ''}</h3>
      <p class="arv-muted">仅同意下方展示的版本。新提交不会加入本批，冲突项目留待重新核对。</p>
      <div class="arv-batch-groups">${groups.map(([type, count]) => html`<span>${({ draft: '新题入库', question: '题目修改', problem: '问题与错因', label_plan: '标记方案', session: '复习计划', feedback: '学习反馈', board: '展示板', category: '分类' })[type] || '写操作'} ${count} 项</span>`)}</div>
      ${b.entries.map(({ selected, item, error, dangerous }) => html`<details class="arv-batch-entry" data-key="batch-${selected.id}" data-batch-entry="${selected.id}"${b.expanded.includes(selected.id) ? html` open` : ''}><summary>${item ? itemLabel(item) : selected.label} · 第 ${selected.revision} 版${error ? ` · ${error}` : dangerous ? ' · 涉及删除或重置' : ''}</summary>
        ${item ? html`<p>${impactSummary(item)}</p>${preview(item, s)}` : ''}${error ? html`<p class="arv-bulk-error">本批不执行此项：${error}</p>` : ''}
        ${button({ label: '打开详情核对', action: 'ai-review.open', arg: selected.id, variant: 'ghost' })}</details>`)}
      ${dangers.length ? html`<label class="arv-bulk-check arv-batch-danger"><input type="checkbox" data-change="ai-review.batchAcknowledge"${b.acknowledged ? html` checked` : ''}>我已核对上述 ${dangers.length} 项展示板操作的删除、清空或纸面记录重置后果</label>` : ''}
      <div class="arv-batch-footer">${button({ label: '返回核对', action: 'ai-review.batchCancel' })}${button({ label: `确认同意 ${ready.length} 项`, variant: 'primary', action: 'ai-review.batchRun', disabled: !ready.length || dangers.length > 0 && !b.acknowledged })}</div></section>`;
  }
  if (b.stage !== 'results') return '';
  const done = b.results.filter(row => row.completed).length, pending = b.results.filter(row => row.waiting).length;
  return html`<section class="arv-batch-panel" aria-label="批量执行结果"><h3 role="status">已完成 ${done} 项${pending ? ` · ${pending} 项等待执行` : ''}${b.results.length - done - pending ? ` · ${b.results.length - done - pending} 项需处理` : ''}</h3>
    ${b.results.map(row => html`<div class="arv-batch-result" data-key="result-${row.id}"><div><strong>${row.label}</strong><p>${row.message}</p></div>${button({ label: row.completed ? '查看结果' : '重新核对', action: 'ai-review.open', arg: row.id, variant: 'ghost' })}</div>`)}
    <p class="arv-muted">未完成项保留选择，重新核对后才能再次同意；已完成项不会重复执行。</p>
    <div class="arv-batch-footer">${button({ label: '收起结果', action: 'ai-review.batchCancel' })}${button({ label: '查看操作记录', action: 'ai-review.view', arg: 'records' })}</div></section>`;
}
