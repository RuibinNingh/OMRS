import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createCamera } from '../../assets/app/features/zuoyebang/zyb-camera.js';
import { newZybState, bindRender, bindSearch, bindCard, stashCard, canRegenerate, bindRegeneratedCard, MOBILE_LAYOUT_VERSION, searchRegions, extractionSnapshot, mergeExtraction, entryItems, pickable, regionKey, drawnKey, pickedCount } from '../../assets/app/features/zuoyebang/zyb-state.js';
import { accountView, cameraView, candidatesView, previewView, confirmView, queueView, badgesView, paperToolsView, toolbarView, mobileView, renderLogView, stageOf as zybStage, titleHtml } from '../../assets/app/features/zuoyebang/zyb-view.js';

 test('录入服务菜单只打开设置与独立面板，不管理账号或迁移会话', () => {
  const s = { ...newZybState(), accountPanel: 'main', service: { base_url: 'http://127.0.0.1:8745', mode: 'local' }, session: { connected: true, local_session_ready: true, observations: { account: { state: 'valid' }, signing: { state: 'valid' } }, panel_url: 'https://evil.example/?token=secret' } };
  const output = String(accountView(s));
  assert.match(output, /打开服务设置/);
  assert.match(output, /aria-expanded="true"/);
  assert.doesNotMatch(output, /独立管理面板|8745/);
  assert.doesNotMatch(output, /zyb-profile|zybLogin|扫码登录|create\.zybAccount|evil\.example|token=/);
  s.sessionError = '连接失败';
  assert.match(String(accountView(s)), /连接失败/);
  assert.match(String(accountView(s)), /账号：有效/);
  assert.doesNotMatch(String(accountView(s)), /账号.*已过期/);
 });
 test('历史候选不显示自定义地址', () => {
  const s = newZybState();
  s.region = 0; s.search = { id: 'search-test', service: { mode: 'external', base_url: 'https://gateway.example.org' }, candidates: [{ index: 0, title: '原题', location: 0 }] };
  assert.doesNotMatch(String(candidatesView(s)), /gateway.example.org/);
 });

const deferred = () => { let resolve; const promise = new Promise(done => { resolve = done; }); return { resolve, promise }; };
const record = id => ({ id, status: 'ready', images: { question: { url: 'q' }, answer: { url: 'a' } }, extraction: {} });

