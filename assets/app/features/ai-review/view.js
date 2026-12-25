/** 审核中心外框：待审核一次只放一项，全部请求收进弹层；操作记录保留列表与详情。 */
import { html, each } from '../../core/html.js';
import { button } from '../../ui/button.js';
import { icon } from '../../ui/icon.js';
import { empty } from '../../ui/empty.js';
import { status } from '../../ui/status.js';
import { isPending, itemLabel, itemSummary, reviewStatus, sourceLabel } from './state.js';
import { operationView } from './operation-view.js';
import { focusView } from './focus-view.js';
import { batchToolbar, batchPanel } from './batch-view.js';
import { mosaicView } from './mosaic-view.js';
import { actionTitle } from './mosaic-summary.js';
import { batchBusy } from './batch.js';
import { visualOrder } from './queue-groups.js';
import { entryTasksView } from './entry-view.js';
import { excerpt } from './compare-view.js';

const options = (values, current) => values.map(([value, label]) => html`<option value="${value}"${value === current ? html` selected` : ''}>${label}</option>`);

/** 弹层里每项两行：要做什么，以及是哪道题。 */
function rowText(item) {
  const title = actionTitle(item), parts = itemSummary(item).split(' / ').filter(part => part && !/^[a-z_]+$/.test(part));
  if (item.kind === 'draft') return [title, item.excerpt || itemSummary(item)];
  if (item.type === 'problem') return [title, parts.filter(part => !/^(标题|描述|状态|错因内容|关联题目|变更依据)$/.test(part)).join(' · ')];
  const target = (parts[0] || '').replace(/^修改题目\s*/, '');
  if (item.type === 'question') return [[title, target].filter(Boolean).join(' · '), parts.slice(1).join(' · ')];
  return [title, parts.filter(part => part !== title && part !== itemLabel(item)).join(' · ')];
}
function pendingRow(s, item) {
  const [title, sub] = rowText(item);
  return html`<button class="arv-row" type="button" data-key="row-${item.id}" data-action="ai-review.open" data-arg="${item.id}" data-source="${item.source || ''}" aria-current="${s.selectedId === item.id ? 'true' : 'false'}">
    <strong>${title}</strong><small>${sub ? excerpt(sub, 60) : sourceLabel(item)}${item.status === 'cropping' ? html` · <span class="arv-row-status" data-status="cropping">${reviewStatus(item)}</span>` : ''}</small></button>`;
}
const recordRow = (s, item) => html`<button class="arv-row" type="button" data-key="row-${item.id}" data-action="ai-review.open" data-arg="${item.id}" aria-current="${s.selectedId === item.id ? 'true' : 'false'}">
    <strong>${itemSummary(item) || itemLabel(item)}</strong><small>${sourceLabel(item)} · <span class="arv-row-status" data-status="${item.status}">${reviewStatus(item)}</span> · ${itemLabel(item)}</small></button>`;

const more = s => s.hasMore ? button({ label: s.loadingMore ? '加载中…' : '加载更多', action: 'ai-review.more', disabled: s.loadingMore }) : '';
const filtered = s => Boolean(s.source || s.type || s.range);

function filters(s) {
  return html`<div class="arv-filters"><select class="ui-select" aria-label="筛选来源" data-change="ai-review.source">${options([['', '全部来源'], ['mcp', 'MCP'], ['agent', 'AI 助手'], ['entry', '自动录入'], ['legacy', '旧草稿']], s.source)}</select>
      <select class="ui-select" aria-label="筛选操作类型" data-change="ai-review.type">${options([['', '全部类型'], ['draft', '新题草稿'], ['workflow', '联合录入'], ['question', '题目修改'], ['problem', '问题与错因'], ['label_plan', '标记整理'], ['session', '复习计划'], ['feedback', '学习反馈'], ['board', '展示板'], ['report', '报告'], ['category', '分类'], ['practice', '练习卡']], s.type)}</select>
      <select class="ui-select" aria-label="筛选提交时间" data-change="ai-review.range">${options([['', '全部时间'], ['1', '今天'], ['7', '最近 7 天'], ['30', '最近 30 天']], s.range)}</select>
      ${s.view === 'records' ? html`<select class="ui-select" aria-label="筛选操作状态" data-change="ai-review.status">${options([['', '全部状态'], ['applied', '已执行'], ['done', '草稿已入库'], ['discarded', '草稿已丢弃'], ['approved', '已批准，待执行'], ['partial', '部分成功'], ['unchanged', '无变更'], ['rejected', '已拒绝'], ['failed', '失败'], ['expired', '已过期'], ['conflict', '有冲突'], ['cancelled', '已中止'], ['interrupted', '已中断']], s.status)}</select>` : ''}</div>`;
}

function header(s) {
  const pending = s.view === 'pending';
  return html`<header class="arv-bar"><div class="arv-tabs" role="group" aria-label="审核视图">${[['pending', '待审核'], ['records', '操作记录']].map(([value, label]) =>
    button({ label, action: 'ai-review.view', arg: value, pressed: s.view === value, variant: 'ghost' }))}</div>
    ${!pending || s.filtersOpen || filtered(s) ? filters(s) : ''}
    <div class="arv-bar-actions">${s.batch && pending && s.items.length > 1 ? button({ label: '批量审核', variant: 'ghost', action: 'ai-review.batchShow', disabled: s.busy || batchBusy(s.batch) }) : ''}
      ${button({ label: '更多操作', icon: 'more-h', iconOnly: true, variant: 'ghost', action: 'ai-review.draftQueueMenu', disabled: s.busy })}</div></header>
    ${batchToolbar(s)}${s.listError ? status({ tone: 'danger', text: `读取队列失败：${s.listError}；保留已有结果。` }) : ''}`;
}

