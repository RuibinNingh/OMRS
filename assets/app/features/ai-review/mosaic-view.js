/** 批量工作台：整块选取，右上角放大，清单和大图复用同一组选择。 */
import { html } from '../../core/html.js';
import { button } from '../../ui/button.js';
import { icon } from '../../ui/icon.js';
import { empty } from '../../ui/empty.js';
import { itemSummary, sourceLabel } from './state.js';
import { batchUnavailable, destructive } from './operation-meta.js';
import { batchPreview } from './proof-view.js';
import { actionTitle, digest, digestBody, previewText } from './mosaic-summary.js';
import { cachedDetail, mosaicLayout, mosaicRows, pageSize } from './mosaic.js';

const smallButton = options => button({ variant: 'ghost', size: 'sm', ...options });
const time = value => value && Number.isFinite(Date.parse(value)) ? new Date(value).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' }) : '';
const selected = (b, item) => b.selected.find(row => row.id === item.id);
const stale = (b, row) => selected(b, row) && selected(b, row).revision !== row.revision;
const lockText = row => row.status === 'cropping' ? '去框选' : '单独审核';
const single = row => smallButton({ label: lockText(row), action: 'ai-review.batchSingle', arg: row.id, iconRight: 'arrow-right' });
const retry = row => smallButton({ label: '重试', action: 'ai-review.batchRetry', arg: row.id, icon: 'refresh' });
function checkbox(b, row, label) {
  const picked = selected(b, row);
  if (batchUnavailable(row) && !picked) return html`<span class="arv-piece-lock" title="${batchUnavailable(row)}">${icon('lock')}</span>`;
  return html`<input type="checkbox" data-change="ai-review.batchToggle" data-arg="${row.id}" aria-label="选择${label}"${picked ? html` checked` : ''}>`;
}
function piece(b, row, pos) {
  const slot = cachedDetail(b, row), info = slot?.item && digest(slot.item);
  const locked = !!batchUnavailable(row), outdated = stale(b, row);
  const type = actionTitle(row), title = info?.title || itemSummary(row) || type;
  const label = `${type} · ${title}`, list = b.mode === 'list';
  const note = outdated ? '已更新，请取消后重选' : slot?.error || (destructive(row) ? '需核对删除或重置后果' : '');
  return html`<article class="arv-piece" data-key="piece-${row.id}" data-selected="${String(!!selected(b, row))}"
    data-brief="${String(!!info?.draft && !info.figure)}" data-figure="${String(!!info?.figure)}"
    data-span="${pos.span}" data-tall="${String(pos.tall)}" data-wide="${String(pos.wide)}"
    data-locked="${String(locked)}" data-ready="${String(!!info)}">
    <label class="arv-piece-pick">${checkbox(b, row, label)}<span>${type}</span></label>
    ${list ? html`<strong class="arv-list-title">${previewText(title)}</strong>
      <span class="arv-list-note">${[info?.meta, info?.detail || info?.effect || info?.count].filter(Boolean).join(' · ')}</span>
      <small>${time(row.created_at)}</small>`
      : html`<span class="arv-piece-meta">${info?.meta || (row.status === 'cropping' ? '待框选' : '')}</span>
        <div class="arv-piece-main">${info ? digestBody(info) : html`<strong>${title}</strong>${slot?.error ? '' : html`<span class="arv-muted">读取中…</span>`}`}</div>`}
    ${note ? html`<span class="arv-piece-alert">${note}${slot?.error ? retry(row) : ''}</span>` : ''}
    ${locked ? html`<span class="arv-piece-single">${single(row)}</span>` : ''}
    <div class="arv-piece-open">${smallButton({ label: `查看${label}`, title: '放大查看', icon: list ? 'chevron-right' : 'external',
      iconOnly: true, action: 'ai-review.batchFocus', arg: row.id })}</div>
  </article>`;
}

function rail(b, rows) {
  return html`<aside class="arv-zoom-rail" aria-label="本页审核项">${rows.map(row => {
    const item = cachedDetail(b, row)?.item;
    const title = item ? digest(item).title : itemSummary(row);
    return html`<div data-key="rail-${row.id}" aria-current="${String(b.focus === row.id)}">
      <label>${checkbox(b, row, `${actionTitle(row)} · ${title}`)}</label>
      <button type="button" data-action="ai-review.batchFocus" data-arg="${row.id}"><small>${actionTitle(row)}</small><span>${title}</span></button>
    </div>`;
  })}</aside>`;
}
function zoom(b, rows, row) {
  const slot = cachedDetail(b, row), item = slot?.item, at = rows.indexOf(row);
  const unavailable = batchUnavailable(row), info = item && digest(item);
  return html`<header class="arv-batch-top">
    <button class="ui-btn ui-btn--ghost arv-zoom-back" type="button" data-action="ai-review.batchFocus">${icon('chevron-left')}返回批量审核</button>
    <span class="arv-batch-sub">${sourceLabel(row)} · ${time(row.created_at)} · 第 ${row.revision} 版</span>
    <nav class="arv-zoom-steps" aria-label="切换预览">
      ${smallButton({ label: '上一项', action: 'ai-review.batchStep', arg: '-1', iconOnly: true, icon: 'chevron-left', disabled: !at })}
      <span>${at + 1} / ${rows.length}</span>
      ${smallButton({ label: '下一项', action: 'ai-review.batchStep', arg: '1', iconOnly: true, icon: 'chevron-right', disabled: at === rows.length - 1 })}
    </nav></header>
    <div class="arv-zoom"><div class="arv-zoom-body" data-key="zoom-${row.id}">
      <div class="arv-zoom-head"><label class="arv-bulk-check">${checkbox(b, row, actionTitle(row))}${unavailable || '加入本批'}</label>${single(row)}</div>
      <div class="arv-zoom-heading"><h2>${actionTitle(row)}</h2><span>${info?.meta || ''}</span></div>
      ${stale(b, row) ? html`<p class="arv-bulk-error">已勾选的版本已更新，请核对后取消并重新勾选。</p>` : ''}
      ${item ? html`<div class="arv-proof-content">${batchPreview(item, b)}</div>`
        : slot?.error ? html`<p role="alert">${slot.error} ${retry(row)}</p>` : html`<p role="status">正在读取详情…</p>`}
    </div>${rail(b, rows)}</div>`;
}

