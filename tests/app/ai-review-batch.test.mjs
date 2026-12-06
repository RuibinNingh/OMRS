import test from 'node:test';
import assert from 'node:assert/strict';
import { createBatchReview, newBatchState } from '../../assets/app/features/ai-review/batch.js';
import { approvalLabel, batchUnavailable, reviewGuide } from '../../assets/app/features/ai-review/operation-meta.js';

const op = (id, extra = {}) => ({ id, kind: 'operation', type: 'question', tool: 'propose_question_update', revision: 1,
  status: 'pending_confirmation', label: '修改正式题目', payload: { question_id: id }, ...extra });
const draft = (id, extra = {}) => ({ id, kind: 'draft', type: 'draft', revision: 1, status: 'review', draft: {
  subject: '数学', category: '函数', difficulty: 5, knowledge_points: [], labels: [], source_images: [],
  blocks: [{ id: 'b', kind: 'text', section: '题目', text: '题目' }],
}, ...extra });
function setup(items, deps = {}) {
  const state = { items, batch: newBatchState() }, calls = [];
  const byId = new Map(items.map(item => [item.id, structuredClone(item)]));
  const ctrl = createBatchReview({ state, paint() {}, guard: async () => true, alive: () => true, afterRun: async () => {}, filters: () => ({ source: 'mcp', type: 'question' }),
    detail: async id => ({ ok: true, item: structuredClone(byId.get(id)) }),
    decide: async (id, revision, decision) => { calls.push([id, revision, decision]); byId.get(id).status = 'applied'; return { ok: true, item: structuredClone(byId.get(id)) }; },
    commit: async item => { calls.push(['draft', item.id, item.revision]); byId.get(item.id).status = 'done'; return { ok: true, item: structuredClone(byId.get(item.id)) }; }, ...deps });
  return { state, b: state.batch, ctrl, byId, calls };
}

test('全选排除破坏性操作与待框选草稿，显式选择保持当时版本', () => {
  const { state, b, ctrl } = setup([op('a'), op('delete', { type: 'board', tool: 'delete_board' }), draft('crop', { status: 'cropping' }), draft('ready')]);
  ctrl.loaded(true); assert.deepEqual(b.selected.map(row => row.id), ['a', 'ready']);
  state.items[0].revision = 2;
  assert.equal(b.selected[0].revision, 1);
  ctrl.toggle('delete', true); assert.equal(b.selected.length, 3);
  ctrl.toggle('crop', true); assert.equal(b.selected.length, 3);
});

test('全范围选择请求一次服务端快照，失败不吞掉原选择或留下半批选择', async () => {
  const queries = [];
  const t = setup([op('first')], { list: async query => {
    queries.push(query);
    return { ok: false, error: '离线' };
  } });
  t.ctrl.loaded(true); await t.ctrl.all();
  assert.deepEqual(t.b.selected.map(row => row.id), ['first']);
  assert.equal(queries.length, 1); assert.equal(queries[0].source, 'mcp'); assert.equal(queries[0].snapshot, 1);
  assert.match(t.b.error, /原选择保留/);
});

test('准备阶段不写入，旧版本、未完成框选和后台任务分别留下处理', async () => {
  const t = setup([op('a'), draft('ready'), draft('job')]);
  t.ctrl.loaded(true); t.byId.get('a').revision = 2;
  t.byId.get('ready').draft.blocks.push({ kind: 'image', image_sha: 'sha', box: null });
  t.byId.get('job').draft.jobs = [{ status: 'running' }];
  await t.ctrl.prepare();
  assert.equal(t.calls.length, 0);
  assert.match(t.b.entries[0].error, /版本已变化/);
  assert.match(t.b.entries[1].error, /关联/);
  assert.match(t.b.entries[2].error, /后台任务/);
  await t.ctrl.run(); assert.equal(t.calls.length, 0);
});

