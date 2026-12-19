/** 问题图谱视图：问题节点只连关联题目，颜色为重要程度／疑似解决／已结束；图例兼作颜色过滤。节点坐标取实时模拟的当前位置。 */
import { html, raw } from '../../core/html.js';
import { icon } from '../../ui/icon.js';
import { statuses, tones, tone, progressText, importanceText } from '../../domain/problems.js';
import { layout } from './graph-layout.js';

const TONE_ORDER = ['high', 'medium', 'low', 'suspect', 'quiet'];
const at = v => Math.round(v * 10) / 10;
const short = (text, n = 9) => [...(text || '未命名')].length > n ? `${[...text].slice(0, n).join('')}…` : (text || '未命名');
let cache = { data: null, key: '', value: null };

/** 按隐藏的颜色档位筛出可见问题，只剩被隐藏问题关联的题目一并隐藏。 */
export function visibleGraph(data, hidden = new Set()) {
  const problems = (data?.problems || []).filter(p => !hidden.has(tone(p)));
  const shown = new Set(problems.map(p => p.id));
  const links = (data?.links || []).filter(([p]) => shown.has(p));
  const used = new Set(links.map(([, q]) => q));
  const questions = (data?.questions || []).filter(q => used.has(q.question_id));
  return { problems, questions, links };
}
export function graphLayout(data, hidden) {
  const key = [...hidden].sort().join(',');
  if (cache.data !== data || cache.key !== key) {
    const g = visibleGraph(data, hidden);
    cache = { data, key, value: { ...g, ...layout(g.problems, g.questions, g.links) } };
  }
  return cache.value;
}
export const transformOf = z => `translate(${z.x} ${z.y}) scale(${z.k})`;

function legend(s) {
  const counts = Object.fromEntries(TONE_ORDER.map(t => [t, 0]));
  for (const p of s.graph?.problems || []) counts[tone(p)]++;
  return html`<div class="prb-legend" role="group" aria-label="按颜色显示或隐藏问题">${TONE_ORDER.map(t => html`
    <button class="prb-legend-item" data-prb="tone" data-value="${t}" data-tone="${t}" aria-pressed="${s.hidden.has(t) ? 'false' : 'true'}" ${raw(s.graphLoading ? 'disabled' : '')}>
      <span class="prb-tone-dot"></span>${tones[t]}<span>${counts[t]}</span></button>`)}</div>`;
}
function stage(s, g) {
  const b = g.bounds;
  return html`<div class="prb-graph-stage" data-prb-stage>
    <svg class="prb-graph-svg" viewBox="${b.x} ${b.y} ${b.w} ${b.h}" preserveAspectRatio="xMidYMid meet" role="group" aria-label="问题与关联题目关系图">
      <g data-prb-viewport transform="${transformOf(s.zoom)}">
        <g class="prb-edges">${g.links.map(([p, q]) => { const a = g.nodes.get(p), c = g.nodes.get(q); return html`<line data-key="e-${p}-${q}" data-a="${p}" data-b="${q}" x1="${at(a.x)}" y1="${at(a.y)}" x2="${at(c.x)}" y2="${at(c.y)}"></line>`; })}</g>
        <g class="prb-qnodes">${g.questions.map(q => { const n = g.nodes.get(q.question_id), state = !q.available ? 'off' : q.killed ? 'killed' : 'open'; return html`
          <g class="prb-qn" data-key="q-${q.question_id}" data-node="${q.question_id}" data-state="${state}" ${raw(q.available ? `data-prb="graphQuestion" data-id="${q.question_id}" tabindex="0" role="button"` : '')} aria-label="题目 ${q.uid} · ${q.available ? q.killed ? '已击杀' : '未击杀' : '已归档或停用'}" transform="translate(${at(n.x)} ${at(n.y)})">
            <circle class="prb-hit" r="${n.r + 8}"></circle><circle class="prb-qdot" r="${n.r}"></circle><text class="prb-qlabel" y="${-n.r - 4}" text-anchor="middle">${q.uid}</text><title>${q.uid}</title></g>`; })}</g>
        <g class="prb-pnodes">${g.problems.map(p => { const n = g.nodes.get(p.id), t = tone(p); return html`
          <g class="prb-pn ${s.detail?.id === p.id ? 'is-selected' : ''}" data-key="p-${p.id}" data-node="${p.id}" data-tone="${t}" data-prb="open" data-id="${p.id}" tabindex="0" role="button" aria-label="${p.title} · ${statuses[p.status]} · ${progressText(p)} · ${importanceText(p) || tones[t]}" transform="translate(${at(n.x)} ${at(n.y)})">
            <circle r="${n.r}"></circle>${p.progress?.total ? html`<text class="prb-pcount" dy="0.35em" text-anchor="middle">${p.progress.killed}/${p.progress.total}</text>` : ''}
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
  const g = data ? graphLayout(data, s.hidden) : null;
  let body;
  if (!data) body = s.graphError ? '' : html`<div class="prb-empty" role="status">正在读取图谱…</div>`;
  else if (!data.problems.length) body = empty(s);
  else if (!g.problems.length) body = html`<div class="prb-empty">${icon('filter', { size: 'lg' })}<h2>没有符合条件的问题</h2><p>当前颜色都被隐藏了。</p><button class="ui-btn" data-prb="tonesAll">显示全部颜色</button></div>`;
  else body = stage(s, g);
  return html`<section class="prb-list prb-graph" aria-label="问题图谱" aria-busy="${s.graphLoading ? 'true' : 'false'}">
    <div class="prb-toolbar"><label class="prb-search">${icon('search')}<input class="ui-input" data-prb-field="query" value="${s.query}" placeholder="搜索标题或说明…" aria-label="搜索问题" ${raw(s.busy ? 'disabled' : '')}><kbd>/</kbd></label>
      <button class="ui-btn ui-btn--ghost ui-btn--icon" data-prb="refresh" aria-label="刷新图谱" ${raw(s.graphLoading || s.busy ? 'disabled' : '')}>${icon('refresh')}</button></div>
    ${legend(s)}
    ${s.graphError ? html`<div class="prb-error" role="alert">${icon('alert-circle')}<span>图谱读取失败${data ? '，保留上次结果' : ''}：${s.graphError}</span><button class="ui-btn ui-btn--sm" data-prb="refresh">重试</button></div>` : ''}
    ${body}
    <footer class="prb-pagination prb-graph-foot"><span>${g ? `显示 ${g.problems.length} 个问题 · ${g.questions.length} 道题` : ''}</span>${data?.truncated ? html`<span>问题较多，只显示最近更新的 ${data.problems.length} 个（共 ${data.total} 个）</span>` : ''}</footer>
  </section>`;
}
