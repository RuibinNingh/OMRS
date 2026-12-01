import test from 'node:test';
import assert from 'node:assert/strict';
import { draftPendingCount, editValue, updatePayload, draftProblems, commitProblem, draftIssue, insertBlock, moveBlockToSection, moveBlock, latestDetectResult } from '../../assets/app/features/ai-review/drafts-state.js';
import { draftsView } from '../../assets/app/features/ai-review/drafts-view.js';
import { createDrafts } from '../../assets/app/features/ai-review/drafts.js';

const sample = () => ({ id: 'DR-1', revision: 3, status: 'cropping', subject: '数学', category: '函数', difficulty: 5,
  knowledge_points: ['导数'], labels: [], cause: '审题不清', note: '', source_images: [{ sha256: 'a'.repeat(64), ref: 'IMG-1' }],
  blocks: [
    { id: 'q1', section: '题目', kind: 'text', text: '求 $f(x)$', note: '' },
    { id: 'q2', section: '题目', kind: 'image', image_sha: 'a'.repeat(64), box: null, note: '' },
    { id: 'a1', section: '答案', kind: 'text', text: '答案', note: '' },
  ] });

test('SVG独立预览且保存只携带稳定身份，不产生来源、裁框或源码编辑', () => {
  const draft = sample();
  draft.blocks = [{ id: 'svg-1', section: '题目', kind: 'svg', note: '待核对',
    svg: { src: 'data:image/svg+xml;base64,PHN2Zy8+', sha256: 'b'.repeat(64), title: '受力图', print_height_mm: 50,
      min_font_pt: 10, warnings: ['请核对密度'] } }];
  draft.source_images = [];
  const value = editValue(draft);
  assert.equal(commitProblem(value), '');
  const payload = updatePayload(draft, value);
  assert.deepEqual(payload.blocks, [{ id: 'svg-1', section: '题目', kind: 'svg', note: '待核对' }]);
  const markup = draftsView({ draft, value, list: [draft], listLoaded: true, detailLoaded: true,
    selectedId: draft.id, filter: 'pending', editingBlock: 'svg-1', workspaceMode: 'review' }).text;
  assert.match(markup, /data:image\/svg\+xml;base64/);
  assert.match(markup, /请核对图意/);
  assert.match(markup, /请核对密度/);
  assert.doesNotMatch(markup, /data-input="ai-review.draftBlockText"|data-action="ai-review.draftWhole"/);
  delete value.blocks[0].svg.src;
  assert.match(commitProblem(value), /SVG配图缺失/);
});

test('草稿保存携带 revision、有序块和 sha 数组，保留已有块身份', () => {
  const draft = sample();
  const value = editValue(draft);
  assert.deepEqual(value.source_images, ['a'.repeat(64)]);
  assert.equal(moveBlock(value.blocks, 'q2', -1), true);
  value.blocks[0].box = { x: 0, y: 0, w: 1, h: 1 };
  value.blocks[0].box_origin = 'manual';
  value.blocks.push({ _key: 'local-1', section: '答案', kind: 'text', text: '补充', note: '' });
  const payload = updatePayload(draft, value);
  assert.deepEqual([payload.id, payload.revision], ['DR-1', 3]);
  assert.deepEqual(payload.blocks.map(block => block.id), ['q2', 'q1', 'a1', undefined]);
  assert.deepEqual(payload.blocks[0].box, { x: 0, y: 0, w: 1, h: 1 });
  assert.deepEqual(payload.source_images, ['a'.repeat(64)]);
  assert.equal('status' in payload.fields, false);
});

test('无效文字、未关联图与未框图分别阻止错误操作', () => {
  const value = editValue(sample());
  assert.match(commitProblem(value), /手动画框/);
  assert.match(commitProblem(value), /使用整图/);
  value.blocks[1].box = { x: 0, y: 0, w: 1, h: 1 };
  assert.equal(commitProblem(value), '');
  value.blocks[0].text = '';
  assert.match(draftProblems(value), /文字块不能为空/);
  value.blocks[0].text = '题目';
  value.source_images = [];
  assert.match(draftProblems(value), /关联/);
  value.fields.difficulty = '11';
  assert.match(draftProblems(value), /难度/);
  assert.equal(draftPendingCount({ cropping: 2, review: 3 }), 5);
});

