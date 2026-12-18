/**
 * AI 助手：整页（#/assistant）与 AI 侧栏（dock.js）共用一个控制器槽 C——动作按页面 id 全局派发，同一时刻只挂一份 .ast。
 * - 整页挂载前收起侧栏并卸掉侧栏控制器；#/assistant?conv=<id> 打开指定对话（侧栏「在助手页展开」）。离开整页时清空面板。
 * - installAssistantDock(ctx) 由 main.js 调用：建侧栏、登记 Ctrl/⌘+J 与 askAi 唤起函数、同步 AI 入口状态（data-ai、活动点）。
 * - 侧栏关着且有运行在跑时，每 15 秒查一次 /api/agent/status 更新活动点（不调模型）。
 * 控制器见 controller.js，文档 AI/frontend/assistant.md。
 */
import { createController } from './controller.js';
import { createDock } from './dock.js';
import { syncAssistantNav } from './references.js';
export { syncAssistantNav } from './references.js';
import { parseHash } from '../../core/router.js';
import { registerKeys } from '../../core/keys.js';
import { topModal } from '../../ui/overlay.js';
import { viewQ, modalOpen, modalUid, closeModal } from '../../domain/question/index.js';
import { aiAvailable, registerAsk } from '../../domain/ai-context.js';
let C = null;
let dock = null;
let watchTimer = 0;
let shellRouter = null;
const onAssistantPage = () => shellRouter?.current?.() === 'assistant';

/** 控制器跟随外壳事件：数据刷新、草稿变化、助手配置、窗口回到前台。返回解绑函数。 */
function wire(ctrl, bus) {
  const offs = [bus?.on?.('data', () => ctrl.bump()), bus?.on?.('drafts:changed', payload => ctrl.refreshDrafts(payload?.ids)),
    bus?.on?.('agent:config', () => ctrl.loadDraftMode())];
  const focus = () => { if (!document.hidden) { ctrl.refreshDrafts(); ctrl.refreshReviews(); ctrl.syncMode(); } };
  window.addEventListener('focus', focus);
  document.addEventListener('visibilitychange', focus);
  return () => { offs.forEach(off => off?.()); window.removeEventListener('focus', focus); document.removeEventListener('visibilitychange', focus); };
}

async function watchStatus(doc = document) {
  clearTimeout(watchTimer);
  const st = await syncAssistantNav(doc).catch(() => null);
  if (st?.active?.length && !C) watchTimer = setTimeout(() => watchStatus(doc), 15000);
}

/** 打开 AI：在整页时交给整页控制器，否则打开侧栏；题目弹窗开着时先关掉（模态背景不可交互）。 */
async function ask(text, { refs = [], send = false, fresh = false, files } = {}) {
  if (modalOpen()) await closeModal();
  if (topModal()) return false;
  if (dock && !onAssistantPage()) return dock.open({ refs, text, send, fresh, files });
  if (!C) return false;
  if (fresh && text && send && (C.S.msgs || C.S.liveRun)) await C.newConv();
  if (text && send) return C.send(text);
  C.focusInput();
  return true;
}

function toggleDock() {
  if (!aiAvailable()) return false;
  if (onAssistantPage()) { C?.focusInput(); return true; }
  if (modalOpen()) { const uid = modalUid(); void ask('', { refs: uid ? [{ kind: 'question', id: uid }] : [] }); return true; }
  if (topModal()) return false;
  void dock?.toggle();
  return true;
}

export function installAssistantDock({ router, bus, doc = document }) {
  shellRouter = router;
  dock = createDock({ doc, router, bus, attach(host, options) {
    C?.dispose();
    const ctrl = createController(host, { router, bus, ...options });
    const unwire = wire(ctrl, bus);
    const dispose = ctrl.dispose;
    ctrl.dispose = () => { unwire(); dispose(); if (C === ctrl) C = null; };
    C = ctrl;
    ctrl.schedule();
    return ctrl;
  } });
  registerKeys('global', { 'mod+j': { inInput: true, inDialog: true, handler: () => toggleDock() } });
  registerAsk((text, options) => ask(text, options));
  void watchStatus(doc);
  bus?.on?.('agent:config', () => void watchStatus(doc));
  return dock;
}

export const page = {
  id: 'assistant', title: 'AI 助手', workbench: true,
  mount(root, ctx = {}) {
    dock?.suspend();
    const conv = new URLSearchParams(parseHash(window.location.hash)?.query || '').get('conv') || '';
    const ctrl = createController(root, { ...ctx, conv, scope: '.content.is-assistant', onConv: id => dock?.remember(id) });
    C = ctrl;
    ctrl.schedule();
    ctrl.load();
    const unwire = wire(ctrl, ctx.bus);
    return () => { unwire(); ctrl.dispose(); if (C === ctrl) C = null; root.replaceChildren(); void watchStatus(); };
  },
  actions: {
    moreConversations: () => C?.moreConversations(),
    loadHistory: async () => { await C?.loadHistory(); C?.refreshReviews(); },
    loadRunEvents: async ({ arg }) => { await C?.loadRunEvents(arg); C?.refreshReviews(); },
    newConv: () => C?.newConv(),
    openConv: ({ arg }) => C?.openConv(arg),
    send: () => C?.sendInput(),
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
    dock: () => toggleDock(),
    dockClose: () => dock?.close(),
    dockExpand: () => dock?.expand(),
    dockDropRef: ({ arg }) => dock?.dropRef(arg),
  },
};