test('摄像头只请求后置优先视频，关闭释放全部资源', async () => {
  let request, stopped = 0;
  const stream = { getTracks: () => [{ stop: () => { stopped++; } }], getVideoTracks: () => [] };
  const video = { play: async () => {} };
  const camera = createCamera({ secure: true, video, mediaDevices: { getUserMedia: async options => { request = options; return stream; } } });
  await camera.open();
  assert.deepEqual(request, { video: { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1440 } }, audio: false });
  assert.equal(video.srcObject, stream);
  camera.dispose();
  assert.equal(stopped, 1); assert.equal(video.srcObject, null);
});
test('离页后到达的摄像头授权立即停止且不绑定到旧视频', async () => {
  const pending = deferred(); let stopped = 0;
  const video = { play: async () => assert.fail('不能播放旧请求') };
  const camera = createCamera({ secure: true, video, mediaDevices: { getUserMedia: () => pending.promise } });
  const opening = camera.open(); camera.stop();
  pending.resolve({ getTracks: () => [{ stop: () => { stopped++; } }] }); await opening;
  assert.equal(stopped, 1); assert.equal(video.srcObject, null);
});
test('不安全地址和权限拒绝给出可操作提示', async () => {
  const states = [];
  await createCamera({ secure: false, changed: state => states.push(state) }).open();
  assert.match(states.at(-1).message, /HTTPS/);
  await createCamera({ secure: true, changed: state => states.push(state), mediaDevices: { getUserMedia: async () => { throw { name: 'NotAllowedError' }; } } }).open();
  assert.match(states.at(-1).message, /权限/);
});
test('拍照按视频原始尺寸取帧，不使用预览CSS尺寸并释放画布', async () => {
  const video = { play: async () => {}, readyState: 2, videoWidth: 1920, videoHeight: 1440, clientWidth: 320 };
  const blob = new Blob(['photo'], { type: 'image/jpeg' });
  const calls = [];
  const canvas = { getContext: () => ({ drawImage: (...args) => calls.push(args) }),
    toBlob(done, type, quality) { assert.equal(this.width, 1920); assert.equal(this.height, 1440); assert.equal(type, 'image/jpeg'); assert.equal(quality, .95); done(blob); } };
  const camera = createCamera({ secure: true, video, createCanvas: () => canvas, mediaDevices: { getUserMedia: async () => ({ getTracks: () => [], getVideoTracks: () => [] }) } });
  await camera.open();
  assert.equal(await camera.capture(), blob);
  assert.deepEqual(calls, [[video, 0, 0, 1920, 1440]]);
  assert.equal(canvas.width, 0); assert.equal(canvas.height, 0);
  camera.stop();
});
test('尚无视频帧时不能生成空白照片', async () => {
  const camera = createCamera({ secure: true, video: { play: async () => {}, readyState: 1, videoWidth: 0, videoHeight: 0 },
    mediaDevices: { getUserMedia: async () => ({ getTracks: () => [], getVideoTracks: () => [] }) }, createCanvas: () => assert.fail('不能创建空画布') });
  await camera.open(); await assert.rejects(camera.capture(), /尚未就绪/); camera.stop();
});
test('摄像头开启后提供拍照按钮，不因网关未连接禁止本地取图', () => {
  const s = newZybState(); s.sourceMode = 'camera'; s.camera.on = true;
  const output = String(cameraView(s));
  assert.match(output, /拍照搜题/); assert.match(output, /关闭摄像头/);
  assert.doesNotMatch(output, /disabled/);
});
test('拍照编码期间切模式或离页，迟到照片不得进入搜题', async () => {
  let finish;
  const canvas = { getContext: () => ({ drawImage() {} }), toBlob(done) { finish = done; } };
  const camera = createCamera({ secure: true, video: { play: async () => {}, readyState: 2, videoWidth: 1280, videoHeight: 720 },
    mediaDevices: { getUserMedia: async () => ({ getTracks: () => [], getVideoTracks: () => [] }) }, createCanvas: () => canvas });
  await camera.open(); const capture = camera.capture(); camera.stop(); finish(new Blob(['photo']));
  await assert.rejects(capture, /已取消/); assert.equal(canvas.width, 0);
});
test('浏览器无法编码照片时提示重拍并释放画布', async () => {
  const canvas = { getContext: () => ({ drawImage() {} }), toBlob(done) { done(null); } };
  const camera = createCamera({ secure: true, video: { play: async () => {}, readyState: 2, videoWidth: 1280, videoHeight: 720 },
    mediaDevices: { getUserMedia: async () => ({ getTracks: () => [], getVideoTracks: () => [] }) }, createCanvas: () => canvas });
  await camera.open(); await assert.rejects(camera.capture(), /未能生成照片/);
  assert.equal(canvas.width, 0); camera.stop();
});
test('切换候选不会沿用上一题正文和旧 AI 结果', () => {
  const s = newZybState(); bindRender(s, record('old')); const snap = extractionSnapshot(s);
  s.sections.question.text = '旧正文'; bindRender(s, record('new'));
  assert.equal(s.sections.question.text, '');
  assert.equal(mergeExtraction(s, { ...record('old'), extraction: { question: { mode: 'text', text: '迟到结果' } } }, snap), false);
});
test('识别在途修改的正文和保存方式保留，未改的答案可合并', () => {
  const s = newZybState(); bindRender(s, record('r')); const snap = extractionSnapshot(s);
  s.sections.question = { mode: 'text', text: '人工核对正文' }; s.versions.question++;
  mergeExtraction(s, { ...record('r'), extraction: { question: { mode: 'image', text: '', reason: '图形' }, answer: { mode: 'text', text: '完整答案' } } }, snap);
  assert.equal(s.sections.question.text, '人工核对正文'); assert.equal(s.sections.question.mode, 'text');
  assert.equal(s.sections.answer.text, '完整答案');
});
test('刷新后的预留题卡恢复首次提交内容与回执', () => {
  const s = newZybState();
  bindRender(s, { ...record('r'), commit: { result: { uid: '几何1' }, payload: { subject: '数学', category: '几何', difficulty: 5, related_tags: [], labels: [], cause: '', sections: { question: { mode: 'image', text: '' }, answer: { mode: 'text', text: '首次提交正文' } } } } });
  assert.equal(s.result.uid, '几何1'); assert.equal(s.sections.answer.text, '首次提交正文');
});

