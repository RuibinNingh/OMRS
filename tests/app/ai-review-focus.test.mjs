import test from 'node:test';
import assert from 'node:assert/strict';
import { focusSpec, questionTargets, visibleChanges, fieldLabel } from '../../assets/app/features/ai-review/focus-spec.js';
import { focusView } from '../../assets/app/features/ai-review/focus-view.js';
import { reviewView } from '../../assets/app/features/ai-review/view.js';
import { marked, excerpt } from '../../assets/app/features/ai-review/compare-view.js';
import { installReviewNotice, noticeText } from '../../assets/app/domain/review-notice.js';
import { createBus } from '../../assets/app/core/bus.js';

const op = (tool, extra = {}) => ({ id: 'op_1', kind: 'operation', tool, type: 'question', source: 'mcp', status: 'pending_confirmation', revision: 1,
  label: '操作', preview: {}, payload: {}, actor: {}, ...extra });
const state = (item, extra = {}) => ({ view: 'pending', items: [], loaded: true, item, selectedId: item?.id || null, original: {}, edited: {}, error: '', note: '',
  source: '', type: '', range: '', questions: new Map(), ...extra });
const click = name => new RegExp(`data-action="ai-review.${name}"`);

test('每类请求用一句问话开头，不露出内部字段名和工具名', () => {
  const update = op('propose_question_update', { preview: { changes: [{ field: 'answer_text', before: '1', after: '2' }, { field: 'labels', before: [], after: ['重要'] }], reason: '算错' } });
  assert.deepEqual([focusSpec(update).title, focusSpec(update).why, focusSpec(update).yes], ['要这样改答案解析吗？', '理由：算错', '同意修改']);
  assert.equal(focusSpec(op('record_feedback', { preview: { items: [{}, {}], user_statement: '都对' } })).title, '这 2 道题的对错记对了吗？');
  assert.equal(focusSpec(op('record_feedback', { preview: { items: [{}], user_statement: '都对' } })).why, '你说：“都对”');
  assert.equal(focusSpec(op('constructor', { label: '新工具' })).title, '要新工具吗？');
  assert.equal(fieldLabel({ field: 'question_id', label: 'question_id' }), '关联题目');
  assert.deepEqual(visibleChanges({ preview: { changes: [{ field: 'question_id', before: '', after: 'Q' }, { field: 'title', before: 'a', after: 'a' }, { field: 'title', before: 'a', after: 'b' }] } }).length, 1);
});

test('停用题目时显示题干；题目没读到时不能装作有内容', () => {
  const item = op('suspend_question', { preview: { uid: '函数1' } });
  assert.deepEqual(questionTargets(item), [{ uid: '函数1', question_id: '' }]);
  assert.match(String(focusView(state(item))), /正在读取题目/);
  const shown = String(focusView(state(item, { questions: new Map([['函数1', { uid: '函数1', question: '求最小值', answer: '答案是一' }]]) })));
  assert.match(shown, /求最小值/); assert.match(shown, /看答案/); assert.match(shown, /不再进入复习和统计/);
  assert.match(String(focusView(state(item, { questions: new Map([['函数1', { _fallback: true }]]) }))), /题目读取失败/);
});

test('决定按钮：可修订才有「改一下」，读取失败时不能同意', () => {
  const plain = String(focusView(state(op('record_feedback', { preview: { items: [{ uid: 'A', is_correct: true, sub_score: 8 }] } }))));
  assert.doesNotMatch(plain, /改一下/); assert.match(plain, click('approve')); assert.match(plain, /对 · 8 分/);
  assert.match(String(focusView(state(op('propose_question_update'), { original: { note: '' } }))), /改一下/);
  const failed = String(focusView(state(op('suspend_question'), { error: '详情刷新失败：离线；保留当前内容。' })));
  assert.match(failed, /重试详情/);
  assert.match(failed.match(/<button[^>]*ai-review\.approve[^>]*>/)[0], /disabled/);
});

