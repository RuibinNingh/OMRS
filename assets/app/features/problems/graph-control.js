/** 问题图谱交互：拖动平移、滚轮与按钮缩放、悬停／聚焦高亮相邻节点、键盘激活节点。 */
import { transformOf } from './graph-view.js';

export const ZOOM_MIN = 0.3, ZOOM_MAX = 4;
export const FIT = Object.freeze({ x: 0, y: 0, k: 1 });

/** 以视图坐标 (px, py) 为中心缩放，保持该点在屏幕上不动。 */
export function zoomAt(z, factor, px, py) {
  const k = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, z.k * factor));
  const r = k / z.k;
  return { x: px - (px - z.x) * r, y: py - (py - z.y) * r, k };
}
/** 相邻节点：问题→其关联题；题目→关联它的问题。 */
export function neighbors(links, id) {
  const near = new Set([id]);
  for (const [p, q] of links) { if (p === id) near.add(q); if (q === id) near.add(p); }
  return near;
}
export function stageCenter(root) {
  const box = root.querySelector('.prb-graph-svg')?.viewBox?.baseVal;
  return box ? { x: box.x + box.width / 2, y: box.y + box.height / 2 } : { x: 0, y: 0 };
}

export function attachGraph(root, s, { links }) {
  let drag = null, suppress = false;
  const svgOf = () => root.querySelector('.prb-graph-svg');
  const apply = () => root.querySelector('[data-prb-viewport]')?.setAttribute('transform', transformOf(s.zoom));
  const toView = (svg, clientX, clientY) => {
    const m = svg.getScreenCTM();
    if (!m) return null;
    const pt = new DOMPoint(clientX, clientY).matrixTransform(m.inverse());
    return { x: pt.x, y: pt.y, scale: m.a };
  };
  const down = e => {
    const svg = e.target.closest?.('.prb-graph-svg');
    if (!svg || e.button !== 0) return;
    drag = { id: e.pointerId, x: e.clientX, y: e.clientY, origin: { ...s.zoom }, moving: false, svg };
  };
  const move = e => {
    if (!drag || e.pointerId !== drag.id) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (!drag.moving && Math.hypot(dx, dy) < 5) return;
    if (!drag.moving) { drag.moving = true; drag.svg.setPointerCapture?.(e.pointerId); drag.svg.classList.add('is-panning'); }
    const scale = drag.svg.getScreenCTM()?.a || 1;
    s.zoom = { ...drag.origin, x: drag.origin.x + dx / scale, y: drag.origin.y + dy / scale };
    apply();
  };
  const up = e => {
    if (!drag || e.pointerId !== drag.id) return;
    if (drag.moving) { suppress = true; drag.svg.classList.remove('is-panning'); setTimeout(() => { suppress = false; }, 0); }
    drag = null;
  };
  const swallow = e => { if (suppress && e.target.closest?.('.prb-graph-svg')) { e.preventDefault(); e.stopPropagation(); suppress = false; } };
  const wheel = e => {
    const svg = e.target.closest?.('.prb-graph-svg');
    if (!svg) return;
    e.preventDefault();
    const p = toView(svg, e.clientX, e.clientY);
    if (!p) return;
    s.zoom = zoomAt(s.zoom, Math.exp(-e.deltaY * 0.0015), p.x, p.y);
    apply();
  };
  const light = e => {
    const node = e.target.closest?.('[data-node]');
    const svg = svgOf();
    if (!node || !svg) return;
    const near = neighbors(links(), node.dataset.node);
    svg.classList.add('is-focusing');
    for (const el of svg.querySelectorAll('[data-node]')) el.classList.toggle('is-near', near.has(el.dataset.node));
    for (const el of svg.querySelectorAll('line[data-a]')) el.classList.toggle('is-near', near.has(el.dataset.a) && near.has(el.dataset.b) && (el.dataset.a === node.dataset.node || el.dataset.b === node.dataset.node));
  };
  const dim = e => {
    if (!e.target.closest?.('[data-node]')) return;
    const svg = svgOf();
    if (!svg || svg.contains(e.relatedTarget?.closest?.('[data-node]') || null)) return;
    svg.classList.remove('is-focusing');
    for (const el of svg.querySelectorAll('.is-near')) el.classList.remove('is-near');
  };
  const key = e => {
    const el = e.target.closest?.('.prb-graph-svg [data-prb][role="button"]');
    if (!el || (e.key !== 'Enter' && e.key !== ' ')) return;
    e.preventDefault();
    el.dispatchEvent(new MouseEvent('click', { bubbles: true }));
  };
  const listeners = [['pointerdown', down], ['pointermove', move], ['pointerup', up], ['pointercancel', up], ['pointerover', light], ['focusin', light], ['pointerout', dim], ['focusout', dim], ['keydown', key]];
  for (const [name, fn] of listeners) root.addEventListener(name, fn);
  root.addEventListener('click', swallow, true);
  root.addEventListener('wheel', wheel, { passive: false });
  return () => {
    for (const [name, fn] of listeners) root.removeEventListener(name, fn);
    root.removeEventListener('click', swallow, true);
    root.removeEventListener('wheel', wheel, { passive: false });
  };
}