test('按位置展示候选，异常坐标仍保留题号且人工草稿互不串题', () => {
  const s = newZybState();
  const search = { id: 'search-one', candidates: [{ index: 0, location: 0, title: '甲' }, { index: 1, location: 1, title: '乙' }, { index: 2, location: 0, title: '丙' }] };
  bindSearch(s, search);
  s.candidateMenu = true;
  assert.deepEqual(searchRegions(s).map(row => row.candidate_indices), [[0, 2], [1]]);
  const picks = String(candidatesView(s)).match(/data-action="zuoyebang.zybSelect" data-arg="\d+"/g) || [];
  assert.deepEqual(picks.map(row => row.match(/\d+"$/)[0]), ['0"', '2"'], '只列出当前位置的结果');
  const first = { ...record('first'), search_id: search.id, candidate: { index: 0, location: 0 } };
  const second = { ...record('second'), search_id: search.id, candidate: { index: 1, location: 1 } };
  s.selected = 0; bindCard(s, first); s.sections.question = { mode: 'text', text: '甲人工核对' }; s.dirty = true; stashCard(s);
  s.region = 1; s.selected = 1; bindCard(s, second);
  assert.equal(s.sections.question.text, '');
  s.region = 0; s.selected = 0; bindCard(s, first);
  assert.equal(s.sections.question.text, '甲人工核对'); assert.equal(s.dirty, true);
  bindSearch(s, search); assert.equal(s.renderIds['search-one:0'], 'first');
  bindSearch(s, { ...search, id: 'search-two' }); assert.deepEqual(s.renderIds, {});
});

test('旧版手机版和无版本预览可主动重新生成，原图裁切与已有创建预留保持原样', () => {
  const s = newZybState();
  s.search = { id: 'search-one' }; s.selected = 0;
  const old = { ...record('old'), search_id: s.search.id, candidate: { index: 0 } };
  for (const layout of [undefined, { version: 'mobile-360-v1' }]) {
    bindCard(s, { ...old, layout });
    assert.equal(canRegenerate(s), true);
    assert.match(String(previewView(s)), /重新生成手机版/);
  }
  for (const change of [{ source_kind: 'crop' }, { commit: {} }, { layout: { version: MOBILE_LAYOUT_VERSION } }]) {
    bindCard(s, { ...old, ...change });
    assert.equal(canRegenerate(s), false);
    assert.doesNotMatch(String(previewView(s)), /重新生成手机版/);
  }
});

test('新版题图接管当前候选并保留最新人工编辑和旧题草稿', () => {
  const s = newZybState(); s.search = { id: 'search-one' }; s.selected = 0;
  const old = { ...record('old'), search_id: s.search.id, candidate: { index: 0 } };
  bindCard(s, old); stashCard(s);
  s.form = { ...s.form, subject: '化学', category: '氧化还原', cause: '生成期间补写' };
  s.labels = ['需复习']; s.sections.answer = { mode: 'text', text: '保留人工完整解析' };
  s.versions.answer++; s.dirty = true;
  const edited = structuredClone({ form: s.form, labels: s.labels, sections: s.sections, versions: s.versions });
  const mobile = { ...old, id: 'mobile', layout: { version: MOBILE_LAYOUT_VERSION } };
  assert.equal(bindRegeneratedCard(s, mobile, old.id), true);
  assert.equal(s.renderIds['search-one:0'], mobile.id);
  assert.deepEqual({ form: s.form, labels: s.labels, sections: s.sections, versions: s.versions }, edited);
  assert.equal(s.dirty, true);
  assert.equal(s.drafts.old.sections.answer.text, edited.sections.answer.text);
  assert.equal(s.drafts.mobile.sections.answer.text, edited.sections.answer.text);
  bindCard(s, mobile);
  assert.equal(s.sections.answer.text, edited.sections.answer.text);
  assert.equal(bindRegeneratedCard(s, { ...mobile, id: 'late' }, old.id), false);
  assert.equal(s.render.id, mobile.id);
});

test('取图前只显示取图区，有结果后页头只留记录、换图与手机「更多」', () => {
  const s = newZybState();
  assert.equal(zybStage(s), 'empty'); assert.equal(String(toolbarView(s)), ''); assert.equal(String(mobileView(s, 'review')), '');
  assert.doesNotMatch(String(cameraView(s)), /开始搜题/, '未选图时不显示灰掉的搜题按钮');
  bindSearch(s, { id: 'search-one', image: { url: '/x', width: 10, height: 10 }, candidates: [{ index: 0, location: 0, title: '甲' }] });
  assert.equal(zybStage(s), 'result');
  const tools = String(toolbarView(s));
  for (const arg of ['history', 'source', 'more']) assert.match(tools, new RegExp(`zybTools" data-arg="${arg}"`));
  assert.doesNotMatch(tools, /zybRetake|zybPaste/, '取图方式收进「换图」菜单');
  const tabs = String(mobileView(s, 'review'));
  assert.match(tabs, /原卷/); assert.match(tabs, /识别结果/); assert.match(tabs, /data-arg="review" aria-pressed="true"/);
  assert.doesNotMatch(tabs, /题解/);
});

test('每题按结果版本展示，不再提供原图入库入口，标题公式渲染且 HTML 与图片不生效', () => {
  const s = newZybState();
  bindSearch(s, { id: 'search-one', image: { url: '/x', width: 10, height: 10 }, regions: [{ index: 0, candidate_indices: [0, 1], bounds: { x: 0, y: 0, width: 5, height: 5 } }],
    candidates: [{ index: 0, location: 0, title: '<b>x</b> 求 $x^2$ ![a](javascript:1)' }, { index: 1, location: 0, title: '乙' }] });
  const out = String(candidatesView(s));
  assert.match(out, /aria-label="结果 1"/); assert.match(out, /aria-label="结果 2"/); assert.doesNotMatch(out, /zybKeep/); assert.match(out, /录入默认用结果 1/);
  assert.doesNotMatch(out, /<b>x|javascript|<img/, '结果切换只显示序号，不渲染上游标题');
  assert.match(String(titleHtml('[图片 1] ![[p.png]]')), /\[图片 2\]/);
});

const paper = () => ({ id: 'search-one', image: { url: '/x', width: 400, height: 300 },
  regions: [{ index: 0, candidate_indices: [0, 1], bounds: { x: 0, y: 0, width: 100, height: 80 } },
    { index: 1, candidate_indices: [], bounds: { x: 0, y: 100, width: 100, height: 80 } },
    { index: 2, candidate_indices: [] }],
  candidates: [{ index: 0, location: 0, title: '甲' }, { index: 1, location: 0, title: '乙' }] });

test('页内不再直接入库：确认条只提供勾选、全选与加入录入', () => {
  const s = newZybState(); bindSearch(s, paper());
  let bar = String(confirmView(s));
  assert.match(bar, /加入录入（0）/); assert.match(bar, /zybSubmit/); assert.match(bar, /录入本题/); assert.match(bar, /zybPickCurrent" aria-pressed="false"/);
  assert.doesNotMatch(bar, /加入错题本|zybReview|zybCommit/);
  assert.match(bar, /全选/);
  s.picked[regionKey(0)] = true;
  bar = String(confirmView(s));
  assert.match(bar, /加入录入（1）/); assert.match(bar, /zybPickCurrent" aria-pressed="true"/); assert.match(bar, /已选 1 题/);
  s.entered[regionKey(0)] = 'eit-1'; delete s.picked[regionKey(0)];
  bar = String(confirmView(s));
  assert.match(bar, /去审核中心/); assert.match(bar, /本题已加入录入/); assert.match(bar, /zybPickCurrent" aria-pressed="true" disabled/);
});

test('可勾选位置需有候选或题框；没有坐标也没有候选的位置不能勾选', () => {
  const s = newZybState(); bindSearch(s, paper());
  assert.deepEqual([0, 1, 2].map(index => pickable(s, index)), [true, true, false]);
  const badges = String(badgesView(s));
  assert.equal((badges.match(/zybCheck/g) || []).length, 2, '只有带题框的位置在原卷上显示序号勾选框');
  assert.match(badges, /data-x="0.000" data-y="33.333"/);
  assert.doesNotMatch(String(queueView(s)), /zybCheck/, '自动题框不再重复列出题号');
  assert.match(String(queueView(s)), /部分题目没有坐标/);
  s.entered[regionKey(1)] = 'eit-1';
  assert.match(String(badgesView(s)), /第 02 题已加入录入"[^>]* checked disabled/);
  s.showBoxes = false; assert.equal(String(badgesView(s)), '');
});

test('识别结果「更多」里的渲染记录含来源、排版与图片指纹', () => {
  const s = newZybState(); bindSearch(s, { ...paper(), service: { official_url: 'https://x' } });
  assert.match(String(renderLogView(s)), /当前没有渲染记录/);
  s.render = { id: 'r', status: 'ready', layout: { version: MOBILE_LAYOUT_VERSION }, completed_at: 1, source_images: 2, images: { question: { sha256: 'aaa' }, answer: { sha256: 'bbb' } } };
  const log = String(renderLogView(s));
  assert.match(log, /作业帮官方服务/); assert.match(log, /手机宽度排版/); assert.match(log, /aaa \/ bbb/);
});

test('提交只带选中位置、人工调整的题框与画框', () => {
  const s = newZybState(); bindSearch(s, paper());
  s.picked = { [regionKey(0)]: true, [regionKey(1)]: true, [drawnKey('d1')]: true };
  s.selected = 1; s.boxes[1] = { x: 1.234, y: 100, width: 90, height: 80.005 };
  s.drawn = [{ id: 'd1', x: 200, y: 10, width: 50.5, height: 40 }];
  assert.equal(pickedCount(s), 3);
  assert.deepEqual(entryItems(s).map(row => row.item), [
    { location: 0 },
    { location: 1, bounds: { x: 1.23, y: 100, width: 90, height: 80.01 } },
    { drawn: true, bounds: { x: 200, y: 10, width: 50.5, height: 40 } }]);
  const queue = String(queueView(s));
  assert.match(queue, /画框 1/); assert.match(queue, /zybUndraw/);
});

test('画框模式提示操作，换一张搜题清空勾选与画框', () => {
  const s = newZybState(); bindSearch(s, paper());
  s.drawing = true;
  assert.match(String(paperToolsView(s)), /完成画框/); assert.match(String(paperToolsView(s)), /拖出漏识别的题目/);
  s.picked[regionKey(0)] = true; s.drawn = [{ id: 'd1', x: 1, y: 1, width: 5, height: 5 }]; s.entered[regionKey(1)] = 'x';
  bindSearch(s, { ...paper(), id: 'search-two' });
  assert.deepEqual([s.picked, s.drawn, s.entered, s.drawing], [{}, [], {}, false]);
});