test('待审核没有常驻列表：弹层默认收起，展开后列出全部并标出当前项', () => {
  const items = [{ id: 'd1', kind: 'draft', source: 'entry', status: 'cropping', excerpt: '如图', summary: '数学' }, op('suspend_question', { summary: '函数1' })];
  const closed = String(reviewView(state(items[1], { items })));
  assert.match(closed, /arv-pop"[^>]* hidden/); assert.match(closed, /2 \/ 2/); assert.doesNotMatch(closed, /arv-workspace/);
  const opened = String(reviewView(state(items[1], { items, queueOpen: true })));
  assert.doesNotMatch(opened, /arv-pop"[^>]* hidden/); assert.match(opened, /data-arg="op_1"[^>]*aria-current="true"/); assert.match(opened, /待框选/);
  assert.match(String(reviewView(state(null, { source: 'mcp' }))), /没有符合筛选的请求/);
  assert.match(String(reviewView(state(null, { loaded: false }))), /正在读取/);
});

test('别处处理掉的请求留在原位并给出去路', () => {
  const view = String(reviewView(state(op('suspend_question', { status: 'applied' }), { items: [] })));
  assert.match(view, click('next')); assert.match(view, /完成/); assert.doesNotMatch(view, click('approve'));
});

test('正文对照：公式整体标记，截断不切开公式', () => {
  const out = marked('当 $x=1$ 时最小值为零，此时取到顶点', '当 $x=2$ 时最小值为零，此时取到顶点');
  assert.equal((String(out.before).match(/<del>/g) || []).length, 1); assert.doesNotMatch(String(out.before), /<ins>/);
  assert.equal((String(out.after).match(/<ins>/g) || []).length, 1); assert.doesNotMatch(String(out.after), /<del>/);
  assert.doesNotMatch(String(excerpt('甲'.repeat(10) + '$x+y+z+w$', 14)), /\$/);
});

const tick = () => new Promise(resolve => setImmediate(resolve));
test('新请求提示：首次只建基线，多项合并，进入审核页或处理完后收起', async () => {
  const bus = createBus(), shown = [], opened = []; let page = 'dashboard', items = [{ id: 'a' }], live = 0;
  const doc = { documentElement: { dataset: {} } };
  const stop = installReviewNotice({ bus, doc, router: { current: () => page }, read: async () => ({ ok: true, items }), open: (...args) => opened.push(args),
    notify: (text, options) => { live++; shown.push([text, options]); return { close() { live--; } }; } });
  const counts = async pending => { bus.emit('ai-review:counts', { pending }); await tick(); await tick(); };
  await counts(1); assert.equal(shown.length, 0);
  items = [{ id: 'b', kind: 'draft', excerpt: '求 高' }, { id: 'a' }]; await counts(2);
  assert.equal(shown.at(-1)[0], '有一道题等你确认：求 高');
  items = [{ id: 'c', label: '停用题目' }, ...items]; await counts(3);
  assert.equal(shown.at(-1)[0], '有 2 项请求等你确认'); assert.equal(live, 1);
  await counts(3); assert.equal(shown.length, 2);
  shown.at(-1)[1].actions[0].onClick(); assert.deepEqual(opened, [['', { kind: 'operation' }]]); assert.equal(live, 0);
  doc.documentElement.dataset.dock = 'open'; items = [{ id: 'd', source: 'agent' }, ...items]; await counts(4); assert.equal(live, 0);
  items = [{ id: 'e', kind: 'draft' }, ...items]; await counts(5); assert.equal(live, 1);
  page = 'ai-review'; bus.emit('page:change', {}); assert.equal(live, 0);
  items = [{ id: 'f' }, ...items]; await counts(6); assert.equal(live, 0);
  page = 'dashboard'; await counts(0); assert.equal(live, 0); stop();
  assert.equal(noticeText([{ kind: 'operation', label: '停用题目', summary: '函数1' }]), '停用题目，等你确认：函数1');
});
