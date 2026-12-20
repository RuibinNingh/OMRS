import test from 'node:test';
import assert from 'node:assert/strict';
import { layout, layoutSteps, simulation, advance, focus, bloomStart, bloomAt, DRAG_ALPHA } from '../../assets/app/features/problems/graph-layout.js';
import { projection, zoomAt, adjacent, ZOOM_MAX, preferences, visibleGraph } from '../../assets/app/features/problems/graph-model.js';
import { shorten } from '../../assets/app/features/problems/graph-labels.js';

const { graphView } = await import('../../assets/app/features/problems/graph-view.js');
const { createWorkspace } = await import('../../assets/app/features/problems/store.js');

const progress = (killed, total, importance = 'low') => ({ killed, total, suspected_resolved: total > 0 && killed === total, wrong_30d: 0, importance: total > 0 && killed === total ? null : importance });
const sample = () => {
  const problems = Array.from({ length: 12 }, (_, i) => ({ id: `PRB-${String(i).padStart(2, '0')}`, title: `问题${i}`, status: 'working', progress: progress(i % 3, 3, ['high', 'medium', 'low'][i % 3]) }));
  const questions = Array.from({ length: 40 }, (_, i) => ({ question_id: `OP-${100 + i}`, uid: `U${i}`, killed: i % 2 === 0, available: i !== 7 }));
  const links = [];
  problems.forEach((p, i) => { for (let k = 0; k < 4; k++) links.push([p.id, questions[(i * 3 + k) % 40].question_id]); });
  return { problems, questions, links, total: problems.length, truncated: false };
};

test('布局确定且与输入顺序无关，问题节点互不重叠，任意节点不重合', () => {
  const g = sample();
  const a = layout(g.problems, g.questions, g.links);
  const b = layout([...g.problems].reverse(), [...g.questions].reverse(), [...g.links].reverse());
  assert.deepEqual([...a.nodes.entries()].sort(), [...b.nodes.entries()].sort());
  assert.deepEqual(a.bounds, b.bounds);
  const nodes = [...a.nodes.values()];
  for (let i = 0; i < nodes.length; i++) for (let j = i + 1; j < nodes.length; j++) {
    const d = Math.hypot(nodes[i].x - nodes[j].x, nodes[i].y - nodes[j].y);
    assert.ok(d >= nodes[i].r + nodes[j].r - 0.5, `节点重叠 ${i} ${j}`);
  }
  for (const n of nodes) assert.ok(n.x - n.r >= a.bounds.x && n.y - n.r >= a.bounds.y && n.x + n.r <= a.bounds.x + a.bounds.w && n.y + n.r <= a.bounds.y + a.bounds.h);
  assert.deepEqual(layout([], [], []).nodes.size, 0);
});

test('实时模拟：拖住问题，关联题跟随，远处节点几乎不动，松手后冷却停止', () => {
  const g = sample();
  const placed = layout(g.problems, g.questions, g.links);
  const sim = simulation(placed.nodes, g.links);
  const before = new Map(sim.nodes.map(n => [n.id, { x: n.x, y: n.y }]));
  const held = sim.byId.get('PRB-00');
  const own = g.links.filter(([p]) => p === 'PRB-00').map(([, q]) => q);
  const solo = own.find(q => g.links.filter(([, x]) => x === q).length === 1);
  const far = sim.nodes.reduce((best, n) => (Math.hypot(n.x - held.x, n.y - held.y) > Math.hypot(best.x - held.x, best.y - held.y) ? n : best));
  focus(sim, held);
  held.fx = held.x + 150; held.fy = held.y;
  sim.alphaTarget = DRAG_ALPHA; sim.alpha = 0.1;
  for (let i = 0; i < 90; i++) assert.equal(advance(sim), true);
  const moved = id => Math.hypot(sim.byId.get(id).x - before.get(id).x, sim.byId.get(id).y - before.get(id).y);
  assert.equal(held.x, before.get('PRB-00').x + 150);
  assert.ok(moved(solo) > 60, `独占的关联题应跟随，实际 ${moved(solo)}`);
  assert.ok(moved(far.id) < 5, `远处节点应基本不动，实际 ${moved(far.id)}`);
  held.fx = null; held.fy = null; sim.alphaTarget = 0;
  let frames = 0;
  while (advance(sim)) frames++;
  assert.ok(frames > 10 && frames < 200, `冷却帧数 ${frames}`);
});

test('绽放从中心收拢处出发，结束时精确落回布局位置', () => {
  const g = sample();
  const placed = layout(g.problems, g.questions, g.links);
  const target = new Map([...placed.nodes].map(([id, n]) => [id, { x: n.x, y: n.y }]));
  const sim = simulation(placed.nodes, g.links);
  bloomStart(sim, { x: 0, y: 0 });
  assert.ok(sim.nodes.every(n => Math.hypot(n.x, n.y) <= Math.hypot(target.get(n.id).x, target.get(n.id).y) * 0.25 + 1e-9));
  assert.equal(bloomAt(sim, 0.5), true);
  assert.equal(bloomAt(sim, 1), false);
  for (const n of sim.nodes) assert.deepEqual({ x: n.x, y: n.y }, target.get(n.id));
});

