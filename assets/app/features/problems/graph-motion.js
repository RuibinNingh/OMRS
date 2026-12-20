/** 每个工作台拥有自己的布局任务、坐标和动画时钟。空闲时不持有帧回调。 */
import { layoutSteps, simulation, problemRadius, QUESTION_R, focus, advance, bloomStart, bloomAt, boundsOf, DRAG_ALPHA } from './graph-layout.js';
import { adjacent, centerY, FIT, visibleGraph, zoomAt } from './graph-model.js';
import { createRenderer } from './graph-render.js';

function arrange(data, done) {
  const problems = data.problems.map(({ id }) => ({ id }));
  const questions = data.questions.map(({ question_id }) => ({ question_id }));
  const { links } = data;
  let worker, frame, stopped = false;
  function fallback() {
    if (stopped || frame) return;
    worker?.terminate();
    const start = performance.now(), iterator = layoutSteps(problems, questions, links);
    const slice = () => {
      const until = performance.now() + 6;
      do {
        const part = iterator.next();
        if (part.done) { done(part.value, performance.now() - start, 'frame'); return; }
      } while (performance.now() < until);
      frame = requestAnimationFrame(slice);
    };
    frame = requestAnimationFrame(slice);
  }
  try {
    worker = new Worker(new URL('./graph-worker.js', import.meta.url), { type: 'module' });
    worker.onmessage = e => {
      worker.terminate();
      if (!stopped && !frame) done(e.data.result, e.data.duration, 'worker');
    };
    worker.onerror = e => { e.preventDefault(); fallback(); };
    worker.postMessage({ problems, questions, links });
  } catch { fallback(); }
  return () => { stopped = true; worker?.terminate(); cancelAnimationFrame(frame); };
}

function scene(data, placed) {
  const sim = simulation(placed.nodes, data.links);
  sim.adjacency = adjacent(data.links);
  for (const item of [...data.problems, ...data.questions]) {
    const n = sim.byId.get(item.id || item.question_id);
    n.text = item.title || item.uid || n.id;
    n.degree = item.question_count ?? item.problem_count ?? 0;
    if (item.id) n.r = problemRadius(n.degree);
    n.off = item.question_id && !item.available;
  }
  return sim;
}
function unchanged(saved, data) {
  if (!saved || saved.nodes.size !== data.problems.length + data.questions.length) return false;
  return data.problems.every(p => saved.nodes.has(p.id)) && data.questions.every(q => saved.nodes.has(q.question_id));
}

