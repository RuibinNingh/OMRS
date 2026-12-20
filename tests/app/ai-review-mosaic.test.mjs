import test from 'node:test';
import assert from 'node:assert/strict';
import { cachedDetail, createMosaicLoader, mosaicLayout, mosaicRows, pageSize } from '../../assets/app/features/ai-review/mosaic.js';
import { createBatchReview, newBatchState } from '../../assets/app/features/ai-review/batch.js';
import { digest, digestBody } from '../../assets/app/features/ai-review/mosaic-summary.js';
import { batchPreview } from '../../assets/app/features/ai-review/proof-view.js';
import { previewValue } from '../../assets/app/features/ai-review/state.js';

const op = (id, extra = {}) => ({ id, kind: 'operation', status: 'pending_confirmation', revision: 1,
  tool: 'propose_question_update', type: 'question', ...extra });
const draft = (id, blocks = []) => ({ id, kind: 'draft', type: 'draft', status: 'review', revision: 1,
  draft: { category: '几何', subject: '数学', blocks } });
const figure = { section: '题目', kind: 'svg', svg: { title: '示意图', src: '/diagram' } };
const rows = n => Array.from({ length: n }, (_, i) => op(String(i), { type: ['session', 'question', 'feedback', 'problem'][i % 4] }));
const tick = () => new Promise(setImmediate);

test('1 至 12 块在桌面每行填满 24 格，在窄屏每行填满两列，只有首项图题跨行', () => {
  for (let n = 1; n <= pageSize; n++) for (const lead of [op('o'), draft('d'), draft('svg', [figure])]) {
    const input = [lead, ...rows(n - 1)];
    const layout = mosaicLayout(input, lead);
    assert.equal(layout.length, n);
    assert.equal(layout[0].tall, n >= 3 && lead.id === 'svg');
    let desk = 0, carry = 0, phone = 0;
    for (const { span, tall, wide } of layout) {
      assert.ok([7, 8, 9, 10, 12, 14, 24].includes(span));
      if (tall) carry = span;
      desk += span;
      assert.ok(desk <= 24);
      if (desk === 24) { desk = carry; carry = 0; }
      phone += wide ? 2 : 1;
      assert.ok(phone <= 2);
      if (phone === 2) phone = 0;
    }
    assert.deepEqual([desk, carry, phone], [0, 0, 0]);
  }
});

test('先分页再分组，后续读取的草稿不挤走已看的页尾', () => {
  const state = { items: rows(pageSize), batch: newBatchState() };
  const first = mosaicRows(state);
  state.items.push(op('later'), draft('new'));
  assert.deepEqual(mosaicRows(state), first);
  state.batch.page++;
  assert.deepEqual(mosaicRows(state).map(x => x.id), ['new', 'later']);
});

function loader(items, detail) {
  const state = { items, batch: { ...newBatchState(), explicit: true } };
  const sync = createMosaicLoader({ state, alive: () => true, paint: () => sync(), detail });
  return { state, b: state.batch, sync };
}

test('仅当前页读取详情，最多三路，同版本复用，翻页和退出释放旧缓存', async () => {
  const items = rows(pageSize + 1);
  let count = 0, running = 0, peak = 0;
  const t = loader(items, async id => {
    count++;
    peak = Math.max(peak, ++running);
    await tick();
    running--;
    return { ok: true, item: items[Number(id)] };
  });
  t.sync(); t.sync();
  assert.equal(count, 3);
  for (let i = 0; i < pageSize; i++) await tick();
  t.sync();
  assert.equal(peak, 3);
  assert.equal(count, 12);
  assert.equal(t.b.cache.size, 12);
  t.b.page++; t.sync(); await tick(); await tick();
  assert.deepEqual([...t.b.cache.keys()], ['12']);
  t.b.explicit = false; t.sync();
  assert.equal(t.b.cache.size, 0);
});

test('新版与旧版交错返回、焦点移除、局部失败和用户重试', async () => {
  const pending = [];
  const t = loader([op('a')], () => new Promise(resolve => pending.push(resolve)));
  t.sync();
  const next = op('a', { revision: 2 });
  t.state.items = [next]; t.sync();
  pending[1]({ ok: true, item: next }); await tick();
  pending[0]({ ok: true, item: op('a') }); await tick();
  assert.equal(cachedDetail(t.b, next).item.revision, 2);
  assert.equal(cachedDetail(t.b, op('a')), null);
  t.b.focus = 'a'; t.state.items = [op('b')]; t.sync();
  assert.equal(t.b.focus, '');
  pending[2]({ ok: false, error: '离线' }); await tick();
  t.sync(); t.sync();
  assert.equal(pending.length, 3);
  assert.equal(cachedDetail(t.b, op('b')).error, '离线');
  t.b.cache.delete('b'); t.sync();
  pending[3]({ ok: true, item: op('other') }); await tick();
  assert.match(cachedDetail(t.b, op('b')).error, /变化/);
  t.b.cache.delete('b'); t.sync();
  pending[4]({ ok: true, item: op('b') }); await tick();
  assert.equal(cachedDetail(t.b, op('b')).item.id, 'b');
});

