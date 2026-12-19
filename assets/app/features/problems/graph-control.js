/** 问题图谱交互：拖节点（相邻节点弹性跟随）、拖背景平移、滚轮与按钮缩放、悬停／聚焦高亮相邻节点、键盘激活节点。 */
import { transformOf, graphLayout } from './graph-view.js';
import { createMotion } from './graph-motion.js';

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

/** 返回 {sync, dispose}：每次重绘后调用 sync() 让动效接上新的 DOM。 */
export function attachGraph(root, s, { links }) {
  let drag = null, suppress = false;
  const motion = createMotion(root, () => (s.mode === 'graph' && s.graph ? graphLayout(s.graph, s.hidden) : null));
  const svgOf = () => root.querySelector('.prb-graph-svg');
  const apply = () => root.querySelector('[data-prb-viewport]')?.setAttribute('transform', transformOf(s.zoom));
  const toView = (svg, clientX, clientY) => {
    const m = svg.getScreenCTM();
    if (!m) return null;
    const pt = new DOMPoint(clientX, clientY).matrixTransform(m.inverse());
    return { x: pt.x, y: pt.y, scale: m.a };
  };
  /** 屏幕坐标 → 图内坐标（含当前平移缩放）。 */
  const toGraph = (clientX, clientY) => {
    const m = root.querySelector('[data-prb-viewport]')?.getScreenCTM();
    return m ? new DOMPoint(clientX, clientY).matrixTransform(m.inverse()) : null;
  };
  const lightUp = id => {
    const svg = svgOf();
    if (!svg) return;
    const near = neighbors(links(), id);
    svg.classList.add('is-focusing');
    for (const el of svg.querySelectorAll('[data-node]')) el.classList.toggle('is-near', near.has(el.dataset.node));
    for (const el of svg.querySelectorAll('line[data-a]')) el.classList.toggle('is-near', el.dataset.a === id || el.dataset.b === id);
  };
  const lightOff = () => {
    const svg = svgOf();
    if (!svg) return;
    svg.classList.remove('is-focusing');
    for (const el of svg.querySelectorAll('.is-near')) el.classList.remove('is-near');
  };
  const down = e => {
    const svg = e.target.closest?.('.prb-graph-svg');
    if (!svg || e.button !== 0) return;
    const node = e.target.closest('[data-node]');
    drag = { id: e.pointerId, x: e.clientX, y: e.clientY, origin: { ...s.zoom }, moving: false, svg, node: node?.dataset.node || null, touch: e.pointerType !== 'mouse' };
  };
  const begin = e => {
    drag.moving = true;
    drag.svg.setPointerCapture?.(e.pointerId);
    if (!drag.node) { drag.svg.classList.add('is-panning'); return; }
    const at = motion.grab(drag.node), p = toGraph(drag.x, drag.y);
    if (!at || !p) { drag.node = null; drag.svg.classList.add('is-panning'); return; }
    drag.offset = { x: at.x - p.x, y: at.y - p.y };
    lightUp(drag.node);
  };
  const move = e => {
    if (!drag || e.pointerId !== drag.id) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (!drag.moving && Math.hypot(dx, dy) < 5) return;
    if (!drag.moving) begin(e);
    if (drag.node) {
      const p = toGraph(e.clientX, e.clientY);
      if (p) motion.drag(p.x + drag.offset.x, p.y + drag.offset.y);
      return;
    }
    const scale = drag.svg.getScreenCTM()?.a || 1;
    s.zoom = { ...drag.origin, x: drag.origin.x + dx / scale, y: drag.origin.y + dy / scale };
    apply();
  };
  const up = e => {
    if (!drag || e.pointerId !== drag.id) return;
    if (drag.moving) {
      suppress = true; setTimeout(() => { suppress = false; }, 0);
      drag.svg.classList.remove('is-panning');
      if (drag.node) { motion.release(); if (drag.touch || e.type === 'pointercancel') lightOff(); }
    }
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
    if (node && !drag?.moving) lightUp(node.dataset.node);
  };
  const dim = e => {
    if (!e.target.closest?.('[data-node]') || drag?.moving) return;
    if (svgOf()?.contains(e.relatedTarget?.closest?.('[data-node]') || null)) return;
    lightOff();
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
  return {
    sync: () => motion.sync(),
    dispose() {
      motion.dispose();
      for (const [name, fn] of listeners) root.removeEventListener(name, fn);
      root.removeEventListener('click', swallow, true);
      root.removeEventListener('wheel', wheel, { passive: false });
    },
  };
}
