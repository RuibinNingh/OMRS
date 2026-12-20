/** 问题图谱力学：确定性初始布局（固定迭代、与输入顺序无关）＋可续跑的实时模拟（拖拽、绽放）；纯函数，不触碰 DOM。 */

const hash = text => {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) { h ^= text.charCodeAt(i); h = Math.imul(h, 16777619); }
  return (h >>> 0) / 4294967296;
};
const CELL = 168, REPULSE = 720, SPRING = 0.095, GRAVITY = 0.006, GAP = 6;
export const QUESTION_R = 5;
export const problemRadius = degree => Math.round(12 + Math.min(12, Math.sqrt(degree) * 3));
/** 实时模拟：alpha 每帧向 alphaTarget 逼近，低于 ALPHA_MIN 且无拖拽时停；拖拽期间保持 DRAG_ALPHA 的热度。 */
export const ALPHA_MIN = 0.02, ALPHA_DECAY = 0.035, DRAG_ALPHA = 0.3;
const LIVE_RELAX = 0.6;
/** 实时模拟只在拖拽点附近生效：与焦点相距 REACH 时位移约剩六成，焦点的直接关联节点始终全速跟随。 */
const REACH = 220;

function grid(nodes) {
  const cells = new Map();
  for (const n of nodes) {
    const key = Math.floor(n.x / CELL) * 65536 + Math.floor(n.y / CELL);
    if (!cells.has(key)) cells.set(key, []);
    cells.get(key).push(n);
  }
  return cells;
}
function eachNear(cells, n, fn) {
  const cx = Math.floor(n.x / CELL), cy = Math.floor(n.y / CELL);
  for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) {
    const cell = cells.get((cx + dx) * 65536 + cy + dy);
    if (cell) for (const m of cell) if (m.index > n.index) fn(m);
  }
}
const pinned = n => n.fx != null;
function separate(a, b, min, strength) {
  let dx = b.x - a.x, dy = b.y - a.y;
  const d2 = dx * dx + dy * dy;
  if (d2 >= min * min || (pinned(a) && pinned(b))) return;
  let d = Math.sqrt(d2);
  if (d < 0.01) { const t = hash(a.id + b.id) * Math.PI * 2; dx = Math.cos(t); dy = Math.sin(t); d = 1; }
  const push = (min - d) / d * strength;
  const wa = pinned(a) ? 0 : pinned(b) ? 1 : b.mass / (a.mass + b.mass), wb = 1 - wa;
  a.x -= dx * push * wa; a.y -= dy * push * wa; b.x += dx * push * wb; b.y += dy * push * wb;
}
const gapOf = (a, b) => a.r + b.r + (a.kind === 'problem' && b.kind === 'problem' ? GAP * 4 : GAP);
const byIdOrder = (a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0);

/** 一步力学：邻格斥力、关联弹簧、向心；heat∈[0,1] 只限制单步位移，mobility∈[0,1] 缩放单个节点的位移。钉住的节点（fx/fy）不动，但仍对其他节点施力。 */
export function step(nodes, edges, heat, active = nodes) {
  const cells = grid(active);
  for (const n of active) {
    eachNear(cells, n, m => {
      const dx = m.x - n.x, dy = m.y - n.y, d2 = Math.max(dx * dx + dy * dy, 25);
      if (d2 > CELL * CELL) return;
      const f = REPULSE * (n.kind === 'problem' && m.kind === 'problem' ? 8 : 1) / d2;
      n.vx -= dx * f / n.mass; n.vy -= dy * f / n.mass; m.vx += dx * f / m.mass; m.vy += dy * f / m.mass;
    });
  }
  for (const [a, b] of edges) {
    const dx = b.x - a.x, dy = b.y - a.y, d = Math.max(Math.hypot(dx, dy), 0.01), want = a.r + 49;
    const f = (d - want) * SPRING / d;
    a.vx += dx * f / a.mass; a.vy += dy * f / a.mass; b.vx -= dx * f / b.mass; b.vy -= dy * f / b.mass;
  }
  const limit = 4 + 26 * heat;
  for (const n of nodes) {
    if (pinned(n)) { n.x = n.fx; n.y = n.fy; n.vx = 0; n.vy = 0; continue; }
    n.vx -= n.x * GRAVITY; n.vy -= n.y * GRAVITY;
    const v = Math.hypot(n.vx, n.vy), k = (v > limit ? limit / v : 1) * (n.mobility ?? 1);
    n.x += n.vx * k; n.y += n.vy * k; n.vx *= 0.5; n.vy *= 0.5;
  }
}
/** 碰撞分离：重叠的节点按质量反比推开，钉住的节点不被推动。 */
export function relax(nodes, passes = 1, strength = 1) {
  for (let pass = 0; pass < passes; pass++) {
    const cells = grid(nodes);
    for (const n of nodes) eachNear(cells, n, m => separate(n, m, gapOf(n, m), strength));
  }
}

