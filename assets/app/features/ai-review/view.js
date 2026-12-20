/** 审核中心外框：单一队列与按需详情，草稿表单由原编辑控制器拥有。 */
import { html, each } from '../../core/html.js';
import { button } from '../../ui/button.js';
import { empty } from '../../ui/empty.js';
import { status } from '../../ui/status.js';
import { itemLabel, itemSummary, reviewStatus, sourceLabel } from './state.js';
import { operationView } from './operation-view.js';
import { batchToolbar, batchPanel } from './batch-view.js';
import { mosaicView } from './mosaic-view.js';
import { actionTitle } from './mosaic-summary.js';
import { batchBusy } from './batch.js';
import { batchUnavailable, destructive } from './operation-meta.js';
import { queueGroups } from './queue-groups.js';
import { entryTasksView } from './entry-view.js';

const options = (values, current) => values.map(([value, label]) => html`<option value="${value}"${value === current ? html` selected` : ''}>${label}</option>`);

function rowTitle(item) {
  const summary = itemSummary(item);
  if (!summary || item.type === 'problem') return actionTitle(item);
  if (item.kind === 'draft' || summary.startsWith(actionTitle(item))) return summary;
  if (item.type === 'label_plan') return summary.split(' / ').slice(0, 2).join(' · ');
  if (item.type === 'workflow') return summary;
  return `${actionTitle(item)} · ${summary}`;
}

function row(s, item) {
  const unavailable = s.view === 'pending' ? batchUnavailable(item) : '';
  const title = s.view === 'pending' ? rowTitle(item) : itemSummary(item) || itemLabel(item);
  const picked = s.batch?.selected.some(row => row.id === item.id);
  return html`<div class="arv-row-wrap" data-key="row-${item.id}">${s.view === 'pending' && s.batch ? html`<label class="arv-row-check"><input type="checkbox" aria-label="选择${title}" data-change="ai-review.batchToggle" data-arg="${item.id}"${picked ? html` checked` : ''}${unavailable && !picked || batchBusy(s.batch) ? html` disabled` : ''}></label>` : ''}<button class="arv-row" type="button" data-action="ai-review.open" data-arg="${item.id}" aria-current="${s.selectedId === item.id ? 'true' : 'false'}">
    <strong>${title}</strong><small>${sourceLabel(item)} · <span class="arv-row-status" data-status="${item.status}">${reviewStatus(item)}</span>${s.view !== 'pending' ? ` · ${itemLabel(item)}` : unavailable ? ` · ${unavailable}` : destructive(item) ? ' · 需单独核对后果' : ''}</small></button></div>`;
}

function queueView(s) {
  if (!s.loaded) return html`<p role="status">正在读取…</p>`;
  if (!s.items.length) return empty({ icon: 'check-circle', title: s.view === 'pending' ? '没有待审核操作' : '没有匹配的写操作', hint: s.view === 'pending' ? 'MCP 和 AI 助手提交的写入提案会出现在这里。' : '调整来源、类型或状态筛选。', bordered: true });
  const selectable = s.items.filter(item => !batchUnavailable(item) && !destructive(item));
  const checked = selectable.length > 0 && selectable.every(item => s.batch?.selected.some(row => row.id === item.id));
  return html`${s.view === 'pending' && s.batch ? html`<div class="arv-queue-head"><label class="arv-bulk-check"><input type="checkbox" data-change="ai-review.batchLoaded"${checked ? html` checked` : ''}${batchBusy(s.batch) || !selectable.length ? html` disabled` : ''}>选择已加载项</label></div>` : ''}
    <div class="arv-items">${s.view === 'pending' ? each(queueGroups(s.items), group => group.key, group => html`<section class="arv-group" data-key="group-${group.key}" aria-label="${group.label}">
      <h3>${group.label}<span>${group.items.length}</span></h3>${each(group.items, item => `${item.kind}:${item.id}`, item => row(s, item))}</section>`)
      : each(s.items, item => `${item.kind}:${item.id}`, item => row(s, item))}</div>`;
}