export function createMotion(surface, s, onMove) {
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const output = surface.parentElement.querySelector('.prb-zoom output');
  let source, scope, shared, sim, painter, bounds, restore, cancel, frame, opening, held, hoverId, selection;
  let zoom = { ...FIT }, target = null, transform = { sx: 1, sy: 1 }, disposed = false;
  const schedule = () => { if (!frame && !disposed) frame = requestAnimationFrame(draw); };
  function draw(now) {
    frame = null;
    if (!sim) return;
    let moving = false;
    if (opening) {
      moving = bloomAt(sim, reduced.matches ? 1 : Math.min(1, (now - opening) / 530));
      if (!moving) opening = null;
    } else if (sim.alpha && !reduced.matches) {
      moving = advance(sim);
      if (!moving) sim.alpha = 0;
    }
    if (target) {
      const finish = reduced.matches || Math.abs(target.k - zoom.k) < 0.001;
      for (const k of ['x', 'y', 'k']) zoom[k] += (target[k] - zoom[k]) * (finish ? 1 : 0.32);
      if (finish) target = null;
      else moving = true;
    }
    const current = held?.id || hoverId || s.peek?.id || (sim.byId.has(selection) ? selection : scope);
    transform = painter.draw(bounds, zoom, s.prefs, current, moving);
    const percent = Math.round(zoom.k * 100) + '%';
    if (output.textContent !== percent) output.textContent = percent;
    surface.dataset.sim = moving ? 'running' : 'idle';
    onMove?.();
    if (moving) schedule();
  }
  function finishOpening() {
    if (opening) { bloomAt(sim, 1); opening = null; schedule(); }
  }
  function snapshot() {
    if (!sim) return null;
    finishOpening();
    const nodes = new Map(sim.nodes.map(n => [n.id, { x: n.x, y: n.y, r: n.r, kind: n.kind, pinned: n.fx != null }]));
    return { nodes, bounds, zoom: { ...zoom } };
  }
  function install(data, placed, animate) {
    sim = scene(data, placed);
    for (const n of sim.nodes) if (n.pinned) { n.fx = n.x; n.fy = n.y; }
    bounds = placed.bounds;
    painter = createRenderer(surface, sim);
    if (animate && !reduced.matches && sim.nodes.length <= 600) {
      bloomStart(sim, { x: bounds.x + bounds.w / 2, y: bounds.y + bounds.h / 2 }, 0.68);
      opening = performance.now();
    }
    schedule();
  }
  function sync(force = false) {
    const selected = s.previewPending || s.selection || s.detail?.id;
    if (selection !== selected) { selection = selected; schedule(); }
    if (!force && source === s.graph && shared === s.prefs.shared) return;
    cancel?.();
    const last = snapshot(), data = visibleGraph(s.graph, s.prefs.shared);
    const nextScope = data.center || '';
    if (!scope && nextScope) restore = last;
    const saved = force ? null : scope === nextScope ? last : !nextScope ? restore : null;
    shared = s.prefs.shared; source = s.graph; scope = nextScope;
    const returning = !scope && !!restore;
    if (!scope) restore = null;
    sim = painter = opening = held = hoverId = target = null;
    if (saved && (s.incremental === source || returning)) updatePositions(saved, data);
    if (unchanged(saved, data)) {
      zoom = saved.zoom;
      install(data, saved, false);
      return;
    }
    zoom = { ...FIT };
    surface.dataset.sim = 'placing';
    surface.querySelector('.prb-labels').replaceChildren();
    cancel = arrange(data, (placed, duration, method) => {
      surface.dataset.layout = method;
      surface.dataset.duration = String(Math.round(duration));
      install(data, placed, true);
    });
  }
  function start(node) {
    finishOpening(); target = null;
    held = node;
    focus(sim, held);
    if (!reduced.matches) { sim.alphaTarget = DRAG_ALPHA; sim.alpha = DRAG_ALPHA; }
    schedule();
  }
  function drag(x, y) {
    if (!held) return;
    held.x = held.fx = (x - transform.x) / transform.sx;
    held.y = held.fy = (y - transform.y) / transform.sy;
    schedule();
  }
  function end() {
    if (!held) return;
    if (!s.prefs.pin) held.fx = held.fy = null;
    sim.alphaTarget = 0;
    held = null; schedule();
  }
  function pan(x, y) {
    target = null; zoom.x += x; zoom.y += y; schedule();
  }
  function scale(factor, x = surface.clientWidth / 2, y = surface.clientHeight / 2, smooth = true) {
    const z = zoomAt(target || zoom, factor, x - surface.clientWidth / 2, y - centerY(surface.clientHeight));
    if (smooth && !reduced.matches && sim) target = z;
    else { zoom = z; target = null; }
    if (!sim) output.textContent = Math.round(zoom.k * 100) + '%';
    schedule();
  }
  function fit() {
    finishOpening();
    if (sim) bounds = boundsOf(sim.nodes);
    zoom = { ...FIT }; target = null; schedule();
  }
  function reveal(n) {
    if (!n) return;
    // 侧栏刚打开时屏幕坐标仍来自上一帧的宽画布，按当前尺寸重新投影再决定是否平移。
    const width = surface.clientWidth, height = surface.clientHeight;
    if (!width || !height) return;
    const view = painter.project(bounds, zoom, width, height);
    const x = view.x + (opening ? n.tx : n.x) * view.sx;
    const y = view.y + (opening ? n.ty : n.y) * view.sy;
    if (x < 26 || y < 26 || x > width - 26 || y > height - 26) pan(width / 2 - x, centerY(height) - y);
  }
  const resize = new ResizeObserver(() => { painter?.resize(); schedule(); });
  const theme = new MutationObserver(() => { painter?.theme(); schedule(); });
  resize.observe(surface);
  theme.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
  const motionChange = () => { if (sim && reduced.matches) sim.alpha = 0; schedule(); };
  reduced.addEventListener('change', motionChange);
  return {
    sync, start, drag, end, pan, scale, fit, reveal, schedule,
    hit: (x, y, touch) => painter?.hit(x, y, touch),
    hover(id) { if (id !== hoverId) { hoverId = id; schedule(); } },
    get order() { return painter?.order || []; },
    node: id => sim?.byId.get(id), focus: n => painter?.focus(n),
    dispose() {
      disposed = true; cancel?.(); cancelAnimationFrame(frame); resize.disconnect(); theme.disconnect();
      reduced.removeEventListener('change', motionChange);
    },
  };
}

/** 边发生变化时复用留在图中的位置，只为新节点从相邻节点周围找落点。 */
export function updatePositions(saved, data) {
  const nodes = new Map(), pairs = adjacent(data.links);
  const pending = [];
  for (const item of [...data.problems, ...data.questions]) {
    const id = item.id || item.question_id;
    const kind = item.id ? 'problem' : 'question';
    const r = item.id ? problemRadius(item.question_count) : QUESTION_R;
    const old = saved.nodes.get(id);
    if (old) nodes.set(id, { ...old, r });
    else pending.push({ id, r, kind });
  }
  const { x, y, w, h } = saved.bounds;
  for (const item of pending) {
    const own = [...(pairs.get(item.id) || [])].map(id => nodes.get(id)).filter(Boolean);
    const position = own[0] || { x: x + w / 2, y: y + h / 2 };
    let best, score = -Infinity;
    for (let i = 0; i < 24; i++) {
      const dx = Math.cos(i * 2.4) * (60 + i * 2), dy = Math.sin(i * 2.4) * (60 + i * 2);
      const a = Math.max(x + item.r, Math.min(position.x + dx, x + w - item.r));
      const b = Math.max(y + item.r, Math.min(position.y + dy, y + h - item.r));
      let nearest = 10000;
      for (const n of nodes.values()) {
        nearest = Math.min(nearest, (n.x - a) ** 2 + (n.y - b) ** 2 - (n.r + item.r) ** 2);
        if (nearest < score) break;
      }
      if (nearest > score) { best = { x: a, y: b }; score = nearest; }
      if (score > 2400) break;
    }
    nodes.set(item.id, { ...item, ...best });
  }
  saved.nodes = nodes;
}