function degrees(links) {
  const degree = new Map();
  for (const [p, q] of links) { degree.set(p, (degree.get(p) || 0) + 1); degree.set(q, (degree.get(q) || 0) + 1); }
  return degree;
}
const massOf = (kind, degree) => (kind === 'problem' ? 3 + degree * 0.5 : 1);

/** 外接框：问题标签按至少 66 半宽、26 高预留。 */
export function boundsOf(nodes) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const n of nodes) {
    const half = n.kind === 'problem' ? Math.max(n.r, 66) : n.r, label = n.kind === 'problem' ? 26 : 0;
    x0 = Math.min(x0, n.x - half); x1 = Math.max(x1, n.x + half);
    y0 = Math.min(y0, n.y - n.r); y1 = Math.max(y1, n.y + n.r + label);
  }
  if (x0 === Infinity) return { x: -100, y: -100, w: 200, h: 200 };
  const pad = 24, w = Math.max(x1 - x0 + pad * 2, 240), h = Math.max(y1 - y0 + pad * 2, 200);
  return { x: Math.round((x0 + x1) / 2 - w / 2), y: Math.round((y0 + y1) / 2 - h / 2), w: Math.round(w), h: Math.round(h) };
}

/**
 * problems:[{id}]，questions:[{question_id}]，links:[[problem_id, question_id]]。
 * 返回 {nodes: Map(id→{x,y,r,kind}), bounds:{x,y,w,h}}；同一输入两次结果一致，与输入顺序无关。
 */
export function* layoutSteps(problems, questions, links, { iterations = 240 } = {}) {
  links = [...links].map(([p, q]) => [p, q]).sort(byIdOrder);
  const degree = degrees(links);
  const ps = [...problems].map(p => p.id).sort();
  const nodes = [], byId = new Map();
  ps.forEach((id, i) => {
    const angle = i * 2.399963 + hash(id) * 0.4, rad = 90 * Math.sqrt(i + 0.5);
    const n = { id, kind: 'problem', x: Math.cos(angle) * rad, y: Math.sin(angle) * rad, r: problemRadius(degree.get(id) || 0), mass: massOf('problem', degree.get(id) || 0) };
    nodes.push(n); byId.set(id, n);
  });
  const owners = new Map();
  for (const [p, q] of links) if (byId.has(p)) { if (!owners.has(q)) owners.set(q, []); owners.get(q).push(byId.get(p)); }
  if (nodes.length >= 4) seedByLinks(nodes, owners);
  [...questions].map(q => q.question_id).sort().forEach(id => {
    const own = owners.get(id) || [];
    const t = hash(id) * Math.PI * 2, spread = own.length > 1 ? 14 : 56 + hash(`r${id}`) * 40;
    const mx = own.length ? own.reduce((a, n) => a + n.x, 0) / own.length : 0;
    const my = own.length ? own.reduce((a, n) => a + n.y, 0) / own.length : 0;
    const n = { id, kind: 'question', x: mx + Math.cos(t) * spread, y: my + Math.sin(t) * spread, r: QUESTION_R, mass: 1 };
    nodes.push(n); byId.set(id, n);
  });
  nodes.forEach((n, i) => { n.index = i; n.vx = 0; n.vy = 0; n.fx = null; n.fy = null; });
  const edges = links.filter(([p, q]) => byId.has(p) && byId.has(q)).map(([p, q]) => [byId.get(p), byId.get(q)]);
  for (let i = 0; i < iterations; i++) { step(nodes, edges, 1 - i / iterations); yield; }
  for (let i = 0; i < 8; i++) { relax(nodes); yield; }
  const result = new Map();
  for (const n of nodes) result.set(n.id, { x: Math.round(n.x * 10) / 10, y: Math.round(n.y * 10) / 10, r: n.r, kind: n.kind });
  return { nodes: result, bounds: boundsOf(result.values()) };
}

export function layout(...args) {
  const iterator = layoutSteps(...args);
  let part;
  do { part = iterator.next(); } while (!part.done);
  return part.value;
}

