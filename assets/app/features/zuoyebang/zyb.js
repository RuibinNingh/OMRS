/** 作业帮工作区控制器：取图即搜、自动显示首题结果；勾选或画框后提交录入任务，后台生成草稿在审核中心确认。 */
import { get, post } from '../../core/api.js';
import { uploadImage } from '../../core/uploads.js';
import { render, morph } from '../../core/dom.js';
import { bindFileDrop } from '../../ui/filedrop.js';
import { confirm } from '../../ui/dialog.js';
import { openImageViewer } from '../../ui/image-viewer.js';
import { createCamera } from './zyb-camera.js';
import { createAccountMenu } from './zyb-account.js';
import { sameService } from '../../domain/zuoyebang-service.js';
import { newZybState, bindCard, bindSearch, stashCard, canRegenerate, bindRegeneratedCard, searchRegions, regionBounds, candidateKey, regionKey, drawnKey, pickable, entryItems } from './zyb-state.js';
import * as view from './zyb-view.js';
import { createPaper } from './zyb-paper.js';
import { createResponsiveUI } from './zyb-responsive.js';
import { createMenus } from './zyb-menus.js';
import { restoreWorkspace, WORKSPACE_KEY as KEY } from './zyb-restore.js';
const S = newZybState();
let jobContext = null, revision = 0, resumeActive = null;
const need = result => { if (!result.ok) throw new Error(result.error?.message || '请求失败'); return result.data; };

