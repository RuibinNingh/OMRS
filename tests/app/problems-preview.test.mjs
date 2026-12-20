import test from 'node:test';
import assert from 'node:assert/strict';
import { placeCard, issueIndex } from '../../assets/app/features/problems/preview.js';
import { previewView } from '../../assets/app/features/problems/preview-view.js';

test('浮窗留在画布内并优先放在相邻节点少的一侧', () => {
  const center = { sx: 400, sy: 240, radius: 6 };
  const crowd = [center, ...Array.from({ length: 12 }, (_, i) => ({ sx: 500, sy: 160 + i * 10, kind: 'problem' }))];
  const at = placeCard(center, crowd, 800, 480, 288, 390);
  assert.ok(at.x < center.sx && at.x + 288 < center.sx);
  for (const sx of [-800, 20, 780, 1300]) for (const sy of [0, 455, 740]) {
    const p = placeCard({ sx, sy, radius: 12 }, crowd, 800, 480, 288, 390);
    assert.ok(p.x >= 8 && p.y >= 8 && p.x <= 504 && p.y <= 82);
  }
});

test('首次选可读题，从共享题进入保留原题，空关联合法', () => {
  const questions = [false, true, true].map((available, i) => ({ question_id: 'OP-' + i, available }));
  assert.equal(issueIndex(questions), 1);
  assert.equal(issueIndex(questions, 'OP-2'), 2);
  assert.equal(issueIndex(questions, 'OP-9'), 1);
  assert.equal(issueIndex([]), 0);
});

test('图谱标题不改写，悬停预览显示全文且只渲染安全标记', () => {
  const title = '不要改写已有超长问题标题'.repeat(7);
  const out = String(previewView({ trail: [] }, { id: 'a', problem: { title, description_md: '<script>bad()</script>' },
    mode: 'float', transient: true, questions: [], index: 0 }));
  assert.ok(out.includes(title));
  assert.ok(!out.includes('<script>'));
  assert.match(out, /还没有关联题目/);
  assert.match(out, /固定到侧栏/);
});
