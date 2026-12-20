/** 日常勾选、冻结的只读核对与逐项回执。确认前不发送任何业务写入。 */
import { html } from '../../core/html.js';
import { button } from '../../ui/button.js';
import { sourceLabel } from './state.js';
import { batchBusy } from './batch.js';
import { batchPreview } from './proof-view.js';
import { actionTitle, digest, previewText } from './mosaic-summary.js';

export function batchToolbar(s) {
  if (s.embedded || s.view !== 'pending' || !s.batch?.selected.length) return '';
  const count = s.batch.selected.length;
  return html`<section class="arv-bulk" aria-label="批量审核"><div class="arv-bulk-actions">
    <span role="status">已选 ${count} 项</span>
    ${button({ label: '清空选择', action: 'ai-review.batchClear', variant: 'ghost', size: 'sm' })}
    ${button({ label: `核对所选 ${count} 项`, action: 'ai-review.batchPrepare', variant: 'primary', disabled: s.busy })}
  </div></section>`;
}

const pad = n => String(n).padStart(2, '0');
function summary(info, title) {
  if (!info) return '';
  const name = info.question || info.title;
  const parts = [info.meta, name !== title && name, info.count || (info.changes && info.detail)];
  return previewText([...new Set(parts.filter(Boolean))].join(' · '));
}
function proof(b, { selected, item, error, dangerous }, i) {
  const info = item && digest(item), title = item ? actionTitle(item) : selected.label;
  const expanded = b.expanded.includes(selected.id);
  const detail = expanded ? info?.meta || info?.count || '' : summary(info, title);
  return html`<details class="arv-batch-entry" data-key="batch-${selected.id}" data-batch-entry="${selected.id}"${expanded ? html` open` : ''}>
    <summary><span class="arv-proof-heading"><small>${pad(i + 1)}</small><strong>${title}</strong>
      <small>${detail}</small><small>第 ${selected.revision} 版</small></span>
      ${error ? html`<span class="arv-bulk-error">本批不执行 · ${error}</span>` : dangerous ? html`<span class="arv-effect">${item.tool === 'suspend_question' ? '停止复习推荐' : '涉及删除、清空或重置'}</span>` : ''}</summary>
    ${expanded ? html`<div class="arv-proof-content" data-hash="${selected.id}:${b.labelPages.get(selected.id) || 0}">${item && item.revision !== selected.revision ? html`<p class="arv-bulk-error">以下为最新的第 ${item.revision} 版，请返回重新选择。</p>` : ''}
      ${item ? batchPreview(item, b) : ''}
      <div class="arv-proof-link"><small>${item ? sourceLabel(item) : ''}</small>
        ${button({ label: '单独审核', action: 'ai-review.batchSingle', arg: selected.id, variant: 'ghost', iconRight: 'external', size: 'sm' })}</div>
    </div>` : ''}</details>`;
}

function confirmBatch(b) {
  const ready = b.entries.filter(row => !row.error);
  const suspended = ready.filter(row => row.item.tool === 'suspend_question').length;
  const boards = ready.filter(row => row.dangerous && row.item.type === 'board').length;
  const risk = [suspended && `停用 ${suspended} 道题后将停止复习推荐`, boards && `${boards} 项展示板操作涉及删除、清空或纸面记录重置`].filter(Boolean).join('，');
  const skipped = b.entries.length - ready.length;
  return html`<section class="arv-mosaic" data-key="batch-confirm" aria-label="批量同意确认">
    <header class="arv-batch-top"><h2>核对所选 ${b.entries.length} 项</h2>
      ${skipped ? html`<span class="arv-bulk-error">${skipped} 项需处理</span>` : ''}
      ${button({ label: '修改选择', icon: 'chevron-left', variant: 'ghost', action: 'ai-review.batchCancel' })}</header>
    <div class="arv-mosaic-scroll"><div class="arv-proof-grid">${b.entries.map((row, i) => proof(b, row, i))}</div></div>
    <footer class="arv-batch-footer">${risk ? html`<label class="arv-bulk-check arv-batch-danger"><input type="checkbox" data-change="ai-review.batchAcknowledge"${b.acknowledged ? html` checked` : ''}>我已了解，${risk}。</label>`
      : html`<span class="arv-muted">按勾选顺序执行${skipped ? `，跳过 ${skipped} 项` : ''}</span>`}
      ${button({ label: `确认同意 ${ready.length} 项`, variant: 'primary', action: 'ai-review.batchRun', disabled: !ready.length || !!risk && !b.acknowledged })}</footer>
    </section>`;
}

export function batchPanel(s) {
  const b = s.batch;
  if (batchBusy(b)) return html`<section class="arv-mosaic" data-key="batch-busy" role="status">
    <header class="arv-batch-top"><h2>${b.stage === 'running' ? '正在逐项执行' : b.stage === 'selecting' ? '正在读取筛选结果' : '正在核对所选版本'}</h2></header>
    <p class="arv-muted">${b.stage === 'selecting' ? '读取完成前会保留原选择。' : `${b.progress} / ${b.stage === 'running' ? b.entries.length : b.selected.length} 项`}</p></section>`;
  if (b.stage === 'confirm') return confirmBatch(b);
  const done = b.results.filter(row => row.completed).length, pending = b.results.filter(row => row.waiting).length;
  const todo = b.results.length - done - pending;
  return html`<section class="arv-mosaic" data-key="batch-results" aria-label="批量执行结果">
    <header class="arv-batch-top"><h2 role="status">已完成 ${done} 项${pending ? ` · ${pending} 项等待执行` : ''}${todo ? ` · ${todo} 项需处理` : ''}</h2>
      ${button({ label: '查看操作记录', action: 'ai-review.view', arg: 'records', variant: 'ghost' })}</header>
    <div class="arv-mosaic-scroll"><div class="arv-results">${b.results.map((row, index) => {
      const item = b.entries[index]?.item;
      const info = item && digest(item);
      return html`<div class="arv-batch-result" data-key="result-${row.id}"><small>${pad(index + 1)}</small>
        <div><strong>${item ? actionTitle(item) : row.label}</strong> ${info?.title && info.title !== actionTitle(item) ? info.title : info?.meta || ''}
          <p data-tone="${row.completed ? 'good' : row.waiting ? '' : 'bad'}">${row.message}</p></div>
        ${button({ label: row.completed || row.waiting ? '查看结果' : '重新核对', action: 'ai-review.batchSingle', arg: row.id, variant: 'ghost', iconRight: 'chevron-right', size: 'sm' })}</div>`;
    })}</div></div>
    <footer class="arv-batch-footer"><span class="arv-muted">${todo ? '需处理的项目已保留选择' : pending ? '等待中的项目将自动刷新' : '本批已处理完毕'}</span>
      ${button({ label: '返回批量审核', variant: 'primary', action: 'ai-review.batchCancel' })}</footer></section>`;
}