test('预览区只投影本次新增附件，保留原文和已经存在的配图', () => {
  const body = '结论 ![[Q-svg-abc.svg|340]] ![[new.png]] ![[keep.png]]';
  const item = op('p', { payload: { question_id: 'Q' }, preview: {
    diagrams: [{ sha256: 'abc' }], image_edits: [{ name: 'new.png', target: 'old.png', after_src: '/image' }],
    changes: [{ field: 'answer_text', after: body }],
  } });
  assert.equal(previewValue(item, body), '结论 〔配图见预览〕 〔改图见预览〕 ![[keep.png]]');
  assert.match(digest(item).changes[0].after, /^结论\s+!\[\[keep.png\]\]$/);
  assert.equal(item.preview.changes[0].after, body);
  assert.equal(previewValue(item, '![[other-svg-abc.svg]]'), '![[other-svg-abc.svg]]');
  assert.equal(previewValue(item, '![[Q-svg-abc.svg]]', true), '〔配图见预览〕');
});

test('按内容提炼标题和关键差异，拼块摘要保留负号、分数并转义原文', () => {
  const info = digest(draft('d', [{ section: '题目', kind: 'text', text: '求点 <A> 的坐标' }]));
  assert.equal(info.title, info.question);
  const body = String(digestBody(info));
  assert.match(body, /&lt;A&gt;/); assert.equal(body.split('求点').length, 2);
  const value = digest(op('q', { preview: { changes: [{ field: 'answer', before: '当 x = 1 时，最小值为 0。', after: '当 x = 2 时，最小值为 −1。' }] } }));
  assert.match(String(digestBody(value)), /<del>0<\/del> → <ins>−1<\/ins>/);
  const feedback = digest(op('f', { tool: 'record_feedback', preview: {
    items: [{ uid: '练习甲', is_correct: false, sub_score: 0 }, { uid: '练习乙', is_correct: true, sub_score: 10 }],
  } }));
  assert.equal(feedback.count, '2 题'); assert.match(String(digestBody(feedback)), /答错.*0 分/);
});

test('整批标记方案只读，独立保存逐题分页位置，不出现可编辑或撤销控件', () => {
  const items = Array.from({ length: 27 }, (_, i) => ({ uid: '练习' + i, question_id: String(i), before: [], after: ['几何'] }));
  const plan = op('p', { tool: 'propose_label_plan', preview: { items, label_changes: [
    { change_id: 'c', action: 'create', enabled: true, cross_scope: true, after: { name: '几何' } },
  ] } });
  const b = newBatchState(); b.labelPages.set('p', 1);
  const text = String(batchPreview(plan, b));
  assert.match(text, /练习26/); assert.doesNotMatch(text, /练习24/);
  assert.match(text, /batchLabelPage/); assert.doesNotMatch(text, /<input|<textarea|<select|labelRevert/);
  assert.match(String(batchPreview({ ...plan, id: 'q' }, b)), /练习24/);
});

function review(items, deps) {
  const state = { items, batch: newBatchState() }, writes = [];
  const ctrl = createBatchReview({ state, alive: () => true, paint() {}, filters: () => ({}),
    guard: async () => true, afterRun: async () => {}, detail: async id => ({ ok: true, item: items.find(row => row.id === id) }),
    decide: async id => { writes.push(id); return { ok: true, item: op(id, { status: 'applied' }) }; }, ...deps });
  return { state, b: state.batch, ctrl, writes };
}

test('本页及跨页全选追加到原顺序，保留手动勾选时的版本，不纳入联合录入和待框选', async () => {
  const items = [op('a'), op('b'), op('flow', { tool: 'create_question_workflow' }), { ...draft('d'), status: 'cropping' }];
  const t = review(items, { list: async () => ({ ok: true, items: [...items, op('c')] }) });
  t.ctrl.toggle('b', true); items[1].revision = 2;
  t.ctrl.toggle('b', true); t.ctrl.loaded(true, items); await t.ctrl.all();
  assert.deepEqual(t.b.selected.map(x => [x.id, x.revision]), [['b', 1], ['a', 1], ['c', 1]]);
  t.ctrl.loaded(false, items);
  assert.deepEqual(t.b.selected.map(x => x.id), ['c']);
});

test('停用题目必须明确确认后果，修改选择后重置确认', async () => {
  const t = review([op('a', { tool: 'suspend_question' })]);
  t.ctrl.loaded(true); await t.ctrl.prepare(); await t.ctrl.run();
  assert.deepEqual(t.writes, []);
  t.ctrl.acknowledge(true); t.ctrl.cancel(); await t.ctrl.prepare(); await t.ctrl.run();
  assert.deepEqual(t.writes, []);
  t.ctrl.acknowledge(true); await t.ctrl.run();
  assert.deepEqual(t.writes, ['a']);
});

test('核对和执行重读都必须匹配勾选时的身份与类型', async () => {
  let reading = 0;
  const t = review([op('a'), op('b')], { detail: async id => ({ ok: true,
    item: id === 'a' ? op('c') : ++reading === 1 ? op('b') : draft('b') }),
    commit() { throw new Error('不应提交'); } });
  t.ctrl.loaded(true); await t.ctrl.prepare();
  assert.equal(t.b.entries[0].item, null);
  await t.ctrl.run();
  assert.deepEqual(t.writes, []);
  assert.ok(t.b.results.every(row => row.message.includes('所选提案')));
});