test('完整保存已有 AI 框时保留候选坐标和人工调整来源', () => {
  const draft = sample();
  draft.blocks[1].box = { x: .1, y: .2, w: .4, h: .3 };
  draft.blocks[1].box_origin = 'ai_edited';
  draft.blocks[1].ai_box = { x: .12, y: .21, w: .39, h: .31 };
  const payload = updatePayload(draft, editValue(draft));
  assert.deepEqual(payload.blocks[1].ai_box, draft.blocks[1].ai_box);
  assert.equal(payload.blocks[1].box_origin, 'ai_edited');
});

test('AI 歧义候选只展示建议；全文字 done 可独立保存训练框', () => {
  const draft = { ...sample(), status: 'done', blocks: [sample().blocks[0]],
    source_images: [{ ...sample().source_images[0], train: false }],
    training_tasks: [{ id: 'dt-1', image_sha: 'a'.repeat(64), force_crop: true, status: 'pending', boxes: [] }],
    jobs: [{ type: 'detect', status: 'done', result: [{ sha: 'a'.repeat(64), status: 'suggested',
      reason: '候选不止一个', candidates: [{ role: 'question', x: .1, y: .2, w: .3, h: .4, conf: .9 }] }] }],
  };
  assert.equal(latestDetectResult(draft, null, 'a'.repeat(64)).result.status, 'suggested');
  const markup = draftsView({ list: [draft], listLoaded: true, filter: 'done', selectedId: draft.id,
    draft, value: editValue(draft), training: { 'dt-1': [] }, canvasSha: 'a'.repeat(64), canvasMode: 'training',
    detailLoaded: true, dirty: true, busy: false, workspaceMode: 'source', reviewTab: 'source' }).text;
  assert.match(markup, /独立训练框待核对/);
  assert.match(markup, /训练任务：待框选/);
  assert.match(markup, /采用为训练框/);
  assert.match(markup, /保存训练框/);
  assert.doesNotMatch(markup, /先在下方添加图片区块/);
});

test('草稿视图显示原图、只读完成态及来源不完整提示，文本被转义', () => {
  const draft = { ...sample(), sources_complete: false, subject: '<script>', status: 'done', uid: 'MATH-1' };
  const markup = draftsView({ list: [draft], listLoaded: true, filter: 'done', selectedId: draft.id,
    counts: { cropping: 1, review: 1 }, draft, value: editValue(draft), detailLoaded: true, dirty: false, busy: false,
    workspaceMode: 'source', reviewTab: 'source' }).text;
  assert.match(markup, /来源未完整恢复/);
  assert.match(markup, /查看题目/);
  assert.match(markup, /&lt;script&gt;/);
  assert.doesNotMatch(markup, /data-action="ai-review\.draftCommit"|onclick=|style=/);
  assert.match(markup, /预览来源截图/);
  const unavailable = draftsView({ list: [draft], listLoaded: true, filter: 'done', selectedId: draft.id,
    counts: { cropping: 0, review: 0 }, draft: { ...draft, question_available: false }, value: editValue(draft), detailLoaded: true }).text;
  assert.match(unavailable, /题目当前不可用/);
  assert.doesNotMatch(unavailable, /data-action="ai-review\.draftQuestion"/);
});