test('画布每帧回写屏幕坐标不改变绽放轨迹', () => {
  const g = sample();
  const placed = layout(g.problems, g.questions, g.links);
  const sim = simulation(placed.nodes, g.links);
  const center = { x: placed.bounds.x + placed.bounds.w / 2, y: placed.bounds.y + placed.bounds.h / 2 };
  bloomStart(sim, center, 0.68);
  for (let i = 0; i <= 36; i++) {
    bloomAt(sim, i / 36);
    for (const n of sim.nodes) {
      const target = Math.hypot(n.tx - center.x, n.ty - center.y);
      assert.ok(Math.hypot(n.x - center.x, n.y - center.y) <= target * 1.05 + 1e-8);
      n.sx = n.x * 1.65 + 680;
      n.sy = n.y * 1.65 + 400;
    }
  }
});

test('选中共享题时只高亮直接相邻的问题', () => {
  assert.deepEqual([...adjacent([['A', 'q1'], ['A', 'q2'], ['B', 'q2']]).get('q2')].sort(), ['A', 'B']);
});

test('适应画布时给多行数量提示留出空间，缩放仍保持焦点', () => {
  const bounds = { x: -300, y: -400, w: 600, h: 800 };
  const initial = { x: 0, y: 0, k: 1 };
  const a = projection(bounds, 356, 592, initial, 78);
  assert.ok(Math.abs(a.y + bounds.y * a.sy - 78) < 1e-6);
  const anchor = { x: 143, y: 250 };
  const b = projection(bounds, 356, 592, zoomAt(initial, 1.6, anchor.x - 178, anchor.y - 296), 78);
  assert.ok(Math.abs((anchor.y - a.y) / a.sy - (anchor.y - b.y) / b.sy) < 1e-6);
});

test('缩放以给定点为中心并限制范围', () => {
  const z = zoomAt({ x: 0, y: 0, k: 1 }, 2, 100, 50);
  assert.deepEqual(z, { x: -100, y: -50, k: 2 });
  assert.equal(zoomAt({ x: 0, y: 0, k: 3 }, 10, 0, 0).k, ZOOM_MAX);
});

test('画布独立于控件，标明显示范围，不展示进度', () => {
  const s = { graph: { ...sample(), total: 600, truncated: true }, prefs: preferences(), busy: false, graphLoading: false };
  const out = String(graphView(s, () => ''));
  assert.match(out, /<canvas/);
  assert.match(out, /data-morph="skip"/);
  assert.match(out, /共 600 个/);
  assert.match(out, /共享题/);
  assert.doesNotMatch(out, /击杀|处理中|重要程度|疑似解决|data-tone/);
});

test('局部图只看共享题时保留独立问题和普通中心', () => {
  const data = { ...sample(), center: 'OP-100' };
  data.questions[3].problem_count = 2;
  const g = visibleGraph(data, true);
  assert.deepEqual(g.questions.map(q => q.question_id), ['OP-100', 'OP-103']);
  assert.equal(g.problems.length, 12);
  assert.equal(g.links.length, 3);
  assert.equal(preferences({ line: 20, preview: '<>', pin: 'y' }).line, 1.8);
  assert.equal(preferences({ preview: '<>' }).preview, 'side');
  assert.equal(shorten('题😀长标题', 4, t => [...t].length), '题😀长…');
});

test('图谱请求按代次接收，失败保留上次图谱', async () => {
  const pending = [];
  const m = createWorkspace(() => {}, { read: path => new Promise((resolve, reject) => pending.push({ path, resolve, reject })) });
  m.s.query = '变号'; m.s.filter = 'working';
  const first = m.loadGraph();
  const second = m.loadGraph();
  assert.match(pending[0].path, /light=1/);
  assert.doesNotMatch(pending[0].path, /status=/);
  pending[1].resolve({ problems: [{ id: 'new' }], questions: [], links: [] });
  pending[0].resolve({ problems: [{ id: 'old' }], questions: [], links: [] });
  await Promise.all([first, second]);
  assert.equal(m.s.graph.problems[0].id, 'new');
  const third = m.loadGraph();
  pending[2].reject(new Error('网络中断'));
  await third;
  assert.equal(m.s.graph.problems[0].id, 'new');
  assert.equal(m.s.graphError, '网络中断');
});

test('分帧回退和 Worker 的计算结果完全相同', () => {
  const { problems, questions, links } = sample();
  const iterator = layoutSteps(problems, questions, links);
  let slices = 0, part;
  do { slices++; part = iterator.next(); } while (!part.done);
  assert.ok(slices > 200);
  assert.deepEqual(part.value, layout(problems, questions, links));
});
