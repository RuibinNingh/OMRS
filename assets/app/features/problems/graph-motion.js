/** 问题图谱动效：新图谱由中心绽放、拖拽节点时相邻节点弹性跟随、松手后节点钉在放下处；逐帧只改节点 transform 与连线端点，不触发整页重绘。 */
import { simulation, advance, focus, bloomStart, bloomAt, DRAG_ALPHA } from './graph-layout.js';

const BLOOM_MS = 900, BLOOM_LIMIT = 600;
const round = v => Math.round(v * 10) / 10;
const prefersStill = () => Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)').matches);

/** current() 返回当前图谱布局（graphLayout 的缓存值）或 null；每次重绘后调用 sync()。 */
export function createMotion(root, current) {
  let g = null, sim = null, refs = null, raf = 0, bloom = 0, held = null;
  const collect = () => {
    const svg = root.querySelector('.prb-graph-svg');
    if (!svg || !sim) return null;
    const nodes = [], lines = [];
    for (const el of svg.querySelectorAll('[data-node]')) { const n = sim.byId.get(el.dataset.node); if (n) nodes.push([el, n]); }
    for (const el of svg.querySelectorAll('line[data-a]')) {
      const a = sim.byId.get(el.dataset.a), b = sim.byId.get(el.dataset.b);
      if (a && b) lines.push([el, a, b]);
    }
    return { svg, nodes, lines };
  };
  const draw = () => {
    if (!refs) return;
    for (const [el, n] of refs.nodes) el.setAttribute('transform', `translate(${round(n.x)} ${round(n.y)})`);
    for (const [el, a, b] of refs.lines) {
      el.setAttribute('x1', round(a.x)); el.setAttribute('y1', round(a.y));
      el.setAttribute('x2', round(b.x)); el.setAttribute('y2', round(b.y));
    }
  };
  const mark = () => {
    if (!refs) return;
    refs.svg.setAttribute('data-sim', raf ? 'running' : 'idle');
    refs.svg.classList.toggle('is-dragging', Boolean(held));
    for (const [el, n] of refs.nodes) el.classList.toggle('is-held', n === held);
  };
  const stop = () => { if (raf) cancelAnimationFrame(raf); raf = 0; };
  const frame = now => {
    raf = 0;
    if (!sim || !refs?.svg.isConnected) return;
    let more;
    if (bloom) { more = bloomAt(sim, (now - bloom) / BLOOM_MS); if (!more) bloom = 0; } else more = advance(sim);
    draw();
    if (more) raf = requestAnimationFrame(frame);
    else { sim.alpha = 0; focus(sim, held); }
    mark();
  };
  const run = () => { if (!raf) raf = requestAnimationFrame(frame); mark(); };
  const finishBloom = () => { if (bloom) { bloomAt(sim, 1); bloom = 0; } };

  return {
    /** 布局换了：节点集合不变就沿用当前位置与钉住状态（保住拖拽结果），否则从中心绽放。 */
    sync() {
      const next = current();
      if (next !== g) {
        const prev = sim;
        stop(); held = null; bloom = 0; g = next;
        sim = next ? simulation(next.nodes, next.links) : null;
        const same = prev && sim && prev.nodes.length === sim.nodes.length && sim.nodes.every(n => prev.byId.has(n.id));
        if (same) for (const n of sim.nodes) { const old = prev.byId.get(n.id); Object.assign(n, { x: old.x, y: old.y, fx: old.fx, fy: old.fy }); }
        refs = collect();
        if (sim && !same && sim.nodes.length && sim.nodes.length <= BLOOM_LIMIT && !prefersStill()) {
          const b = next.bounds;
          bloomStart(sim, { x: b.x + b.w / 2, y: b.y + b.h / 2 });
          bloom = performance.now();
          draw(); run();
          return;
        }
      } else refs = collect();
      draw(); mark();
    },
    /** 拖拽开始：钉住节点并升温；减少动效时只移动被拖的节点。 */
    grab(id) {
      const n = sim?.byId.get(id);
      if (!n) return null;
      finishBloom();
      held = n; n.fx = n.x; n.fy = n.y;
      focus(sim, n);
      if (!prefersStill()) { sim.alphaTarget = DRAG_ALPHA; sim.alpha = Math.max(sim.alpha, 0.1); run(); } else mark();
      return { x: n.x, y: n.y };
    },
    drag(x, y) {
      if (!held) return;
      held.fx = x; held.fy = y;
      if (prefersStill()) { held.x = x; held.y = y; draw(); } else run();
    },
    /** 松手：节点留在放下的位置（保持钉住，之后仍可再拖），相邻节点继续弹性收拢直到冷却。 */
    release() {
      if (!held) return;
      held = null;
      if (sim) { sim.alphaTarget = 0; if (!raf) focus(sim, null); }
      mark();
    },
    dispose() { stop(); g = sim = refs = held = null; },
  };
}