test('审核信息位于连续正文上方，局部编辑不重复显示预览，来源仍为独立模式', () => {
  const draft = { ...sample(), status: 'review', blocks: [sample().blocks[0], sample().blocks[2]] };
  const state = { list: [draft], listLoaded: true, filter: 'pending', selectedId: draft.id,
    counts: { cropping: 0, review: 1 }, draft, value: editValue(draft), detailLoaded: true,
    reviewTab: 'question', workspaceMode: 'review', fieldsEditing: false, dirty: false, busy: false };
  const reading = draftsView(state).text;
  assert.match(reading, /第 1\/1 题/);
  assert.match(reading, /入库并下一题/);
  assert.match(reading, /class="drf-md q-md"/);
  assert.match(reading, /class="drf-source-trigger ui-btn ui-btn--sm"[^>]*aria-expanded="false"/);
  assert.doesNotMatch(reading, /drf-review-inspector|所属部分|已确认|文字 1/);
  assert.ok(reading.indexOf('drf-review-info') < reading.indexOf('drf-review-question'));
  assert.match(reading, /格式检查通过/);
  assert.doesNotMatch(reading, /data-input="ai-review\.draftBlockText"|data-input="ai-review\.draftField"/);
  const editing = draftsView({ ...state, editingBlock: 'q1', fieldsEditing: true }).text;
  assert.match(editing, /data-input="ai-review\.draftBlockText"/);
  assert.match(editing, /data-input="ai-review\.draftField"/);
  assert.equal((editing.match(/class="drf-md q-md"/g) || []).length, 1);
  assert.equal((editing.match(/data-input="ai-review\.draftBlockText"/g) || []).length, 1);
  assert.match(editing, /data-action="ai-review\.draftBlockMenu"/);
  const source = draftsView({ ...state, workspaceMode: 'source', reviewTab: 'source' }).text;
  assert.match(source, /class="drf-source-trigger ui-btn ui-btn--sm"[^>]*aria-expanded="true"/);
  assert.match(source, /class="drf-source-workspace"/);
  assert.match(source, /class="drf-canvas"/);
});

test('插入、调序和跨组移动保留文字与图片身份，完整保存按目标组末尾排序', () => {
  const draft = sample();
  const value = editValue(draft);
  const image = value.blocks[1];
  image.box = { x: .1, y: .2, w: .5, h: .6 };
  image.ai_box = { x: .1, y: .2, w: .4, h: .5 };
  const inserted = { _key: 'local-1', section: '题目', kind: 'text', text: '补充条件' };
  assert.equal(insertBlock(value.blocks, inserted, 'q1'), true);
  assert.deepEqual(value.blocks.filter(row => row.section === '题目').map(row => row.id || row._key), ['q1', 'local-1', 'q2']);
  assert.equal(moveBlockToSection(value.blocks, 'q2', '答案'), true);
  assert.equal(value.blocks.at(-1), image);
  assert.equal(moveBlock(value.blocks, 'q2', -1), true);
  const payload = updatePayload(draft, value);
  assert.deepEqual(payload.blocks.map(row => row.id), ['q1', undefined, 'q2', 'a1']);
  assert.deepEqual(payload.blocks[2].box, image.box);
  assert.deepEqual(payload.blocks[2].ai_box, image.ai_box);
  assert.equal(moveBlockToSection(value.blocks, 'q2', '其他'), false);
  assert.equal(insertBlock(value.blocks, { section: '题目' }, 'a1'), false);
  assert.equal(moveBlock(value.blocks, 'q1', -1), false);
});

test('格式缺项与暂存/入库校验一致，并定位到具体字段或块', () => {
  const value = editValue(sample());
  assert.equal(draftProblems(value), '');
  assert.equal(draftIssue(value).blockKey, 'q2');
  value.blocks[0].text = ' ';
  assert.equal(draftIssue(value).blockKey, 'q1');
  value.fields.difficulty = 1.5;
  assert.equal(draftIssue(value).field, 'difficulty');
  value.fields.subject = '';
  assert.equal(draftIssue(value).field, 'subject');
  const draft = sample();
  const markup = draftsView({ draft, value, list: [], listLoaded: true, detailLoaded: true }).text;
  assert.match(markup, /data-action="ai-review\.draftLocateIssue"/);
  assert.doesNotMatch(markup, /格式检查通过/);
});