const SOURCES = { entry: '作业帮录入', mcp: 'MCP', agent: 'AI 助手', legacy: '旧草稿' };
function navigation(s) {
  const rows = visualOrder(s.items, s.view), at = rows.findIndex(item => item.id === s.selectedId), item = s.item;
  if (!rows.length && !item) return '';
  const source = item?.source || item?.source_channel || rows[at]?.source || item?.draft?.source_channel;
  const settled = at < 0 && item?.kind === 'operation' && !isPending(item);
  return html`<div class="arv-focus-top"><span>${SOURCES[source] || ''}</span>
    ${settled ? button({ label: rows.length ? '看下一个' : '完成', size: 'sm', action: 'ai-review.next' }) : ''}
    ${rows.length ? html`<nav class="arv-focus-nav" aria-label="切换请求">${button({ label: '上一项', icon: 'chevron-left', iconOnly: true, size: 'sm', variant: 'ghost', action: 'ai-review.step', arg: '-1', disabled: s.busy || at <= 0 })}
      <button type="button" class="ui-btn ui-btn--ghost ui-btn--sm" data-action="ai-review.toggleQueue" aria-expanded="${String(Boolean(s.queueOpen))}" aria-label="展开全部待审核"><span class="ui-btn__label">${at >= 0 ? `${at + 1} / ` : '共 '}${rows.length}${s.hasMore ? '+' : ''}</span>${icon('chevron-down')}</button>
      ${button({ label: '下一项', icon: 'chevron-right', iconOnly: true, size: 'sm', variant: 'ghost', action: 'ai-review.step', arg: '1', disabled: s.busy || at >= rows.length - 1 })}
      <div class="arv-queue arv-pop" role="group" aria-label="全部待审核"${s.queueOpen ? '' : html` hidden`}>${each(rows, row => row.id, row => pendingRow(s, row))}${more(s)}</div></nav>` : ''}</div>`;
}

function pendingView(s) {
  const waiting = !s.item && !s.selectedId, nav = navigation(s);
  return html`<section class="arv arv-solo" data-view="pending" data-entry="${String(s.item?.kind === 'draft')}" aria-label="审核中心">${header(s)}${entryTasksView(s.entryTasks)}
    <section class="arv-detail" aria-label="审核详情"${batchBusy(s.batch) ? html` inert` : ''}>${nav}
      ${!waiting ? detailView(s) : !s.loaded || s.items.length ? html`<p class="arv-wait" role="status">正在读取…</p>`
        : filtered(s) ? empty({ icon: 'filter', title: '没有符合筛选的请求', action: { label: '清除筛选', action: 'ai-review.clearFilters' } })
          : empty({ icon: 'check-circle', title: '都处理完了', hint: '有新请求会直接出现在这里' })}</section></section>`;
}

function recordsView(s) {
  return html`<section class="arv" data-view="records" data-entry="${String(s.item?.kind === 'draft')}" data-mobile-detail="${String(s.mobileDetail)}" aria-label="审核中心">${header(s)}
    <div class="arv-workspace"><aside class="arv-queue" aria-label="操作记录列表">${!s.loaded ? html`<p role="status">正在读取…</p>`
      : s.items.length ? html`<div class="arv-items">${each(s.items, item => `${item.kind}:${item.id}`, item => recordRow(s, item))}</div>`
        : empty({ icon: 'check-circle', title: '没有匹配的写操作', hint: '调整来源、类型或状态筛选。', bordered: true })}${more(s)}</aside>
      <section class="arv-detail" aria-label="审核详情"><div class="arv-mobile-back">${button({ label: '返回列表', icon: 'arrow-left', variant: 'ghost', action: 'ai-review.back' })}</div>${detailView(s)}</section></div></section>`;
}

export function reviewView(s) {
  if (s.embedded) return html`<section class="arv arv-embedded" aria-label="对话内审核详情">${detailView(s)}</section>`;
  if (s.batch?.explicit) return s.batch.stage === 'idle' ? mosaicView(s) : batchPanel(s);
  return s.view === 'pending' ? pendingView(s) : recordsView(s);
}
function detailView(s) {
  return s.detailLoading ? html`<p class="arv-wait" role="status">正在读取详情…</p>` : s.detailError ? html`<div class="arv-wait">${status({ tone: 'danger', text: `详情读取失败：${s.detailError}` })}${button({ label: '重试详情', action: 'ai-review.retry' })}</div>`
    : s.item?.kind === 'draft' ? html`<div id="ib-stage-drafts" data-key="review-draft-editor" data-morph="skip"></div>`
      : !s.item ? empty({ icon: 'edit', title: s.embedded ? '正在准备详情' : '选择一条记录', hint: s.embedded ? '' : '查看操作内容和执行结果。' })
        : isPending(s.item) ? focusView(s) : operationView(s);
}
