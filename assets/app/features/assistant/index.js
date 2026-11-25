import { imageValue } from '../../core/uploads.js';
import { refRenderer, syncAssistantNav } from './references.js';
export { syncAssistantNav } from './references.js';
import { createAssistantHistory } from './history.js';
/**
 * AI 助手页（#/assistant）：对话列表、运行轨迹、确认与撤销、检查器。
 * 数据：/api/agent/*（AI/api.md）。发消息后长轮询 /api/agent/events 取增量事件，state.js 归约，view.js 渲染，
 * 各区域分别 morph。写入后经 domain 层刷新题目数据、Session 与题目缓存。见 AI/frontend/assistant.md。
 */
import { html } from '../../core/html.js';
import { morph } from '../../core/dom.js';
import { get, post } from '../../core/api.js';
import { icon } from '../../ui/icon.js';
import { toast } from '../../ui/toast.js';
import { dialog } from '../../ui/dialog.js';
import { openImageViewer } from '../../ui/image-viewer.js';
import { reloadData } from '../../domain/data.js';
import { copyText, refreshSessions } from '../../domain/sessions.js';
import { invalidateQuestions, viewQ } from '../../domain/question/index.js';
import { publishDraftChange, setDraftActivity } from '../../domain/drafts.js';
import { loadTaxonomy } from '../../domain/taxonomy.js';
import { applyEvent, newRun, historyItems, isStopping } from './state.js';
import { setRefRenderer, toolTitle } from './tools-view.js';
import { SUGS, dockView, headView, railView, streamView } from './view.js';
import { inspView } from './insp-view.js';
import { MAX_ATTACHMENTS, prepareImageFile, imageSrc } from './attachments.js';
import { createDraftCards } from './draft-cards.js';
import { createReviewCards } from './review-cards.js';
import { createReviewPanel } from '../../domain/ai-review.js';
import { bindAssistantInteractions } from './interactions.js';
import { bindAssistantViewport } from './mobile-layout.js';
import { createPermissions } from './permissions.js';
let C = null;
function createController(root, { router, bus }) {
  const S = { status: null, convs: [], convId: null, items: [], msgs: 0, attachments: [], imageNo: 1, open: new Set(), closed: new Set(), runSel: null,
    liveRun: null, lastRun: null, popOpen: false, stick: true, inspOpen: false, railOpen: false, permissionMode: 'manual', permissionBusy: false,
    uiVer: 0, draftVer: 0, draftCropMode: 'manual', drafts: {}, sugs: SUGS, alive: true, convRequest: 0,
    listCursor: '', listMore: false, listBusy: false, historyCursor: '', historyMore: false, historyBusy: false, listRequest: 0,
    attachmentGeneration: 0, pendingFiles: 0, longOpen: new Set(), traceClosed: new Set(), inputValue: '', inputActive: false, composing: false };
  morph(root, html`<div class="ast" data-rail="closed" data-insp="closed">
    <div class="ast-scrim" data-action="assistant.closeDrawers"></div>
    <aside class="ast-card ast-rail" id="ast-rail" aria-label="对话列表"></aside>
    <section class="ast-card ast-main" aria-label="对话"><header class="ast-head"><button type="button" class="ui-btn ui-btn--ghost ui-btn--icon ast-app-toggle" data-action="app.drawer" aria-label="打开主导航">${icon('menu')}</button><div id="ast-head"></div></header>
      <div class="ast-scroll" id="ast-scroll"><div class="ast-stream" id="ast-stream" aria-live="polite"></div></div>
      <div class="ast-dockwrap"><button type="button" class="ui-btn ui-btn--sm ast-jump" data-action="assistant.jump" hidden>${icon('arrow-down')}回到最新</button>
      <div class="ast-dock" id="ast-dock"></div></div><div class="ast-drop" role="status" aria-live="polite">松开即可添加图片</div></section>
    <aside class="ast-card ast-insp" id="ast-insp" aria-label="运行详情"></aside></div>`);
  const $ = id => root.querySelector('#' + id);
  const shell = root.querySelector('.ast');
  const scroller = $('ast-scroll');
  const main = root.querySelector('.ast-main');
  const content = root.closest('.content');
  content?.classList.add('is-assistant');
  let frame = 0;
  let ticker = 0;
  setRefRenderer(refRenderer);
  function paint() {
    frame = 0;
    if (!S.alive) return;
    const now = performance.now();
    shell.dataset.rail = S.railOpen ? 'open' : 'closed';
    shell.dataset.insp = S.inspOpen ? 'open' : 'closed';
    morph($('ast-rail'), railView(S));
    morph($('ast-head'), headView(S));
    morph($('ast-stream'), streamView(S, now));
    const input = $('ast-input');
    const draft = input ? input.value : '';
    morph($('ast-dock'), dockView(S, now));
    if ($('ast-input') && !$('ast-input').value && draft) $('ast-input').value = draft;
    sizeInput();
    morph($('ast-insp'), inspView(S, now));
    if (S.stick) scroller.scrollTop = scroller.scrollHeight;
    root.querySelector('.ast-jump').hidden = S.stick || !S.liveRun;
  }
  const schedule = () => { if (!frame) frame = requestAnimationFrame(paint); };
  const draftCards = createDraftCards(S, schedule);
  const reviewPanel = createReviewPanel({ router, bus, onClose: () => { if (S.alive) { void reviewCards.refresh(); refreshDrafts(); } } });
  const reviewCards = createReviewCards(S, schedule, { bus, open: reviewPanel.open, onApplied: async () => {
    invalidateQuestions(); await Promise.all([reloadData(), refreshSessions(), loadList()]);
  } });
  const permissions = createPermissions(S, { schedule, notify: message => toast(message, { kind: 'error' }), refresh: () => reviewCards.refresh() });
  const refreshDrafts = ids => draftCards.refresh(ids);
  const detectDraft = id => draftCards.detect(id, message => toast(message, { kind: 'error' }));
  // 贴底跟随：只有用户自己往上滚才停止跟随；滚回底部恢复
  const atBottom = () => scroller.scrollTop + scroller.clientHeight >= scroller.scrollHeight - 48;
  const onUserScroll = () => requestAnimationFrame(() => { S.stick = atBottom(); root.querySelector('.ast-jump').hidden = S.stick || !S.liveRun; });
  scroller.addEventListener('wheel', onUserScroll, { passive: true });
  scroller.addEventListener('touchmove', onUserScroll, { passive: true });
  scroller.addEventListener('keyup', onUserScroll);
  const bump = () => { S.uiVer += 1; schedule(); };
  const viewport = bindAssistantViewport(shell, () => $('ast-input'));
  const { sizeInput, syncViewport } = viewport;
  function setLive(run) {
    const wasLive = !!S.liveRun;
    S.liveRun = run && run.status !== 'done' ? run : null;
    if (wasLive !== !!S.liveRun) setDraftActivity('assistant', !!S.liveRun);
    clearInterval(ticker);
    if (S.liveRun) ticker = setInterval(schedule, 250);
    syncAssistantNav(document, { ...S.status, active: S.liveRun ? [{ status: S.liveRun.status }] : [] });
  }

  const { loadList, loadHistory, loadRunEvents } = createAssistantHistory(S, { schedule, paint, scroller });

  async function load() {
    const [st] = await Promise.all([loadList(), draftCards.loadMode()]);
    const active = st?.active?.[0];
    const target = active?.conversation_id || S.convId || S.convs[0]?.id || null;
    if (target) await openConv(target); else schedule();
  }
  async function openConv(id) {
    const request = ++S.convRequest;
    S.attachmentGeneration += 1;
    S.pendingFiles = 0;
    S.longOpen.clear();
    schedule();
    const res = await get(`/api/agent/conversation?id=${encodeURIComponent(id)}&limit=20`);
    if (!S.alive || request !== S.convRequest) return;
    if (!res.ok) { toast(res.error?.message || '打开对话失败', { kind: 'error' }); return; }
    S.attachmentGeneration += 1;
    S.pendingFiles = 0;
    S.attachments = [];
    S.convId = id; S.railOpen = false; S.runSel = null; S.popOpen = false; S.stick = true;
    permissions.adopt(res.data.conversation);
    S.msgs = res.data.msgs;
    S.items = historyItems(res.data.items);
    S.historyMore = !!res.data.has_more; S.historyCursor = res.data.next_cursor || ''; S.historyBusy = false;
    S.imageNo = 1 + S.items.flatMap(it => it.type === 'user' ? (it.images || []) : []).reduce((n, image) => Math.max(n, Number(String(image.ref || '').replace('IMG-', '')) || 0), 0);
    const runs = S.items.filter(i => i.run).map(i => i.run);
    S.lastRun = runs[runs.length - 1] || null;
    const live = S.items.find(i => i.live);
    setLive(live ? live.run : null);
    if (live) follow(live.run);
    schedule();
    refreshDrafts(); void reviewCards.refresh();
  }

  async function follow(run) {
    if (run.following) return;
    run.following = true;
    while (S.alive && run.status !== 'done') {
      const res = await get(`/api/agent/events?run=${encodeURIComponent(run.id)}&after=${run.next}&limit=200&wait=20`, { timeout: 28000 });
      if (!S.alive) return;
      if (!res.ok) { await new Promise(r => setTimeout(r, 1500)); continue; }
      for (const ev of res.data.events) {
        applyEvent(run, ev);
        if (ev.type === 'tool.end' && ev.data?.status === 'done') {
          const step = run.byCall.get(ev.data.call_id);
          const id = ['create_draft', 'commit_draft', 'update_draft'].includes(step?.name) ? ev.data.result?.draft_id : null;
          if (id) publishDraftChange([id]);
          if (step?.name === 'create_category') void loadTaxonomy();
        }
      }
      run.next = res.data.next ?? run.next; run.eventsMore = !!res.data.has_more;
      if (res.data.compacted && run.status !== 'done') applyEvent(run, { type: 'run.end', t: run.clock.t, data: { reason: 'interrupted' } });
      schedule(); void reviewCards.refresh();
    }
    run.following = false;
    refreshDrafts(); void reviewCards.refresh();
    await finish(run);
  }
  async function finish(run) {
    const displayed = () => S.alive && S.convId === run.conv;
    if (displayed() && S.liveRun?.id === run.id) setLive(null);
    if (displayed()) S.lastRun = run;
    await loadList();
    if (displayed()) S.msgs = S.convs.find(c => c.id === S.convId)?.msgs ?? S.msgs;
    if (run.commits.length) {
      const uids = new Set();
      run.steps.forEach(s => { const a = s.args || {}; [a.uid, ...(a.uids || []), ...(a.items || []).map(i => i.uid)].filter(Boolean).forEach(u => uids.add(u)); });
      invalidateQuestions([...uids]);
      await Promise.all([reloadData(), refreshSessions()]);
      toast(`助手写入了 ${run.commits.length} 条记录，可在这次回答下方整体撤销`, { kind: 'success' });
    }
    bump();
  }
  function notifyAttachment(message) { toast(message, { kind: 'error' }); }
  async function addFiles(files) {
    const list = [...(files || [])];
    if (!list.length) return;
    const generation = S.attachmentGeneration;
    const accepted = list.slice(0, Math.max(0, MAX_ATTACHMENTS - S.attachments.length - S.pendingFiles));
    if (accepted.length !== list.length) notifyAttachment('一次最多 6 张');
    S.pendingFiles += accepted.length;
    schedule();
    for (const file of accepted) {
      try {
        const image = await prepareImageFile(file);
        if (S.alive && generation === S.attachmentGeneration) S.attachments.push(image);
      } catch (error) {
        if (S.alive && generation === S.attachmentGeneration) notifyAttachment(error.message || '图片读取失败');
      } finally {
        if (S.alive && generation === S.attachmentGeneration) S.pendingFiles -= 1;
      }
    }
    schedule();
  }
  async function send(text) {
    if (S.permissionBusy || isStopping(S.liveRun)) return false;
    if (S.pendingFiles) { notifyAttachment('请等图片处理完成后发送'); return false; }
    text = String(text || '').trim();
    if (!text && !S.attachments.length) return;
    const generation = S.attachmentGeneration;
    const conversation = S.convId;
    const attachments = S.attachments.slice();
    if (attachments.length && !S.status?.faux) {
      const config = await get('/api/config');
      if (!S.alive || generation !== S.attachmentGeneration || conversation !== S.convId) return false;
      if (!config.ok) { toast('无法检查图片模型配置', { kind: 'error' }); return false; }
      const cfg = config.data || {};
      if (!cfg.agent_vision && (!cfg.ai_base_url || !cfg.ai_api_key_configured || !(cfg.ai_model_extract || cfg.ai_model))) {
        toast('转述模型未配置', { kind: 'error' });
        return false;
      }
    }
    if (!S.convId) {
      const res = await post('/api/agent/conversation/create', {});
      if (!S.alive || generation !== S.attachmentGeneration || conversation !== S.convId) return false;
      if (!res.ok) { toast(res.error?.message || '新建对话失败', { kind: 'error' }); return; }
      S.convId = res.data.conversation.id; S.items = []; S.msgs = 0;
      permissions.adopt(res.data.conversation);
    }
    const body = { conversation_id: S.convId, text };
    if (attachments.length) {
      try { body.images = await Promise.all(attachments.map(image => imageValue(image.dataUrl, 'assistant'))); }
      catch (error) { toast(error.message || '图片上传失败', { kind: 'error' }); return false; }
      if (!S.alive || generation !== S.attachmentGeneration || S.convId !== body.conversation_id) return false;
    }
    if (isStopping(S.liveRun)) return false;
    const res = await post('/api/agent/message', body);
    if (!S.alive || generation !== S.attachmentGeneration || S.convId !== body.conversation_id) return false;
    if (!res.ok) { toast(res.error?.message || '发送失败', { kind: 'error' }); return false; }
    const input = $('ast-input');
    if (input) input.value = '';
    S.inputValue = '';
    S.attachmentGeneration += 1;
    S.attachments = [];
    if (res.data.steered) return true;
    const run = newRun({ id: res.data.run_id, conversation_id: S.convId, model: S.status?.model });
    const sent = { type: 'user', item_key: `user:${run.id}`, text, images: attachments.map((image, i) => ({ ...image, ref: `IMG-${S.imageNo + i}` })), at: new Date().toISOString() };
    S.items.push(sent, { type: 'run', item_key: `run:${run.id}`, run });
    S.imageNo += attachments.length;
    S.msgs += 1;
    setLive(run);
    schedule();
    S.stick = true;
    follow(run);
    loadList().then(schedule);
    get(`/api/agent/conversation?id=${encodeURIComponent(S.convId)}`).then(detail => {
      if (!S.alive || !detail.ok || S.convId !== run.conv) return;
      const at = (detail.data.items || []).findIndex((it, i, all) => it.type === 'run' && it.run?.id === run.id && all[i - 1]?.type === 'user');
      if (at > 0) {
        sent.item_key = detail.data.items[at - 1].item_key || sent.item_key;
        sent.images = detail.data.items[at - 1].images || sent.images;
        S.imageNo = Math.max(S.imageNo, 1 + sent.images.reduce((n, image) => Math.max(n, Number(String(image.ref || '').replace('IMG-', '')) || 0), 0));
        schedule();
      }
    });
    return true;
  }
  const findStep = arg => {
    const [runId, id] = String(arg).split('|');
    const run = S.items.map(i => i.run).find(r => r && r.id === runId);
    return { run, st: run && (run.byCall.get(id) || run.steps.find(s => s.id === id)) };
  };
  function gate(arg) { const { st } = findStep(arg); if (st) void reviewCards.open(st,
    () => root.querySelector(`[data-action="assistant.gate"][data-arg="${CSS.escape(arg)}"]`)); }
  async function undo(runId) {
    const run = S.items.map(i => i.run).find(r => r && r.id === runId);
    const res = await post('/api/agent/run/revert', { run_id: runId, dry_run: true });
    if (!res.ok || !run) { toast(res.error?.message || '取不到撤销计划', { kind: 'error' }); return; }
    const plan = res.data;
    const blocked = !plan.ok;
    const body = html`${plan.items.length ? html`<ol class="ast-undo-list">${plan.items.map(i => html`<li><code>${i.commit_id}</code><span>${i.undo}</span></li>`)}</ol>` : ''}
      ${plan.conflicts.length ? html`<div class="ast-undo-hint is-error"><strong>不能整体撤销：</strong>之后又有写入碰过同样的题或 Session。<ul>${plan.conflicts.map(c => html`<li>${c.label}：${c.by_desc}${c.by_commit_id ? `（${c.by_commit_id}）` : ''}</li>`)}</ul></div>`
        : html`<p class="ast-undo-hint">每条撤销另记一条 commit，原记录保留，可在历史页查到。</p>`}${plan.msg ? html`<p class="ast-note">${plan.msg}</p>` : ''}`;
    await dialog({
      title: blocked ? '这次运行不能撤销' : `撤销这次运行的 ${plan.items.length} 条写入？`, size: 'md', body, danger: !blocked,
      okText: blocked ? '知道了' : '撤销', hideCancel: blocked,
      onOk: async () => {
        if (blocked) return true;
        const out = await post('/api/agent/run/revert', { run_id: runId, dry_run: false });
        if (!out.ok) { toast(out.error?.message || '撤销失败', { kind: 'error' }); return false; }
        run.reverted = out.data.info; run.ver += 1;
        await Promise.all([reloadData(), refreshSessions(), loadList()]);
        invalidateQuestions();
        toast(`已撤销 ${out.data.reverted.length} 条写入`, { kind: 'success' });
        bump();
        return true;
      },
    });
  }
  const unbindInteractions = bindAssistantInteractions(root, main, S, { send, addFiles, sizeInput, syncViewport, schedule });
  const onDoc = event => { if (S.popOpen && !event.target.closest('.ast-pop, .ast-meter')) { S.popOpen = false; schedule(); } };
  document.addEventListener('click', onDoc);
  return {
    S, load, schedule, bump, openConv, send, gate, undo, loadHistory, loadRunEvents, moreConversations: () => loadList(true),
    async newConv() { S.attachmentGeneration += 1; S.pendingFiles = 0; S.attachments = []; schedule(); const res = await post('/api/agent/conversation/create', {}); if (res.ok && S.alive) { S.convs.unshift({ ...res.data.conversation, msgs: 0, writes: 0, snippet: '' }); await openConv(res.data.conversation.id); $('ast-input')?.focus(); } },
    toggleStep(arg) { const k = String(arg); const { st } = findStep(k); const open = S.open.has(k) || ((st?.kind === 'think' || ['create_draft', 'update_draft', 'create_category', 'create_practice_card'].includes(st?.name) && st.status === 'done') && !S.closed.has(k)); if (open) { S.open.delete(k); S.closed.add(k); } else { S.open.add(k); S.closed.delete(k); } bump(); },
    deny(arg) { const { st } = findStep(arg); if (st) void reviewCards.reject(st, message => toast(message, { kind: 'error' })); },
    approve(arg) { const { st } = findStep(arg); if (st) void reviewCards.approve(st, message => toast(message, { kind: 'error' }), Number(String(arg).split('|')[2])); },
    defer(arg) { const { st } = findStep(arg); if (st) void reviewCards.defer(st, message => toast(message, { kind: 'error' })); },
    chooseMode(anchor) { void permissions.choose(anchor); },
    syncMode: permissions.sync,
    toggleReview(arg) { const { st } = findStep(arg); if (st) reviewCards.toggle(st); },
    async stop() {
      const run = S.liveRun;
      if (!run || isStopping(run)) return;
      run.stopPending = true;
      schedule();
      const res = await post('/api/agent/abort', { run_id: run.id });
      // 409 表示后台已在收尾，仍由轮询展示实际终态。
      if (!res.ok && res.status !== 409) {
        run.stopPending = false;
        if (S.alive && S.liveRun === run && !run.aborting) {
          toast(res.error?.message || '停止失败', { kind: 'error' });
          schedule();
        }
      }
    },
    async copy(runId) { const run = S.items.map(i => i.run).find(r => r && r.id === runId); const text = run ? run.steps.filter(s => s.kind === 'text').map(s => s.src).join('\n\n') : ''; if (await copyText(text)) toast('已复制回答', { kind: 'success' }); },
    select(runId) { S.runSel = runId; S.inspOpen = true; bump(); },
    toggle(key) { S[key] = !S[key]; if (key === 'railOpen' && S.railOpen) S.inspOpen = false; if (key === 'inspOpen' && S.inspOpen) S.railOpen = false; schedule(); },
    closeDrawers() { S.railOpen = false; S.inspOpen = false; schedule(); },
    jump() { S.stick = true; scroller.scrollTop = scroller.scrollHeight; schedule(); },
    openSession() { router?.go?.('schedule'); },
    openPractice(id) { if (/^PC-[0-9a-f]{24}$/.test(String(id))) router?.go?.(`instant?practice=${encodeURIComponent(id)}`); },
    removeImage(index) { S.attachments.splice(Number(index), 1); schedule(); },
    clearImages() { S.attachmentGeneration += 1; S.pendingFiles = 0; S.attachments = []; schedule(); },
    toggleLong(index) { const n = String(index); if (S.longOpen.has(n)) S.longOpen.delete(n); else S.longOpen.add(n); schedule(); },
    toggleTrace(id) { if (S.traceClosed.has(id)) S.traceClosed.delete(id); else S.traceClosed.add(id); bump(); },
    pickImages({ event }) { if (event?.type === 'click') { $('ast-image-picker')?.click(); return; } addFiles(event?.target?.files); if (event?.target) event.target.value = ''; },
    openImage({ arg }) { openImageViewer(S.attachments.map((image, i) => ({ src: image.dataUrl, label: `待发送图片 ${i + 1}` })), Number(arg)); },
    openSentImage(arg) { const [key, index] = String(arg).split('|'); const images = (S.items.find(item => item.item_key === key) || S.items[Number(key)])?.images || []; openImageViewer(images.map((image, i) => ({ src: imageSrc(image), label: image.ref || `图片 ${i + 1}` })), index); },
    refreshDrafts,
    refreshReviews: ids => reviewCards.refresh(ids),
    detectDraft,
    loadDraftMode: () => draftCards.loadMode(),
    openDraft(id) { void reviewPanel.open(id, () => root.querySelector(`[data-action="assistant.openDraft"][data-arg="${CSS.escape(id)}"]`)); },
    dispose() { S.alive = false; S.convRequest += 1; S.attachmentGeneration += 1; content?.classList.remove('is-assistant'); setDraftActivity('assistant', false); permissions.dispose(); draftCards.dispose(); reviewPanel.dispose(); reviewCards.dispose(); clearInterval(ticker); cancelAnimationFrame(frame); viewport.dispose(); unbindInteractions();  document.removeEventListener('click', onDoc); },
    title: toolTitle,
  };
}
export const page = {
  id: 'assistant', title: 'AI 助手', workbench: true,
  mount(root, ctx = {}) {
    C = createController(root, ctx);
    C.schedule();
    C.load();
    const off = ctx.bus?.on?.('data', () => C?.bump());
    const offDrafts = ctx.bus?.on?.('drafts:changed', payload => C?.refreshDrafts(payload?.ids));
    const offConfig = ctx.bus?.on?.('agent:config', () => C?.loadDraftMode());
    const focus = () => { if (!document.hidden) { C?.refreshDrafts(); C?.refreshReviews(); C?.syncMode(); } };
    window.addEventListener('focus', focus);
    document.addEventListener('visibilitychange', focus);
    return () => { off?.(); offDrafts?.(); offConfig?.(); window.removeEventListener('focus', focus); document.removeEventListener('visibilitychange', focus); C?.dispose(); C = null; };
  },
  actions: {
    moreConversations: () => C?.moreConversations(),
    loadHistory: async () => { await C?.loadHistory(); C?.refreshReviews(); },
    loadRunEvents: async ({ arg }) => { await C?.loadRunEvents(arg); C?.refreshReviews(); },
    newConv: () => C?.newConv(),
    openConv: ({ arg }) => C?.openConv(arg),
    send: () => C?.send(document.getElementById('ast-input')?.value),
    sug: ({ arg }) => C?.send(C.S.sugs[arg]?.text),
    stop: () => C?.stop(),
    toggleStep: ({ arg }) => C?.toggleStep(arg),
    gate: ({ arg }) => C?.gate(arg),
    deny: ({ arg }) => C?.deny(arg),
    approve: ({ arg }) => C?.approve(arg),
    defer: ({ arg }) => C?.defer(arg),
    chooseMode: ({ event }) => C?.chooseMode(event.target.closest('[data-action="assistant.chooseMode"]')),
    toggleReview: ({ arg }) => C?.toggleReview(arg),
    undo: ({ arg }) => C?.undo(arg),
    copy: ({ arg }) => C?.copy(arg),
    selectRun: ({ arg }) => C?.select(arg),
    openQ: ({ arg }) => viewQ(arg),
    openDraft: ({ arg }) => C?.openDraft(arg),
    detectDraft: ({ arg }) => C?.detectDraft(arg),
    retryDraft: ({ arg }) => C?.refreshDrafts([arg]),
    retryReview: ({ arg }) => C?.refreshReviews([arg]),
    openSession: () => C?.openSession(),
    openPractice: ({ arg }) => C?.openPractice(arg),
    toggleRail: () => C?.toggle('railOpen'),
    toggleInsp: () => C?.toggle('inspOpen'),
    closeDrawers: () => C?.closeDrawers(),
    pop: () => C?.toggle('popOpen'),
    jump: () => C?.jump(),
    removeImage: ({ arg }) => C?.removeImage(arg),
    pickImages: ctx => C?.pickImages(ctx),
    openImage: ctx => C?.openImage(ctx),
    openSentImage: ({ arg }) => C?.openSentImage(arg),
    clearImages: () => C?.clearImages(),
    toggleLong: ({ arg }) => C?.toggleLong(arg),
    toggleTrace: ({ arg }) => C?.toggleTrace(arg),
  },
};