export function createZuoyebang(root, ctx) {
  const host = root, drops = new WeakSet();
  let alive = true, entered = false, entryEpoch = 0, timer = null, inputRequest = 0, selectionRequest = 0;
  render(host, view.roots());
  S.accountPanel = '';
  const accountMenu = createAccountMenu(host, S, paint);
  const camera = createCamera({ video: host.querySelector('#zyb-video'), changed: state => {
    S.camera = state;
    if (!alive) return;
    const placeholder = host.querySelector('#zyb-camera-placeholder');
    placeholder.hidden = state.on;
    placeholder.textContent = state.message;
    paint();
  } });
  const responsive = createResponsiveUI(host, S, () => paint());
  const paper = createPaper(host, S, { select: index => { responsive.reviewFromPaper(); return region(index); }, changed: () => { remember(); paint(); } });
  function remember() {
    stashCard(S);
    try { sessionStorage.setItem(KEY, JSON.stringify({ render_id: S.render?.id, search_id: S.search?.id, selected: S.selected, sourceMode: S.sourceMode,
      region: S.region, boxes: S.boxes, drafts: S.drafts, renderIds: S.renderIds, savedLocations: S.savedLocations,
      picked: S.picked, drawn: S.drawn, entered: S.entered, job: S.job, jobContext })); }
    catch (_error) { /* 存储不可用时仍保留当前会话的工作区。 */ }
  }
  function status(message, error = false) { S.message = message; S.error = error; paint(); }
  function paint() {
    if (!alive) { resumeActive?.(); return; }
    const cameraActive = S.camera.on || S.camera.pending, stage = view.stageOf(S), workspace = host.querySelector('.zyb-workspace');
    workspace.dataset.stage = stage;
    workspace.classList.toggle('is-camera', cameraActive);
    responsive.paint(workspace);
    for (const [id, renderView] of [['account', view.accountView], ['toolbar', view.toolbarView], ['camera-controls', view.cameraView], ['upload', view.uploadView],
      ['source-modes', view.sourceModesView], ['source-preview', view.sourcePreviewView], ['paste', view.pasteView],
      ['mobile-view', () => view.mobileView(S, responsive.page())],
      ['paper-tools', view.paperToolsView], ['badges', view.badgesView], ['queue', view.queueView], ['candidates', view.candidatesView], ['preview', view.previewView], ['confirm', view.confirmView], ['history', view.historyView]]) {
      morph(host.querySelector(`#zyb-${id}`), renderView(S));
    }
    const node = host.querySelector('#zyb-status');
    node.textContent = S.message;
    node.classList.toggle('is-error', S.error);
    node.setAttribute('role', S.error ? 'alert' : 'status');
    host.querySelector('#zyb-camera-source').hidden = S.sourceMode !== 'camera' || ((!!S.file || stage === 'result') && !cameraActive);
    host.querySelector('#zyb-upload').hidden = S.sourceMode !== 'upload';
    host.querySelector('#zyb-source-preview').hidden = S.sourceMode === 'camera' && cameraActive;
    host.querySelector('.zyb-input').classList.toggle('has-image', !!S.file || !!S.search?.image);
    host.querySelector('#zyb-paper').hidden = !S.search?.image || cameraActive;
    paper.paint();
    const zone = host.querySelector('#zyb-upload [data-filedrop]');
    if (zone && !drops.has(zone)) { drops.add(zone); bindFileDrop(zone, files => pick(files[0]), () => status('请选择 JPG、PNG 或 WebP 图片', true)); }
  }
  async function refresh() {
    const token = revision;
    const [account, records, config] = await Promise.all([get('/api/zuoyebang/status'), get('/api/zuoyebang/history'), get('/api/zuoyebang/service')]);
    if (!alive || token !== revision) return;
    // 状态响应自带冻结配置，避免并行读取的新旧配置与账号观察混配。
    const service = account.ok ? account.data.service : config.ok ? config.data.service : S.service;
    if (!sameService(S.service, service)) S.session = null;
    S.service = service;
    if (account.ok) { S.session = account.data; S.sessionError = ''; }
    else S.sessionError = account.error.message;
    if (records.ok) S.history = records.data.records;
    paint();
  }
  async function discardEdits() {
    return !S.dirty || await confirm('切换题目会清空当前正文编辑', { hint: '科目、分类等上下文会保留。', okText: '切换题目' });
  }
  function validImage(file) {
    return ['image/png', 'image/jpeg', 'image/webp'].includes(file.type) && file.size > 0 && file.size <= 8 * 1024 * 1024;
  }
  function useImage(file, mode) {
    revision += 1;
    responsive.toReview();
    if (S.fileUrl) URL.revokeObjectURL(S.fileUrl);
    S.file = file; S.fileUrl = URL.createObjectURL(file); S.sourceMode = mode;
    bindSearch(S, null); S.region = null; S.selected = null; S.dirty = false; S.role = 'question'; S.showHtml = false;
    camera.stop();
    remember(); status('图片已选择，可以开始搜题');
  }
  async function pick(file) {
    if (!alive || !entered || S.busy || S.job || !file) return;
    const request = ++inputRequest, token = revision, entry = entryEpoch;
    if (!validImage(file)) { status('请选择不超过8MB的 JPG、PNG 或 WebP 图片', true); return; }
    if (!await discardEdits() || !alive || !entered || entry !== entryEpoch || token !== revision || request !== inputRequest || S.busy || S.job) return;
    useImage(file, 'upload');
    // 与原生拍照搜题一致：选图、拖入或粘贴后直接搜题；服务未就绪时保留图片待手动搜题。
    if (S.session?.local_session_ready) await search();
  }
  function source(mode) {
    if (!['camera', 'upload'].includes(mode) || mode === S.sourceMode || S.busy === 'capture') return;
    inputRequest += 1; S.sourceMode = mode; camera.stop(); remember(); paint();
  }
  async function capture() {
    if (!alive || !entered || S.busy || S.job || !S.camera.on) return;
    const request = ++inputRequest, token = revision, entry = entryEpoch;
    const current = () => alive && entered && request === inputRequest && token === revision && entry === entryEpoch;
    if (!await discardEdits() || !current() || S.busy || S.job) return;
    S.busy = 'capture'; paint();
    try {
      const blob = await camera.capture();
      if (!current()) return;
      const file = new File([blob], `photo-${Date.now()}.jpg`, { type: blob.type });
      if (!validImage(file)) throw new Error('照片超过8MB或无法读取，请重拍或上传图片');
      S.busy = ''; useImage(file, 'camera');
      if (S.session?.local_session_ready) await search();
      else status('照片已保留，连接作业帮服务后可开始搜题');
    } catch (error) { if (current()) status(error.message, true); }
    finally { if (S.busy === 'capture' && request === inputRequest) { S.busy = ''; paint(); } }
  }
  function onPaste(event) {
    if (!alive || !entered || S.busy || S.job || event.target.closest?.('input, textarea, [contenteditable="true"]')) return;
    const file = [...(event.clipboardData?.items || [])].find(item => item.kind === 'file' && item.type.startsWith('image/'))?.getAsFile();
    if (!file) return;
    event.preventDefault(); event.stopImmediatePropagation(); void pick(file);
  }
  async function paste() {
    if (!alive || !entered || S.busy || S.job) return;
    if (!navigator.clipboard?.read) { status('浏览器不支持读取剪贴板，请用 Ctrl / ⌘ + V', true); return; }
    const request = ++inputRequest, token = revision, entry = entryEpoch;
    const current = () => alive && entered && request === inputRequest && token === revision && entry === entryEpoch;
    try {
      const items = await navigator.clipboard.read();
      for (const item of items) {
        const type = item.types.find(value => value.startsWith('image/'));
        if (!type) continue;
        const blob = await item.getType(type);
        if (current()) await pick(new File([blob], `clipboard-${Date.now()}.${type.split('/')[1]}`, { type }));
        return;
      }
      if (current()) status('剪贴板里没有图片，请复制图片后重试', true);
    } catch (_error) { if (current()) status('无法读取剪贴板，请允许访问或使用 Ctrl / ⌘ + V', true); }
  }
  const renderChanged = () => jobContext?.render && (jobContext.render.search_id !== S.search?.id || jobContext.render.candidate_index !== S.selected);
  async function startJob(type, payload) {
    const token = revision;
    S.busy = type; remember(); status({ search: '作业帮正在搜题…', render: '正在生成题目与完整答案预览…', source: '正在保留原题图片…' }[type]);
    try {
      const result = need(await post('/api/zuoyebang/jobs', { type, ...payload }));
      if (token !== revision) return;
      S.job = { id: result.job.id, type };
      remember(); if (alive) await poll(); else resumeActive?.();
    } catch (error) { if (token === revision) {
      S.busy = '';
      if (type === 'render' && renderChanged()) { jobContext = null; await renderSelected(); return; }
      jobContext = null; remember(); status(error.message, true);
    } }
  }
  async function poll() {
    clearTimeout(timer);
    if (!alive || !entered || !S.job) return;
    const identity = S.job.id, token = revision;
    const response = await get(`/api/zuoyebang/job?id=${encodeURIComponent(identity)}`);
    if (!alive || !entered || token !== revision || S.job?.id !== identity) return;
    if (!response.ok) { S.busy = ''; status(`${response.error.message}；任务记录已保留，重新进入工作区可继续读取`, true); return; }
    const job = response.data.job;
    if (job.status === 'running') { timer = setTimeout(poll, 1000); return; }
    S.job = null; S.busy = '';
    // 取最后一次选择，串行生成，避免快速点击挤满后端作业或显示旧题。
    if (job.type === 'render' && renderChanged()) { jobContext = null; await renderSelected(); return; }
    if (job.status === 'failed') { jobContext = null; remember(); status(job.error, true); void refresh(); return; }
    const record = job.result;
    if (job.type === 'search') {
      bindSearch(S, record);
      if (!record.candidates.length && !searchRegions(S).some(row => row.bounds)) { S.drawing = !!record.image; if (S.drawing) responsive.toSource(); }
      status(record.candidates.length ? `找到 ${searchRegions(S).length} 道题，勾选要录入的题后点「加入录入」` : '没有找到匹配题目，请在原图上画框选出要录入的题');
    }
    else if (job.type === 'render' || job.type === 'source') {
      if (jobContext?.regenerate) {
        if (bindRegeneratedCard(S, record, jobContext.regenerate)) status('手机预览已生成，人工编辑已保留，请核对题目与答案');
      } else { bindCard(S, record); status(S.result ? '这道题已在错题本中' : S.entered[regionKey(S.region)] ? '这道题已加入录入，可在审核中心确认' : '勾选要录入的题，可到审核中心核对并换候选'); }
    }
    jobContext = null; remember(); void refresh();
    if (job.type === 'search') { if (!await autoSubmit()) void autoPick(); }
  }
  /** 搜题完成后像原生搜题一样直接展示第一道有结果的题，不必先点题框和候选。 */
  async function autoPick() {
    if (!alive || !entered || !S.search || S.render || S.busy || S.job || Number.isInteger(S.selected)) return;
    const rows = searchRegions(S), first = rows.find(row => row.candidate_indices?.length) || rows[0];
    if (first) await region(first.index);
  }
  /** 只有一道题且有结果时跳过选择，直接加入录入。 */
  async function autoSubmit() {
    const rows = searchRegions(S);
    if (rows.length !== 1 || !rows[0].candidate_indices?.length || S.drawn.length) return false;
    S.picked = { [regionKey(rows[0].index)]: true };
    await submit({ single: true });
    void autoPick();
    return true;
  }
  function check(key, checked) {
    if (S.busy || S.job || S.submitting || S.entered[key]) return;
    const [kind, value] = String(key).split(':');
    if (kind === 'loc' && !pickable(S, Number(value))) return;
    if (kind === 'box' && !S.drawn.some(box => box.id === value)) return;
    S.picked = { ...S.picked, [key]: checked ?? !S.picked[key] };
    remember(); paint();
  }
  function pickAll() {
    if (S.busy || S.job || S.submitting) return;
    const rows = searchRegions(S).filter(row => pickable(S, row.index) && !S.entered[regionKey(row.index)]);
    const all = rows.every(row => S.picked[regionKey(row.index)]);
    const picked = { ...S.picked };
    rows.forEach(row => { picked[regionKey(row.index)] = !all; });
    S.picked = picked; remember(); paint();
  }
  function draw() {
    if (S.busy || S.job || !S.search?.image) return;
    S.drawing = !S.drawing; S.adjusting = false; if (S.drawing) S.showBoxes = true;
    remember(); paint();
  }
  function undraw(id) {
    if (S.busy || S.job || S.submitting || S.entered[drawnKey(id)]) return;
    S.drawn = S.drawn.filter(box => box.id !== id);
    const picked = { ...S.picked }; delete picked[drawnKey(id)]; S.picked = picked;
    remember(); paint();
  }
  async function submit({ single = false } = {}) {
    if (S.busy || S.job || S.submitting || !S.search) return;
    const rows = entryItems(S).filter(row => !S.entered[row.key]);
    if (!rows.length) { status('请先勾选要录入的题', true); return; }
    const token = revision, search = S.search.id;
    S.submitting = true; paint();
    try {
      const result = need(await post('/api/entry/submit', { search_id: search, items: rows.map(row => row.item) }));
      if (token !== revision || S.search?.id !== search) return;
      const entered = { ...S.entered }, picked = { ...S.picked };
      rows.forEach((row, i) => { entered[row.key] = result.items[i]?.id || true; delete picked[row.key]; });
      S.entered = entered; S.picked = picked; S.drawing = false;
      ctx.bus?.emit?.('entry:submitted', result);
      remember();
      status(single ? '只有一道题，已直接加入录入；草稿生成后在审核中心确认' : `已加入录入 ${rows.length} 道，草稿生成后在审核中心确认${result.created < rows.length ? `（${rows.length - result.created} 道此前已加入）` : ''}`);
    } catch (error) { if (token === revision) status(`${error.message}；勾选已保留，可重试`, true); }
    finally { S.submitting = false; paint(); }
  }
  function openReview() { ctx.router.go('ai-review?type=draft'); }
  function step(delta) {
    const rows = searchRegions(S), at = rows.findIndex(row => row.index === S.region);
    if (rows.length) void region(rows[(at + delta + rows.length) % rows.length].index);
  }
  function nth(position) {
    const candidates = S.search?.candidates.filter(candidate => Number(candidate.location) === S.region) || [];
    if (candidates[position]) void select(candidates[position].index);
  }
  function retake() {
    if (S.busy || S.job) return;
    inputRequest += 1; S.sourceMode = 'camera'; responsive.toSource(); remember();
    if (!S.camera.on && !S.camera.pending) camera.toggle();
    paint();
  }
  async function search() {
    if (S.busy || S.job || !S.file) return;
    const before = revision;
    if (!await discardEdits() || !alive || !entered || before !== revision || S.busy || S.job) return;
    const file = S.file, token = ++revision;
    bindSearch(S, null); S.role = 'question'; S.showHtml = false;
    jobContext = null; remember();
    S.busy = 'search'; status('正在上传搜题图片…');
    try {
      const image = await uploadImage(file, { purpose: 'zuoyebang' });
      if (!alive || token !== revision || S.file !== file) { if (S.file === file && !S.job) S.busy = ''; paint(); return; }
      await startJob('search', { image });
    } catch (error) { if (token === revision) { S.busy = ''; status(error.message, true); } }
  }
  async function select(index) {
    index = Number(index);
    if ((S.busy && S.busy !== 'render') || (S.job && S.job.type !== 'render') || !S.search?.candidates.some(candidate => candidate.index === index)) return;
    if (index === S.selected && (S.render || S.busy || S.job)) return;
    const token = revision, request = ++selectionRequest, entry = entryEpoch;
    stashCard(S);
    if (!alive || !entered || token !== revision || request !== selectionRequest || entry !== entryEpoch) return;
    S.region = Number(S.search.candidates.find(candidate => candidate.index === index).location);
    S.selected = index; S.render = null; S.result = null; S.dirty = false; S.role = 'question'; S.showHtml = false;
    if (S.busy === 'render' || S.job?.type === 'render') {
      const retryPoll = !S.busy;
      S.busy = 'render'; remember(); status('已切换候选，正在准备所选题目的预览…');
      if (retryPoll) void poll();
      return;
    }
    await renderSelected();
  }
  async function cachedCard(bounds = null) {
    const token = revision, key = candidateKey(S), cached = S.renderIds[key];
    if (cached) {
      S.busy = 'render'; paint();
      const response = await get(`/api/zuoyebang/record?id=${encodeURIComponent(cached)}`);
      if (token !== revision) return true;
      S.busy = '';
      if (candidateKey(S) !== key) { if (alive && entered) await renderSelected(); else resumeActive?.(); return true; }
      if (response.ok && (!bounds || Object.keys(bounds).every(k => response.data.record.bounds?.[k] === bounds[k]))) {
        bindCard(S, response.data.record); remember(); paint(); return true;
      }
      delete S.renderIds[key];
    }
    return false;
  }
  async function renderSelected() {
    if (S.busy || S.job || !S.search || !Number.isInteger(S.selected)) return;
    revision += 1;
    if (await cachedCard()) return;
    if (!alive || !entered) { resumeActive?.(); return; }
    jobContext = { render: { search_id: S.search.id, candidate_index: S.selected } };
    await startJob('render', { search_id: S.search.id, candidate_index: S.selected });
  }
  async function regenerate() {
    if (S.busy || S.job || !canRegenerate(S)) return;
    revision += 1;
    stashCard(S);
    jobContext = { render: { search_id: S.search.id, candidate_index: S.selected }, regenerate: S.render.id };
    await startJob('render', { search_id: S.search.id, candidate_index: S.selected });
  }
  async function region(index) {
    index = Number(index);
    if ((S.busy && S.busy !== 'render') || (S.job && S.job.type !== 'render')) return;
    const row = searchRegions(S).find(item => item.index === index);
    if (!row) return;
    stashCard(S); S.adjusting = false; S.region = index;
    if (row.candidate_indices.length) return select(row.candidate_indices[0]);
    S.selected = null; S.render = null; S.result = null; S.dirty = false;
    if (!S.busy && !S.job) { revision += 1; await cachedCard(regionBounds(S)); }
    remember(); paint();
  }
  function setZoom(zoom) { S.zoom = zoom === 'actual' ? 'actual' : 'fit'; paint(); }
  function showCode(role) { S.showHtml = S.role === role ? !S.showHtml : true; S.role = role; paint(); }
  function openViewer(role) { const images = ['question', 'answer'].filter(name => S.render?.images[name]?.url); openImageViewer(images.map(name => ({ src: S.render.images[name].url, label: name === 'question' ? '完整题目渲染图' : '完整答案渲染图' })), Math.max(0, images.indexOf(role || S.role))); }
  function openSettings() { accountMenu.close(); ctx.router.go('settings?section=zuoyebang'); }
  const account = openSettings, login = openSettings; // 旧入口不再操作账号
  async function openHistory(identity) {
    if (S.busy || S.job || !await discardEdits()) return;
    const token = ++revision;
    try { const result = need(await get(`/api/zuoyebang/record?id=${encodeURIComponent(identity)}`)); if (!alive || token !== revision) return;
      stashCard(S); responsive.toReview(); menus.closeDrawer();
      camera.stop();
      if (S.fileUrl) URL.revokeObjectURL(S.fileUrl);
      S.file = null; S.fileUrl = '';
      if (result.record.kind === 'search') { bindSearch(S, result.record); S.role = 'question'; remember(); status('已恢复保存的搜索结果'); void autoPick(); return; }
      else {
        const parent = result.record.search_id ? await get(`/api/zuoyebang/record?id=${encodeURIComponent(result.record.search_id)}`) : null;
        if (!alive || token !== revision) return;
        if (parent?.ok) bindSearch(S, parent.data.record); else S.search = null;
        S.region = Number.isInteger(result.record.candidate?.location) ? result.record.candidate.location : null;
        S.selected = result.record.candidate?.index ?? null; bindCard(S, result.record);
      }
      S.role = 'question'; remember(); status('已恢复保存的来源与核对记录');
    } catch (error) { status(error.message, true); }
  }
  const pickFile = () => { if (!S.busy && !S.job) host.querySelector('#zyb-image')?.click(); };
  const menus = createMenus(S, { retake, paste, pick: pickFile, service: () => accountMenu.show('main'), html: showCode, zoom: setZoom, expand: openViewer });
  document.addEventListener('paste', onPaste, true);
  paint();
  async function enter() {
    entered = true;
    const entry = ++entryEpoch, token = revision;
    const current = () => alive && entered && entry === entryEpoch && token === revision;
    if (!S.fileUrl && S.file) S.fileUrl = URL.createObjectURL(S.file);
    await refresh();
    if (!current()) return;
    if (!S.render && !S.search) {
      try { jobContext = await restoreWorkspace(S, { current, read: async id => need(await get(`/api/zuoyebang/record?id=${encodeURIComponent(id)}`)).record }); }
      catch (error) { if (current()) status(`保存的来源无法读取：${error.message}`, true); }
    }
    if (!current()) return;
    paint(); if (S.job) { S.busy = S.job.type; void poll(); }
    else if (!S.render) void renderSelected();
  }
  function leave() { entered = false; entryEpoch += 1; inputRequest += 1; if (S.busy === 'capture') S.busy = ''; accountMenu.close(); camera.stop(); clearTimeout(timer); remember(); }
  function resume() { if (alive && entered) { paint(); void refresh(); if (S.job) void poll(); else if (!S.render) void renderSelected(); } }
  resumeActive = resume;
  return { enter, leave, search, select, region,
    next: () => step(1), prev: () => step(-1), nth, retake,
    mobileView: page => responsive.show(page), tools: (anchor, kind) => menus.tools(anchor, kind), more: anchor => menus.more(anchor), pick: pickFile,
    canSubmit: () => !S.busy && !S.job && !S.submitting && entryItems(S).some(row => !S.entered[row.key]), renderId: () => S.render?.id || '',
    boxes: () => { if (!S.drawing && !S.adjusting) { S.showBoxes = !S.showBoxes; remember(); paint(); } },
    adjust: () => { if (!S.busy && !S.job && regionBounds(S)) { S.adjusting = !S.adjusting; S.drawing = false; S.showBoxes = true; paint(); } },
    check, pickAll, pickCurrent: () => { if (S.region != null) check(regionKey(S.region)); }, draw, undraw, submit: () => submit(), review: openReview,
    capture, source, paste, render: renderSelected, regenerate, account, login, settings: openSettings, history: openHistory,
    menu: page => accountMenu.show(page), camera: () => camera.toggle(),
    role: role => { if (['question', 'answer'].includes(role)) { S.role = role; paint(); } }, zoom: setZoom, html: showCode, expand: openViewer,
    dispose() { paper.dispose(); accountMenu.dispose(); menus.dispose(); alive = false; if (resumeActive === resume) resumeActive = null; leave(); document.removeEventListener('paste', onPaste, true); if (S.fileUrl) URL.revokeObjectURL(S.fileUrl); S.fileUrl = ''; },
  };
}
