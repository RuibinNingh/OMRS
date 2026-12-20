/** Canvas 只画点线，文字与按键焦点由独立图层提供。 */
import { projection } from './graph-model.js';
import { createLabels } from './graph-labels.js';

function palette(surface) {
  const css = getComputedStyle(surface);
  return Object.fromEntries(['problem', 'question', 'shared', 'focus', 'edge', 'canvas', 'halo']
    .map(name => [name, css.getPropertyValue('--prb-' + name).trim()]));
}
function circle(ctx, n, r = n.radius) {
  ctx.beginPath();
  ctx.arc(n.sx, n.sy, r, 0, 2 * Math.PI);
}
function dot(ctx, n, color, active, highlighted) {
  const primary = n.kind === 'problem', hollow = n.off || !primary && n.degree > 1;
  const ink = highlighted ? color.focus : primary ? color.problem : hollow ? color.shared : color.question;
  if (active) {
    circle(ctx, n, n.radius + 8); ctx.fillStyle = color.halo; ctx.fill();
    circle(ctx, n, n.radius + 4); ctx.lineWidth = 1.5; ctx.strokeStyle = color.focus; ctx.stroke();
  }
  circle(ctx, n);
  ctx.fillStyle = hollow ? color.canvas : ink;
  ctx.fill();
  if (!hollow && !primary) return;
  if (n.off) ctx.setLineDash([2, 2]);
  ctx.strokeStyle = hollow ? ink : color.canvas;
  ctx.lineWidth = n.off ? 1.5 : primary ? 1.6 : Math.max(1.4, n.radius * 0.65);
  ctx.stroke();
  if (n.off) ctx.setLineDash([]);
}

export function createRenderer(surface, sim) {
  const canvas = surface.querySelector('canvas'), ctx = canvas.getContext('2d');
  const labels = createLabels(surface.querySelector('.prb-labels'), sim);
  let width = 0, height = 0, pixelRatio = 0, color = palette(surface);
  let controls, countBottom;
  const resize = () => {
    width = surface.clientWidth; height = surface.clientHeight;
    // 仅在画布尺寸变化时测量浮在上面的工具，手机展开预览时下方控件会隐藏。
    controls = [...surface.parentElement.querySelectorAll('.prb-counts,.prb-graph-settings,.prb-zoom,.prb-bottom-tools')]
      .filter(el => el.offsetWidth).map(el => ({ x: el.offsetLeft - 5, y: el.offsetTop - 5, w: el.offsetWidth + 10, h: el.offsetHeight + 10 }));
    const counts = surface.parentElement.querySelector('.prb-counts');
    countBottom = counts.offsetTop + counts.offsetHeight + 5;
    pixelRatio = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * pixelRatio); canvas.height = Math.round(height * pixelRatio);
    ctx.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
  };
  resize();
  const project = (bounds, zoom, w = width, h = height) => projection(bounds, w, h, zoom, countBottom);
  const draw = (bounds, zoom, prefs, current, moving) => {
    if (pixelRatio !== window.devicePixelRatio) resize();
    const view = project(bounds, zoom);
    const near = sim.adjacency.get(current);
    ctx.clearRect(0, 0, width, height);
    // 超密集全图允许继续缩小圆点。触摸命中仍按实际距离取最近的节点。
    const dense = sim.nodes.length > 1000;
    const factor = Math.min(1.5, Math.max(dense ? 0.28 : 0.45, Math.sqrt(view.scale))) * prefs.size;
    for (const n of sim.nodes) {
      n.sx = view.x + n.x * view.sx; n.sy = view.y + n.y * view.sy;
      const base = n.kind === 'problem' ? n.r * 0.63 : n.degree > 1 || n.off ? 5.2 : 4.6;
      n.radius = Math.max(dense ? 1.6 : 2, base * factor) + (current === n.id ? 1.5 : 0);
    }
    const edges = (hot) => {
      ctx.globalAlpha = current && !hot ? 0.57 : 1;
      ctx.beginPath(); ctx.lineWidth = (hot ? 1.9 : 1.1) * prefs.line;
      ctx.strokeStyle = hot ? color.focus : color.edge;
      // 分段描边，避免密集交叉路径让浏览器对整张图做一次昂贵的抗锯齿计算。
      let count = 0;
      for (const [a, b] of sim.edges) {
        if (hot !== (a.id === current || b.id === current)) continue;
        ctx.moveTo(a.sx, a.sy); ctx.lineTo(b.sx, b.sy);
        if (++count % 8 === 0) { ctx.stroke(); ctx.beginPath(); }
      }
      ctx.stroke();
    };
    edges(false);
    if (current) edges(true);
    for (const n of sim.nodes) {
      if (n.sx < -40 || n.sy < -40 || n.sx > width + 40 || n.sy > height + 40 || current === n.id) continue;
      const related = near?.has(n.id);
      ctx.globalAlpha = current && !related ? 0.72 : 1;
      dot(ctx, n, color, false, related);
    }
    ctx.globalAlpha = 1;
    const center = sim.byId.get(current);
    if (center) dot(ctx, center, color, true, true);
    labels.draw({ width, height, zoom, prefs, current, near, moving, controls });
    return view;
  };
  const hit = (x, y, touch) => {
    let closest = null, label = null, best = Infinity;
    for (const n of sim.nodes) {
      const dx = n.sx - x, dy = n.sy - y, d2 = dx * dx + dy * dy;
      const r = Math.max(touch ? 19 : 10, n.radius + 4);
      if (d2 < best && d2 <= r * r) { best = d2; closest = n; }
      const rect = n.rect;
      if (rect && x >= rect.x && x <= rect.x + rect.w && y >= rect.y && y <= rect.y + rect.h) label = n;
    }
    return closest || label;
  };
  return { draw, hit, resize, project, order: labels.order, focus: labels.focus, theme() { color = palette(surface); } };
}