test('MCP 审核来源保留完整原图，正文仍可编辑且错因提示待核对', () => {
  const draft = { ...sample(), status: 'review', source_channel: 'mcp',
    cause_verification: 'client_asserted', cause_statement: '用户提供的原话' };
  const state = { list: [draft], listLoaded: true, counts: { review: 1 }, selectedId: draft.id,
    draft, value: editValue(draft), training: {}, detailLoaded: true, dirty: false, busy: false,
    workspaceMode: 'source', reviewTab: 'source' };
  const markup = draftsView(state).text;
  assert.match(markup, /来源：MCP/);
  assert.match(markup, /MCP 完整原图保留/);
  assert.match(markup, /错因由外部助手提供，待核对/);
  assert.doesNotMatch(markup, /data-action="ai-review.draftSourceRemove"/);
  assert.match(markup, /data-action="ai-review.draftCommit"/);
});

const deferred = () => {
  let resolve;
  const promise = new Promise(done => { resolve = done; });
  return { promise, resolve };
};

function controllerFixture(t, route) {
  const draft = { ...sample(), status: 'review', jobs: [], training_tasks: [] };
  draft.blocks[1].box = { x: 0, y: 0, w: 1, h: 1 };
  const job = { id: 'job-extract', type: 'extract', status: 'queued', revision: draft.revision, result: [], errors: [] };
  const failure = { ...job, status: 'error', errors: [{ block_id: 'q2', error: '模型没有返回可用文字' }] };
  const host = { querySelector: () => null, querySelectorAll: () => [] };
  const root = { querySelector: () => host,
    ownerDocument: { hidden: false, defaultView: { addEventListener() {}, removeEventListener() {} } } };
  const calls = [];
  t.mock.method(globalThis, 'fetch', async path => {
    calls.push(path);
    const body = await route(path, { draft, job, failure });
    return { ok: true, status: 200, headers: { get: () => 'application/json' }, json: async () => structuredClone(body) };
  });
  // 本组只验证真实控制器的请求与状态竞争；DOM 渲染由浏览器门禁覆盖。
  const controller = createDrafts(root, { bus: { emit() {} } }, { isActive: () => false });
  t.after(() => controller.dispose());
  return { controller, draft, job, failure, calls };
}

test('先发队列刷新迟到时不再读取提取中的详情，原轮询仍报告失败且保留图片区块', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const listed = deferred(), releaseList = deferred();
  t.after(() => releaseList.resolve());
  let holdList = false, extracted = false;
  const { controller, draft, job, calls } = controllerFixture(t, async (path, data) => {
    if (path.startsWith('/api/drafts/list')) {
      if (holdList) { holdList = false; listed.resolve(); await releaseList.promise; }
      return { drafts: [data.draft] };
    }
    if (path === '/api/drafts/extract') { extracted = true; return { job: data.job }; }
    if (path.startsWith('/api/drafts/job')) return { job: data.failure };
    return { draft: { ...data.draft, jobs: extracted ? [data.failure] : [] } };
  });
  await controller.enter(draft.id);
  const before = structuredClone(controller.state.value.blocks[1]);
  holdList = true;
  const refresh = controller.reload();
  await listed.promise;
  await controller.extract('q2');
  releaseList.resolve();
  await refresh;
  assert.equal(controller.state.job?.id, job.id);
  assert.equal(calls.filter(path => path.startsWith('/api/drafts/item')).length, 1);
  t.mock.timers.tick(1200);
  await new Promise(setImmediate);
  assert.equal(controller.state.job, null);
  assert.match(controller.state.message, /转文字未完成：模型没有返回可用文字/);
  assert.deepEqual(controller.state.value.blocks[1], before);
});