/** 实时模拟：直接以布局结果里的节点对象为状态（就地改 x/y），重绘时模板读到的就是当前位置。 */
export function simulation(nodeMap, links) {
  const degree = degrees(links);
  const nodes = [...nodeMap.entries()].sort(byIdOrder).map(([id, n], index) => Object.assign(n, {
    id, index, vx: 0, vy: 0, fx: null, fy: null, mass: massOf(n.kind, degree.get(id) || 0),
  }));
  const edges = links.filter(([p, q]) => nodeMap.has(p) && nodeMap.has(q)).map(([p, q]) => [nodeMap.get(p), nodeMap.get(q)]);
  return { nodes, edges, byId: nodeMap, alpha: 0, alphaTarget: 0, focus: null, near: new Set() };
}
/** 设定拖拽焦点：焦点及其直接关联节点全速移动，其余按距离衰减。 */
export function focus(sim, node) {
  sim.focus = node;
  sim.near = new Set(node ? [node] : []);
  if (node) for (const [a, b] of sim.edges) { if (a === node) sim.near.add(b); if (b === node) sim.near.add(a); }
}
/** 推进一帧，返回是否还要继续。 */
export function advance(sim) {
  sim.alpha += (sim.alphaTarget - sim.alpha) * ALPHA_DECAY;
  const f = sim.focus;
  for (const n of sim.nodes) {
    n.mobility = !f || sim.near.has(n) ? 1 : Math.exp(-((n.x - f.x) ** 2 + (n.y - f.y) ** 2) / (2 * REACH * REACH));
  }
  // 大图只有焦点周围和直接邻居参与斥力与碰撞，远处仍保留弹簧的边界约束。
  const active = sim.nodes.length > 400 ? sim.nodes.filter(n => {
    if (n.mobility >= 0.01) return true;
    n.mobility = 0; return false;
  }) : sim.nodes;
  step(sim.nodes, sim.edges, sim.alpha, active);
  relax(active, 1, LIVE_RELAX);
  return sim.alpha >= ALPHA_MIN || sim.alphaTarget > 0;
}

const easeOutBack = t => { const c = 1.4; return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2; };
/** 绽放：节点从中心收拢处按距离由内向外依次弹出，结束时精确落回布局位置。 */
export function bloomStart(sim, center, scale = 0.25) {
  let far = 1;
  for (const n of sim.nodes) far = Math.max(far, Math.hypot(n.x - center.x, n.y - center.y));
  for (const n of sim.nodes) {
    // 绽放起点始终是布局坐标，不能与渲染器每帧写入的屏幕坐标 sx、sy 共用。
    n.tx = n.x; n.ty = n.y;
    n.fromX = center.x + (n.x - center.x) * scale; n.fromY = center.y + (n.y - center.y) * scale;
    n.delay = Math.hypot(n.x - center.x, n.y - center.y) / far * 0.35;
    n.x = n.fromX; n.y = n.fromY;
  }
}
export function bloomAt(sim, t) {
  for (const n of sim.nodes) {
    const local = Math.min(1, Math.max(0, (t - n.delay) / 0.65)), e = local >= 1 ? 1 : easeOutBack(local);
    n.x = local >= 1 ? n.tx : n.fromX + (n.tx - n.fromX) * e;
    n.y = local >= 1 ? n.ty : n.fromY + (n.ty - n.fromY) * e;
  }
  return t < 1;
}

/** 按共享题形成的邻接关系平滑初始坐标，减少螺旋初值带来的长边和交叉。
 * 每轮去中心、正交化并归一化，避免点全部缩到中心或退化到一条线。
 */
function seedByLinks(nodes, owners) {
  const groups = [...owners.values()].filter(group => group.length > 1);
  if (groups.length < 3) return;
  const weights = new Map(nodes.map(n => [n, 0]));
  for (const group of groups) for (const n of group) weights.set(n, weights.get(n) + 1);
  const active = nodes.filter(n => weights.get(n));
  if (active.length < 4) return;
  const scale = Math.sqrt(active.length) * 70;
  // 问题多时多走几层邻居，减少横跨整个画布、每帧都要重新描画的长边。
  const rounds = Math.min(48, Math.max(14, Math.round(active.length / 10)));
  for (let i = 0; i < rounds; i++) {
    for (const n of active) { n.dx = n.x; n.dy = n.y; }
    for (const group of groups) {
      let x = 0, y = 0;
      for (const n of group) { x += n.x; y += n.y; }
      for (const n of group) {
        n.dx += x / group.length / weights.get(n); n.dy += y / group.length / weights.get(n);
      }
    }
    const mx = active.reduce((a, n) => a + n.dx, 0) / active.length;
    const my = active.reduce((a, n) => a + n.dy, 0) / active.length;
    let xx = 0, xy = 0, yy = 0;
    for (const n of active) { n.dx -= mx; n.dy -= my; xx += n.dx ** 2; xy += n.dx * n.dy; }
    if (xx < 0.01) return;
    for (const n of active) { n.dy -= n.dx * xy / xx; yy += n.dy ** 2; }
    if (yy < 0.01) return;
    for (const n of active) {
      n.x = n.dx * scale * Math.sqrt(active.length / xx);
      n.y = n.dy * scale * Math.sqrt(active.length / yy);
    }
  }
}