function footer(s, rows) {
  const b = s.batch, count = b.selected.length;
  const choices = rows.filter(row => !batchUnavailable(row) && !destructive(row));
  const picked = choices.filter(row => selected(b, row)).length;
  const paged = s.hasMore || s.items.length > pageSize;
  const labels = [...new Set(b.selected.map(row => row.shortLabel || row.label))];
  const types = labels.slice(0, 3).join('、') + (labels.length > 3 ? '等' : '');
  return html`<footer class="arv-batch-footer">
    <label class="arv-bulk-check"><input type="checkbox" aria-label="${paged ? '本页全选' : `全选 ${choices.length} 项`}" data-change="ai-review.batchVisible" data-partial="${String(picked > 0 && picked < choices.length)}"
      ${picked && picked === choices.length ? html` checked` : ''}${!choices.length ? html` disabled` : ''}>${paged ? html`<span>本页<span class="arv-page-all">全选</span></span>` : `全选 ${choices.length} 项`}</label>
    ${paged ? smallButton({ label: '跨页全选', action: 'ai-review.batchAll', title: '选择当前筛选的全部可处理项，跳过待框选、联合录入和删除重置类操作' }) : ''}
    ${count ? html`<span class="arv-batch-selection" role="status">已选 <strong>${count}</strong> 项${!paged && types ? html`<span> · ${types}</span>` : ''}</span>
      ${smallButton({ label: '清空选择', title: '清空选择', action: 'ai-review.batchClear', icon: 'x', iconOnly: true })}` : ''}
    ${button({ label: count ? `核对所选 ${count} 项` : '核对所选', action: 'ai-review.batchPrepare', variant: 'primary', iconRight: 'arrow-right', disabled: !count || s.busy })}
  </footer>`;
}
function topBar(s) {
  const b = s.batch, total = s.total ?? s.items.length;
  return html`<header class="arv-batch-top"><h2>批量审核</h2><span class="arv-batch-sub">${s.source || s.type || s.range ? '筛选后 ' : ''}${total} 项待审</span>
    <div class="arv-switch" role="group" aria-label="批量排版">
      ${[['grid', '拼接'], ['list', '清单']].map(([key, label]) => smallButton({ label, action: 'ai-review.batchMode', arg: key, pressed: b.mode === key, icon: key }))}</div>
    ${smallButton({ label: '退出批量', action: 'ai-review.batchHide' })}</header>`;
}
function pages(s) {
  const page = s.batch.page, count = Math.ceil((s.total ?? s.items.length) / pageSize);
  return count > 1 ? html`<nav class="arv-page-step" aria-label="批量分页">
    ${smallButton({ label: '上一页', action: 'ai-review.batchPage', arg: '-1', icon: 'chevron-left', disabled: !page || s.loadingMore })}
    <span>${page + 1} / ${count}</span>
    ${smallButton({ label: '下一页', action: 'ai-review.batchPage', arg: '1', iconRight: 'chevron-right', disabled: page + 1 >= count || s.loadingMore })}</nav>` : '';
}
export function mosaicView(s) {
  const b = s.batch, rows = mosaicRows(s), positions = mosaicLayout(rows, rows.length && cachedDetail(b, rows[0])?.item);
  const current = rows.find(row => row.id === b.focus);
  return html`<section class="arv-mosaic" data-key="batch-browser" aria-label="批量审核">
    ${s.listError || b.error ? html`<div class="arv-bulk-error" role="alert">${b.error || s.listError} ${smallButton({ label: '刷新', action: 'ai-review.refresh' })}</div>` : ''}
    ${current ? zoom(b, rows, current) : html`${topBar(s)}
      <div class="arv-mosaic-scroll" data-key="batch-${b.mode}-${b.page}">
      ${rows.length ? html`<div class="arv-tiles" data-mode="${b.mode}">${rows.map((row, i) => piece(b, row, positions[i]))}</div>`
        : s.loaded ? empty({ icon: 'check-circle', title: '没有待审核操作', hint: '退出批量后可调整筛选或查看操作记录。', bordered: true })
        : html`<p role="status">正在读取队列…</p>`}
      ${pages(s)}</div>`}
    ${rows.length || b.selected.length ? footer(s, rows) : ''}
  </section>`;
}