test('先发详情读取迟到时复核忙碌状态，不覆盖正在提交的提取操作', async t => {
  const detailEntered = deferred(), releaseDetail = deferred(), extractEntered = deferred(), releaseExtract = deferred();
  t.after(() => { releaseDetail.resolve(); releaseExtract.resolve(); });
  let holdDetail = false;
  const { controller, draft } = controllerFixture(t, async (path, data) => {
    if (path.startsWith('/api/drafts/list')) return { drafts: [data.draft] };
    if (path === '/api/drafts/extract') { extractEntered.resolve(); await releaseExtract.promise; return { job: data.failure }; }
    if (holdDetail) {
      holdDetail = false; detailEntered.resolve(); await releaseDetail.promise;
      return { draft: { ...data.draft, note: '迟到的旧详情', jobs: [data.failure] } };
    }
    return { draft: data.draft };
  });
  await controller.enter(draft.id);
  holdDetail = true;
  const refresh = controller.reload();
  await detailEntered.promise;
  const extract = controller.extract('q2');
  await extractEntered.promise;
  assert.equal(controller.state.busy, true);
  releaseDetail.resolve();
  await refresh;
  assert.equal(controller.state.value.fields.note, '');
  assert.equal(controller.state.busy, true);
  releaseExtract.resolve();
  await extract;
  assert.match(controller.state.message, /转文字未完成/);
  assert.equal(controller.state.busy, false);
});

test('同草稿后台刷新可以同步失败任务元数据，但保留已显示的错误和原图片框', async t => {
  let extracted = false;
  const { controller, draft } = controllerFixture(t, async (path, data) => {
    if (path.startsWith('/api/drafts/list')) return { drafts: [data.draft] };
    if (path === '/api/drafts/extract') { extracted = true; return { job: data.failure }; }
    return { draft: { ...data.draft, jobs: extracted ? [data.failure] : [] } };
  });
  await controller.enter(draft.id);
  const before = structuredClone(controller.state.value.blocks[1]);
  await controller.extract('q2');
  const message = controller.state.message;
  assert.match(message, /转文字未完成/);
  await controller.reload();
  assert.equal(controller.state.draft.jobs[0].status, 'error');
  assert.equal(controller.state.message, message);
  assert.deepEqual(controller.state.value.blocks[1], before);
  await controller.reloadDetail();
  assert.equal(controller.state.message, '', '显式重新读取仍采用服务端快照并清理本地提示');
});

test('详情响应在提取已排队后到达时不取消作业，成功终态仍可强制同步文字', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const detailEntered = deferred(), releaseDetail = deferred();
  t.after(() => releaseDetail.resolve());
  let holdDetail = false, extracted = false, done = false;
  const { controller, draft, job } = controllerFixture(t, async (path, data) => {
    if (path.startsWith('/api/drafts/list')) return { drafts: [data.draft] };
    if (path === '/api/drafts/extract') { extracted = true; return { job: data.job }; }
    const completed = { ...data.job, status: 'done', result: [{ block_id: 'q2', status: 'done', kind: 'text' }] };
    if (path.startsWith('/api/drafts/job')) { done = true; return { job: completed }; }
    if (holdDetail) {
      holdDetail = false; detailEntered.resolve(); await releaseDetail.promise;
      return { draft: { ...data.draft, jobs: [data.failure] } };
    }
    return { draft: done ? { ...data.draft, revision: data.draft.revision + 1, jobs: [completed],
      blocks: data.draft.blocks.map(row => row.id === 'q2' ? { ...row, kind: 'text', text: '真实提取结果', box: null, image_sha: null } : row) }
      : { ...data.draft, jobs: extracted ? [data.job] : [] } };
  });
  await controller.enter(draft.id);
  holdDetail = true;
  const refresh = controller.reload();
  await detailEntered.promise;
  await controller.extract('q2');
  assert.equal(controller.state.busy, false);
  releaseDetail.resolve();
  await refresh;
  assert.equal(controller.state.job?.id, job.id);
  assert.equal(controller.state.draft.jobs.length, 0);
  t.mock.timers.tick(1200);
  await new Promise(setImmediate);
  assert.equal(controller.state.job, null);
  assert.equal(controller.state.value.blocks[1].text, '真实提取结果');
  assert.equal(controller.state.value.blocks[1].kind, 'text');
  assert.equal(controller.state.message, '转文字完成');
});