test('混选草稿与提案依次执行，同目标后项保持待审且成功项移出选择', async () => {
  const t = setup([op('a', { payload: { question_id: 'Q-1' } }), draft('d'), op('b', { payload: { question_id: 'Q-1' } }), op('c')]);
  t.ctrl.loaded(true); await t.ctrl.prepare(); await t.ctrl.run();
  assert.deepEqual(t.calls, [['a', 1, 'approve'], ['draft', 'd', 1], ['c', 1, 'approve']]);
  assert.equal(t.b.results.filter(row => row.completed).length, 3);
  assert.match(t.b.results[2].message, /同一对象/);
  assert.deepEqual(t.b.selected.map(row => row.id), ['b']);
});

test('确认后版本变化不能获得新版本批准；忙碌重复点击只执行一次', async () => {
  let release;
  const t = setup([op('a'), op('b')], { decide: async id => {
    t.calls.push(id); await new Promise(resolve => { release = resolve; }); return { ok: true, item: { ...op(id), status: 'applied' } };
  } });
  t.ctrl.loaded(true); await t.ctrl.prepare(); t.byId.get('b').revision = 2;
  const first = t.ctrl.run(); await new Promise(setImmediate); await t.ctrl.run();
  assert.deepEqual(t.calls, ['a']); release(); await first;
  assert.match(t.b.results[1].message, /未同意新版本/);
});

test('写响应丢失只读核实，已批准仍不当成已执行', async () => {
  const t = setup([op('lost'), op('wait')], { decide: async id => {
    t.calls.push(id); t.byId.get(id).status = id === 'lost' ? 'applied' : 'approved';
    return id === 'lost' ? { ok: false, error: '连接断开' } : { ok: true, item: structuredClone(t.byId.get(id)) };
  } });
  t.ctrl.loaded(true); await t.ctrl.prepare(); await t.ctrl.run();
  assert.deepEqual(t.calls, ['lost', 'wait']);
  assert.equal(t.b.results[0].completed, true); assert.equal(t.b.results[1].completed, false); assert.equal(t.b.results[1].waiting, true);
  t.byId.get('wait').status = 'applied'; await t.ctrl.refreshResults();
  assert.equal(t.b.results[1].completed, true); assert.deepEqual(t.calls, ['lost', 'wait']);
});

test('破坏性操作需要明确确认后果，读取失败不授予执行权', async () => {
  const t = setup([op('delete', { type: 'board', tool: 'delete_board' })]);
  t.ctrl.toggle('delete', true); await t.ctrl.prepare(); await t.ctrl.run(); assert.equal(t.calls.length, 0);
  t.ctrl.acknowledge(true); await t.ctrl.run(); assert.equal(t.calls.length, 1);
  const fail = setup([op('x')], { detail: async () => ({ ok: false, error: '离线' }) });
  fail.ctrl.loaded(true); await fail.ctrl.prepare(); await fail.ctrl.run(); assert.equal(fail.calls.length, 0);
});

test('离开保护拒绝时不准备或全选；卸载后不启动剩余写入', async () => {
  const blocked = setup([op('x')], { guard: async () => false });
  blocked.ctrl.loaded(true); await blocked.ctrl.prepare(); assert.equal(blocked.b.stage, 'idle');
  let release;
  const t = setup([op('a'), op('b')], { decide: async () => new Promise(resolve => { release = resolve; }) });
  t.ctrl.loaded(true); await t.ctrl.prepare(); const running = t.ctrl.run(); await new Promise(setImmediate);
  t.ctrl.dispose(); release({ ok: true, item: { ...op('a'), status: 'applied' } }); await running;
  assert.equal(t.b.results.length, 0);
});

test('确认后出现未保存草稿或忙碌编辑器时仍须通过守卫才能执行', async () => {
  let allowed = true;
  const t = setup([draft('d')], { guard: async () => allowed });
  t.ctrl.loaded(true); await t.ctrl.prepare(); allowed = false;
  await t.ctrl.run(); assert.equal(t.calls.length, 0); assert.equal(t.b.stage, 'confirm');
});

test('类型文案说明正式业务行为，旧历史不重新开放同意', () => {
  assert.equal(approvalLabel(draft('d')), '同意入库');
  assert.equal(approvalLabel(op('x', { tool: 'record_feedback' })), '同意记录反馈');
  assert.match(reviewGuide(op('x', { tool: 'add_reflection_entry' })), /发生日期/);
  assert.match(batchUnavailable(op('x', { history_readonly: true })), /只读/);
});
