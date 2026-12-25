import test from 'node:test';
import assert from 'node:assert/strict';
import { diffText, diffUseful, diffList, tokenize } from '../../assets/app/features/ai-review/diff.js';
import { queueGroups, visualOrder, groupOf } from '../../assets/app/features/ai-review/queue-groups.js';
import { canvasView } from '../../assets/app/domain/image-crop/process-canvas.js';
import { fullBox } from '../../assets/app/features/ai-review/drafts-canvas.js';
import { focusView } from '../../assets/app/features/ai-review/focus-view.js';
import { suggestion } from '../../assets/app/features/ai-review/change-view.js';

const join = parts => parts.map(part => `${part.op}:${part.text}`).join('|');

test('原文差异：中文按字、LaTeX 命令整体比较，删除排在新增之前', () => {
  assert.deepEqual(tokenize('求 \\frac12'), ['求', ' ', '\\frac', '12']);
  assert.equal(join(diffText('掷两枚骰子', '同时掷两枚均匀骰子')), 'ins:同时|eq:掷两枚|ins:均匀|eq:骰子');
  assert.equal(join(diffText('$\\alpha$', '$\\beta$')), 'eq:$|del:\\alpha|ins:\\beta|eq:$');
  assert.equal(join(diffText('相同', '相同')), 'eq:相同');
});

test('相同部分太少时不使用逐词差异；超长输入首尾裁剪后整体替换', () => {
  assert.equal(diffUseful(diffText('$\\frac45$', '第二象限余弦为负，所以结果是负五分之四。')), false);
  assert.equal(diffUseful(diffText('掷两枚骰子，点数和为 7', '同时掷两枚均匀骰子，点数和为 7')), true);
  const long = 'x'.repeat(800), other = 'y'.repeat(800);
  assert.equal(join(diffText(`头${long}尾`, `头${other}尾`)), `eq:头|del:${long}|ins:${other}|eq:尾`);
});

test('列表差异保留、移除、新增三类且保持原顺序', () => {
  assert.equal(join(diffList(['导数', '函数'], ['函数', '极值'])), 'del:导数|eq:函数|ins:极值');
  assert.equal(join(diffList(null, ['新增'])), 'ins:新增');
});

test('待审核按新题录入、题库修改、其他写入分组，键盘顺序与分组一致', () => {
  const items = [{ id: 'op1', kind: 'operation', type: 'question' }, { id: 'd1', kind: 'draft' },
    { id: 'op2', kind: 'operation', type: 'feedback' }, { id: 'op3', kind: 'operation', tool: 'commit_draft', type: 'draft' }];
  assert.deepEqual(queueGroups(items).map(group => [group.key, group.items.map(item => item.id)]),
    [['entry', ['d1', 'op3']], ['question', ['op1']], ['other', ['op2']]]);
  assert.deepEqual(visualOrder(items, 'pending').map(item => item.id), ['d1', 'op3', 'op1', 'op2']);
  assert.deepEqual(visualOrder(items, 'records').map(item => item.id), ['op1', 'd1', 'op2', 'op3']);
  assert.equal(groupOf({ kind: 'operation', type: 'board' }), 'other');
});

test('整图正文框渲染为被动底框：不带 data-rid、不出控制点，在图上拖动即为新框', () => {
  const item = { id: 'sha', width: 100, height: 200, regions: [
    { id: 'blk_full', role: 'question', x: 0, y: 0, w: 1, h: 1, target: 'body' },
    { id: 'blk_part', role: 'answer', x: .1, y: .5, w: .5, h: .2, target: 'body' }] };
  const markup = String(canvasView(item, 'blk_full', 400, { passive: region => region.target === 'body' && fullBox(region), imageUrl: () => '/x' }));
  assert.doesNotMatch(markup, /data-rid="blk_full"/);
  assert.match(markup, /crp-box is-passive/);
  assert.match(markup, /题目 · 整图/);
  assert.match(markup, /data-rid="blk_part"/);
  assert.equal(fullBox({ x: 0, y: 0, w: 1, h: 1 }), true);
  assert.equal(fullBox({ x: 0, y: 0, w: .9, h: 1 }), false);
  assert.equal(fullBox(null), false);
});

const pendingUpdate = edited => ({
  item: { id: 'op', kind: 'operation', tool: 'propose_question_update', type: 'question', status: 'pending_confirmation', revision: 1,
    preview: { title: '修改题目 Q1', changes: [
      { field: 'answer_text', label: '答案解析', before: '掷两枚骰子', after: '同时掷两枚均匀骰子', kind: 'text' },
      { field: 'note', label: '补充备注', before: '', after: 'AI 备注', kind: 'text' }] },
    payload: { patch: { answer_text: '同时掷两枚均匀骰子', note: 'AI 备注' } },
    editable_fields: ['answer_text', 'note'],
    original_payload: { patch: { answer_text: '同时掷两枚均匀骰子', note: 'AI 备注' } }, actor: {} },
  original: { answer_text: '同时掷两枚均匀骰子', note: 'AI 备注' }, edited, editing: true, error: '', dirty: JSON.stringify(edited.note) !== '"AI 备注"',
});

test('逐字段卡片：行内差异、不采纳状态、保存并同意与恢复 AI 建议', () => {
  const proposed = String(focusView(pendingUpdate({ answer_text: '同时掷两枚均匀骰子', note: 'AI 备注' })));
  assert.match(proposed, /<h2>要这样改答案解析吗？<\/h2>/);
  assert.match(proposed, /<ins>同时<\/ins>/);
  assert.match(proposed, /data-action="ai-review.fieldReject" data-arg="note"/);
  assert.match(proposed, /同意修改/);
  const kept = String(focusView(pendingUpdate({ answer_text: '同时掷两枚均匀骰子', note: '' })));
  assert.match(kept, /data-field="note" data-state="kept"/);
  assert.match(kept, /不采纳 · 保持原值/);
  assert.match(kept, /data-action="ai-review.fieldRestore" data-arg="note"/);
  assert.match(kept, /保存并同意修改/);
  assert.equal(suggestion(pendingUpdate({}).item, 'note'), 'AI 备注');
  assert.equal(suggestion(pendingUpdate({}).item, 'labels'), undefined);
});
