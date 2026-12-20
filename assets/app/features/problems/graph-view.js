/** 关系图中每条线只连接一个问题和一道题。 */
import { html, raw } from '../../core/html.js';
import { icon } from '../../ui/icon.js';
import { layout } from './graph-layout.js';

const at = v => Math.round(v * 10) / 10;
const short = (text, n = 9) => [...(text || '未命名')].length > n ? `${[...text].slice(0, n).join('')}…` : (text || '未命名');
const placements = new WeakMap();
export function graphLayout(data) {
  if (!placements.has(data)) placements.set(data, { ...data, ...layout(data.problems, data.questions, data.links) });
  return placements.get(data);
}
export const transformOf = z => `translate(${z.x} ${z.y}) scale(${z.k})`;

function counts(data) {
  return html`<div class="prb-counts">
    <span>问题 ${data.problems.length}</span><span>题目 ${data.questions.length}</span><span>共享题 ${data.questions.filter(q => q.problem_count > 1).length}</span>
    ${data.truncated ? html`<small>当前展示最近 ${data.problems.length} 个问题，共 ${data.total} 个</small>` : ''}</div>`;
}
function stage(s, g) {
  const b = g.bounds;
  return html`<div class="prb-graph-stage" data-prb-stage>
    ${counts(g)}
    <button class="ui-btn ui-btn--icon prb-graph-settings" data-prb="refresh" aria-label="刷新图谱">${icon('refresh')}</button>
    <svg class="prb-graph-svg" viewBox="${b.x} ${b.y} ${b.w} ${b.h}" preserveAspectRatio="xMidYMid meet" role="group" aria-label="问题与关联题目关系图">
      <g data-prb-viewport transform="${transformOf(s.zoom)}">
        <g class="prb-edges">${g.links.map(([p, q]) => { const a = g.nodes.get(p), c = g.nodes.get(q); return html`<line data-key="e-${p}-${q}" data-a="${p}" data-b="${q}" x1="${at(a.x)}" y1="${at(a.y)}" x2="${at(c.x)}" y2="${at(c.y)}"></line>`; })}</g>
        <g class="prb-qnodes">${g.questions.map(q => { const n = g.nodes.get(q.question_id), state = !q.available ? 'off' : q.problem_count > 1 ? 'shared' : 'solo'; return html`
          <g class="prb-qn" data-key="q-${q.question_id}" data-node="${q.question_id}" data-state="${state}" ${raw(q.available ? `data-prb="graphQuestion" data-id="${q.question_id}" tabindex="0" role="button"` : '')} aria-label="题目 ${q.uid} · ${q.available ? q.problem_count > 1 ? '共享题' : '题目' : '已归档或不可用'}" transform="translate(${at(n.x)} ${at(n.y)})">
            <circle class="prb-hit" r="${n.r + 8}"></circle><circle class="prb-qdot" r="${n.r}"></circle><text class="prb-qlabel" y="${-n.r - 4}" text-anchor="middle">${q.uid}</text><title>${q.uid}</title></g>`; })}</g>
        <g class="prb-pnodes">${g.problems.map(p => { const n = g.nodes.get(p.id); return html`
          <g class="prb-pn ${s.detail?.id === p.id ? 'is-selected' : ''}" data-key="p-${p.id}" data-node="${p.id}" data-prb="open" data-id="${p.id}" tabindex="0" role="button" aria-label="${p.title} · ${p.question_count} 道关联题" transform="translate(${at(n.x)} ${at(n.y)})">
            <circle r="${n.r}"></circle>
            <text class="prb-plabel" y="${n.r + 14}" text-anchor="middle">${short(p.title)}</text><title>${p.title}</title></g>`; })}</g>
      </g>
    </svg>
    <div class="prb-zoom" role="group" aria-label="缩放图谱">
      <button class="ui-btn ui-btn--icon" data-prb="zoomIn" aria-label="放大">${icon('plus')}</button>
      <button class="ui-btn ui-btn--icon" data-prb="zoomOut" aria-label="缩小">${icon('minus')}</button>
      <button class="ui-btn ui-btn--icon" data-prb="zoomFit" aria-label="复位视图">${icon('target')}</button>
    </div></div>`;
}
export function graphView(s, empty) {
  const data = s.graph;
  const g = data ? graphLayout(data) : null;
  let body;
  if (!data) body = s.graphError ? '' : html`<div class="prb-empty" role="status">正在读取图谱…</div>`;
  else if (!data.problems.length) body = empty(s);
  else body = stage(s, g);
  return html`<section class="prb-list prb-graph" aria-label="问题图谱" aria-busy="${s.graphLoading ? 'true' : 'false'}">
    ${s.graphError ? html`<div class="prb-error" role="alert">${icon('alert-circle')}<span>图谱读取失败${data ? '，保留上次结果' : ''}：${s.graphError}</span><button class="ui-btn ui-btn--sm" data-prb="refresh">重试</button></div>` : ''}
    ${body}
  </section>`;
}