export function reviewView(s) {
  if (s.embedded) return html`<section class="arv arv-embedded" aria-label="对话内审核详情">${detailView(s)}</section>`;
  if (s.batch?.explicit) return s.batch.stage === 'idle' ? mosaicView(s) : batchPanel(s);
  const entry = s.item?.kind === 'draft';
  const position = s.items.findIndex(item => item.id === s.selectedId);
  return html`<section class="arv" data-entry="${String(entry)}" data-rail="${s.rail === 'closed' ? 'closed' : 'open'}" data-queue-open="${String(Boolean(s.queueOpen))}" data-mobile-detail="${String(s.mobileDetail)}" aria-label="审核中心">
    <header class="arv-bar"><div class="arv-tabs" role="group" aria-label="审核视图">${button({ label: `待审核${s.counts ? ` ${s.counts.pending}` : ''}`, action: 'ai-review.view', arg: 'pending', pressed: s.view === 'pending', variant: s.view === 'pending' ? 'primary' : 'default' })}
      ${button({ label: '操作记录', action: 'ai-review.view', arg: 'records', pressed: s.view === 'records', variant: s.view === 'records' ? 'primary' : 'default' })}</div>
      <div class="arv-filters"><select class="ui-select" aria-label="筛选来源" data-change="ai-review.source">${options([['', '全部来源'], ['mcp', 'MCP'], ['agent', 'AI 助手'], ['entry', '自动录入'], ['legacy', '旧草稿']], s.source)}</select>
      <select class="ui-select" aria-label="筛选操作类型" data-change="ai-review.type">${options([['', '全部写操作'], ['draft', '新题草稿'], ['workflow', '联合录入'], ['question', '题目修改'], ['problem', '问题与错因'], ['label_plan', '标记整理'], ['session', '复习计划'], ['feedback', '学习反馈'], ['board', '展示板'], ['report', '报告'], ['category', '分类'], ['practice', '练习卡']], s.type)}</select>
      <select class="ui-select" aria-label="筛选提交时间" data-change="ai-review.range">${options([['', '全部时间'], ['1', '今天'], ['7', '最近 7 天'], ['30', '最近 30 天']], s.range)}</select>
      ${s.view === 'records' ? html`<select class="ui-select" aria-label="筛选操作状态" data-change="ai-review.status">${options([['', '全部状态'], ['applied', '已执行'], ['done', '草稿已入库'], ['discarded', '草稿已丢弃'], ['approved', '已批准，待执行'], ['partial', '部分成功'], ['unchanged', '无变更'], ['rejected', '已拒绝'], ['failed', '失败'], ['expired', '已过期'], ['conflict', '有冲突'], ['cancelled', '已中止'], ['interrupted', '已中断']], s.status)}</select>` : ''}</div>
      <div class="arv-bar-actions">${s.batch && s.view === 'pending' ? button({ label: '批量审核', icon: 'grid', size: 'sm', action: 'ai-review.batchShow', disabled: s.busy || batchBusy(s.batch) }) : ''}${button({ label: '草稿维护', size: 'sm', variant: 'ghost', action: 'ai-review.draftQueueMenu', disabled: s.busy })}${button({ label: '刷新', icon: 'refresh', size: 'sm', variant: 'ghost', action: 'ai-review.refresh' })}</div></header>
    ${batchToolbar(s)}
    ${s.listError ? status({ tone: 'danger', text: `读取队列失败：${s.listError}；保留已有结果。` }) : ''}
    ${s.items.length || entry ? html`<nav class="arv-entry-nav" aria-label="审核队列选择"><label for="arv-entry-select">${s.view === 'pending' ? '待审核' : '操作记录'} · ${position >= 0 ? `${position + 1}/` : ''}${s.items.length}${s.hasMore ? '+' : ''}</label>
      <select id="arv-entry-select" class="ui-select" data-change="ai-review.choose" aria-label="选择审核项"${s.busy ? html` disabled` : ''}>
        ${!s.items.some(item => item.id === s.selectedId) ? html`<option value="${s.selectedId || ''}">${s.selectedId ? '当前项目' : '选择一项'}</option>` : ''}
        ${s.items.map((item, index) => html`<option value="${item.id}"${item.id === s.selectedId ? html` selected` : ''}>${index + 1}. ${itemLabel(item)} · ${itemSummary(item).slice(0, 80) || sourceLabel(item)} · ${reviewStatus(item)}</option>`)}</select>
      ${button({ label: s.queueOpen ? '收起完整队列' : '展开完整队列', size: 'sm', variant: 'ghost', action: 'ai-review.toggleQueue', pressed: Boolean(s.queueOpen) })}
      ${button({ label: '固定队列侧栏', size: 'sm', variant: 'ghost', action: 'ai-review.toggleRail', arg: 'open' })}</nav>` : ''}
    <div class="arv-workspace"><aside class="arv-queue" aria-label="AI 写操作队列"><div class="arv-rail-head"><span>${s.view === 'pending' ? '待处理' : '记录'} ${s.items.length}${s.hasMore ? '+' : ''}</span>${button({ label: '收起队列', icon: 'chevron-left', iconOnly: true, size: 'sm', variant: 'ghost', action: 'ai-review.toggleRail', arg: 'closed' })}</div>
      ${s.view === 'pending' ? entryTasksView(s.entryTasks) : ''}${queueView(s)}
      ${s.hasMore ? button({ label: s.loadingMore ? '加载中…' : '加载更多', action: 'ai-review.more', disabled: s.loadingMore }) : ''}</aside>
      <section class="arv-detail" aria-label="审核详情"${batchBusy(s.batch) ? html` inert` : ''}><div class="arv-mobile-back">${button({ label: '返回列表', icon: 'arrow-left', variant: 'ghost', action: 'ai-review.back' })}</div>
      ${detailView(s)}</section></div>
  </section>`;
}
function detailView(s) {
  return s.detailLoading ? html`<p role="status">正在读取详情…</p>` : s.detailError ? html`${status({ tone: 'danger', text: `详情读取失败：${s.detailError}` })}${button({ label: '重试详情', action: 'ai-review.retry' })}`
    : s.item?.kind === 'draft' ? html`<div id="ib-stage-drafts" data-key="review-draft-editor" data-morph="skip"></div>`
      : s.item ? operationView(s) : empty({ icon: 'edit', title: s.embedded ? '正在准备详情' : s.view === 'records' ? '选择一条记录' : '选择一项开始审核',
        hint: s.view === 'records' ? '查看操作内容和执行结果。' : '点标题查看详情，勾选多项后可一起核对。',
        action: !s.embedded && s.view === 'pending' && s.items.length ? { label: '开始逐项审核', action: 'ai-review.open', arg: queueGroups(s.items)[0].items[0].id } : null });
}
