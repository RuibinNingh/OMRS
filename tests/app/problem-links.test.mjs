import test from 'node:test';
import assert from 'node:assert/strict';
import { draftLinks } from '../../assets/app/features/problems/link-picker.js';
import { updatePositions } from '../../assets/app/features/problems/graph-motion.js';

const a = { id: '甲', revision: 1 }, b = { id: '乙', revision: 2 };
const q0 = { question_id: 'OP-0' }, q1 = { question_id: 'OP-1' };

test('问题侧增删合并为一个版本，重新勾选恢复原状', () => {
  const state = draftLinks({ problem: a, questions: [q0] });
  state.toggle(q0, false); state.toggle(q1, true);
  assert.deepEqual(state.payload(), { items: [{ id: a.id, expected_revision: 1, add: ['OP-1'], remove: ['OP-0'] }] });
  state.toggle(q0, true); state.toggle(q1, false);
  assert.deepEqual(state.payload(), { items: [] });
});
test('题目侧修改多个问题保留不同版本，翻页遇到更新版本不自动绕过冲突', () => {
  const state = draftLinks({ question: q0, problems: [a] });
  state.toggle({ ...a, revision: 8 }, false);
  state.toggle(b, true);
  assert.deepEqual(state.payload().items, [
    { id: '甲', expected_revision: 1, add: [], remove: ['OP-0'] },
    { id: '乙', expected_revision: 2, add: ['OP-0'], remove: [] },
  ]);
});
test('按变更条数限制一百条，取消勾选后可以继续', () => {
  const state = draftLinks({ problem: a, questions: [] });
  for (let i = 0; i < 100; i++) assert.ok(state.toggle({ question_id: 'OP-' + i }, true));
  assert.equal(state.toggle({ question_id: 'OP-100' }, true), false);
  state.toggle(q0, false);
  assert.ok(state.toggle({ question_id: 'OP-100' }, true));
  assert.equal(state.payload().items[0].add.length, 100);
});
test('局部更新保留现有节点、固定与缩放，只在近邻处放置新增题目', () => {
  const saved = { zoom: { k: 3, x: 10, y: -60 }, nodes: new Map([
    [a.id, { x: 50, y: 20, pinned: true }], ['OP-0', { x: 70, y: 40 }],
  ]), bounds: { x: -200, y: -200, w: 400, h: 400 } };
  updatePositions(saved, { problems: [{ ...a, question_count: 1 }], questions: [q1], links: [[a.id, q1.question_id]] });
  assert.equal(saved.nodes.get(a.id).x, 50);
  assert.equal(saved.nodes.get(a.id).pinned, true);
  assert.equal(saved.nodes.has('OP-0'), false);
  assert.ok(Math.abs(saved.nodes.get('OP-1').x - 50) < 115);
  assert.deepEqual(saved.zoom, { k: 3, x: 10, y: -60 });
});
