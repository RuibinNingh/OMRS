import test from 'node:test';
import assert from 'node:assert/strict';
import { tone, progressText, importanceText } from '../../assets/app/domain/problems.js';
import { layout, simulation, advance, focus, bloomStart, bloomAt, DRAG_ALPHA } from '../../assets/app/features/problems/graph-layout.js';
import { zoomAt, neighbors, ZOOM_MAX } from '../../assets/app/features/problems/graph-control.js';

const { visibleGraph, graphView } = await import('../../assets/app/features/problems/graph-view.js');
const { createWorkspace } = await import('../../assets/app/features/problems/store.js');

const progress = (killed, total, importance = 'low') => ({ killed, total, suspected_resolved: total > 0 && killed === total, wrong_30d: 0, importance: total > 0 && killed === total ? null : importance });
const sample = () => {
  const problems = Array.from({ length: 12 }, (_, i) => ({ id: `PRB-${String(i).padStart(2, '0')}`, title: `问题${i}`, status: 'working', progress: progress(i % 3, 3, ['high', 'medium', 'low'][i % 3]) }));
  const questions = Array.from({ length: 40 }, (_, i) => ({ question_id: `OP-${100 + i}`, uid: `U${i}`, killed: i % 2 === 0, available: i !== 7 }));
  const links = [];
  problems.forEach((p, i) => { for (let k = 0; k < 4; k++) links.push([p.id, questions[(i * 3 + k) % 40].question_id]); });
  return { problems, questions, links, total: problems.length, truncated: false };
};

test('颜色优先级：已解决／搁置为已结束，其次全部击杀为疑似解决，其余取重要程度', () => {
  assert.equal(tone({ status: 'resolved', progress: progress(3, 3) }), 'quiet');
  assert.equal(tone({ status: 'parked', progress: progress(0, 3, 'high') }), 'quiet');
  assert.equal(tone({ status: 'working', progress: progress(3, 3) }), 'suspect');
  assert.equal(tone({ status: 'analyzing', progress: progress(1, 3, 'high') }), 'high');
  assert.equal(tone({ status: 'analyzing', progress: progress(0, 0, 'low') }), 'low');
  assert.equal(tone({ status: 'analyzing' }), 'low');
  assert.equal(progressText({ progress: progress(2, 3) }), '击杀 2/3');
  assert.equal(progressText({ progress: progress(3, 3) }), '疑似解决 · 3/3');
  assert.equal(progressText({ progress: progress(0, 0) }), '未关联题目');
  assert.equal(progressText({ question_count: 2, progress: progress(0, 0) }), '题目均不可用');
});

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

test('重要程度文案带分数，疑似解决与已结束没有分数', () => {
  assert.equal(importanceText({ progress: { ...progress(1, 3, 'high'), score: 72 } }), '重要 · 72分');
  assert.equal(importanceText({ progress: { ...progress(3, 3), score: null } }), '');
  assert.equal(importanceText({ progress: progress(1, 3) }), '');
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

test('图例过滤隐藏问题，只连着被隐藏问题的题目一并隐藏，共享题保留', () => {
  const data = { problems: [{ id: 'A', status: 'resolved', progress: progress(1, 1) }, { id: 'B', status: 'working', progress: progress(0, 2, 'high') }],
    questions: [{ question_id: 'q1' }, { question_id: 'q2' }, { question_id: 'q3' }], links: [['A', 'q1'], ['A', 'q2'], ['B', 'q2'], ['B', 'q3']] };
  const v = visibleGraph(data, new Set(['quiet']));
  assert.deepEqual(v.problems.map(p => p.id), ['B']);
  assert.deepEqual(v.questions.map(q => q.question_id), ['q2', 'q3']);
  assert.deepEqual(v.links, [['B', 'q2'], ['B', 'q3']]);
  assert.equal(visibleGraph(data, new Set()).questions.length, 3);
  assert.deepEqual([...neighbors(data.links, 'q2')].sort(), ['A', 'B', 'q2']);
});

test('缩放以给定点为中心并限制范围', () => {
  const z = zoomAt({ x: 0, y: 0, k: 1 }, 2, 100, 50);
  assert.deepEqual(z, { x: -100, y: -50, k: 2 });
  assert.equal(zoomAt({ x: 0, y: 0, k: 3 }, 10, 0, 0).k, ZOOM_MAX);
});

test('图谱视图只画问题—题目边，题目节点按击杀与可用状态区分', () => {
  const s = { ...sample(), graph: sample(), hidden: new Set(), zoom: { x: 0, y: 0, k: 1 }, query: '', busy: false, graphLoading: false, graphError: '', detail: null };
  const out = String(graphView(s, () => ''));
  const edges = [...out.matchAll(/<line data-key="e-([^"]+)-(OP-\d+)"/g)];
  assert.equal(edges.length, s.graph.links.length);
  assert.ok(edges.every(([, p]) => p.startsWith('PRB-')));
  assert.match(out, /data-state="off"/);
  assert.match(out, /data-state="killed"/);
  assert.match(out, /aria-pressed="true"/);
});

test('图谱请求按代次接收，失败保留上次图谱', async () => {
  const pending = [];
  const m = createWorkspace(() => {}, { read: path => new Promise((resolve, reject) => pending.push({ path, resolve, reject })) });
  m.s.query = '变号'; m.s.filter = 'working';
  const first = m.loadGraph();
  const second = m.loadGraph();
  assert.match(pending[0].path, /^\/api\/problems\/graph\?query=%E5%8F%98%E5%8F%B7&status=working$/);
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
