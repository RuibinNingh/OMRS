/**
 * AI 侧栏（Dock）：任何页面右侧滑出的对话面板，复用助手控制器（controller.js）与同一后端，运行中可在这里批准与撤销。
 * - 外壳里有 <aside id="ai-dock">；首次打开才挂控制器并请求对话（页面加载不请求、不调模型）；关上只隐藏，运行照常跟随。
 * - 顶部芯片是本次提问附带的上下文：当前页登记的引用（domain/ai-context.js）＋就地动作带来的引用，可逐个移除。
 * - 进入 #/assistant 整页前 suspend()：卸掉侧栏控制器，避免两份 .ast 共存（id 与模块级控制器都只有一份）。
 * - 「在助手页展开」跳到 #/assistant?conv=<当前对话>。快捷键 Ctrl/⌘+J 在 index.js 登记。
 */
import { html, each } from '../../core/html.js';
import { morph } from '../../core/dom.js';
import { icon } from '../../ui/icon.js';
import { aiContextFor, refLabel } from '../../domain/ai-context.js';

const keyOf = ref => `${ref.kind}:${ref.id}`;

export function createDock({ doc, router, bus, attach }) {
  const host = doc.getElementById('ai-dock');
  if (!host) return null;
  const D = { open: false, ctrl: null, ready: null, extra: [], removed: new Set(), conv: '', opener: null };
  morph(host, html`<div class="ai-dock__panel">
    <header class="ai-dock__head"><span class="ai-dock__mark" aria-hidden="true">${icon('sparkle')}</span>
      <h2 class="ai-dock__title" id="ai-dock-title">AI 助手</h2>
      <button type="button" class="ui-btn ui-btn--ghost ui-btn--sm ai-dock__expand" data-action="assistant.dockExpand" title="在助手页展开当前对话">${icon('external')}<span>在助手页展开</span></button>
      <button type="button" class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm" data-action="assistant.dockClose" aria-label="关闭 AI 侧栏" title="关闭（Ctrl/⌘+J）">${icon('x')}</button></header>
    <div class="ai-dock__ctx" id="ai-dock-ctx"></div>
    <div class="ai-dock__body" id="ai-dock-body"></div></div>`);
  host.setAttribute('aria-labelledby', 'ai-dock-title');
  const body = host.querySelector('#ai-dock-body');
  const refs = () => (aiContextFor(router.current(), D.extra)?.refs || []).filter(ref => !D.removed.has(keyOf(ref)));
  function paintChips() {
    const list = refs();
    const box = host.querySelector('#ai-dock-ctx');
    box.hidden = !list.length;   // 没有上下文时整行收起
    morph(box, html`<span class="ai-dock__ctx-label">本次附带</span>${each(list, keyOf, ref => html`<span class="ai-chip" data-key="${keyOf(ref)}" title="${refLabel(ref)}"><span class="ai-chip__text">${refLabel(ref)}</span><button type="button" class="ai-chip__x" data-action="assistant.dockDropRef" data-arg="${keyOf(ref)}" aria-label="不附带 ${refLabel(ref)}">${icon('x')}</button></span>`)}`);
  }
  function syncButtons() {
    doc.documentElement.dataset.dock = D.open ? 'open' : 'closed';
    doc.querySelectorAll('[data-action="assistant.dock"]').forEach(button => button.setAttribute('aria-expanded', D.open ? 'true' : 'false'));
  }
  function ensure() {
    if (D.ctrl) return D.ready;
    D.ctrl = attach(body, {
      scope: '.ai-dock', conv: D.conv,
      context: () => { const list = refs(); return list.length ? { page: router.current(), refs: list } : null; },
      onSent: () => { D.extra = []; paintChips(); },
      onConv: id => { D.conv = id; },
    });
    D.ready = Promise.resolve(D.ctrl.load()).catch(error => console.error('[assistant/dock] 载入对话出错', error));
    return D.ready;
  }
  async function open({ refs: extra = [], text = '', send = false, fresh = false, files } = {}) {
    if (extra.length) { D.extra = extra; D.removed.clear(); }
    if (!D.open) {
      D.opener = doc.activeElement;
      D.open = true;
      host.hidden = false;
      syncButtons();
    }
    paintChips();
    D.ctrl?.syncViewport?.();
    await ensure();
    const ctrl = D.ctrl;
    if (!ctrl || !D.open) return false;
    if (fresh && text && send && (ctrl.S.msgs || ctrl.S.liveRun)) await ctrl.newConv();
    if (text && send) { const sent = await ctrl.send(text); if (D.open) ctrl.focusInput(); return sent; }
    let complete = true;
    if (files) {
      const added = await ctrl.addFiles(files);
      if (D.ctrl !== ctrl || !added) return false;
      complete = added === files.length;
    }
    const input = body.querySelector('#ast-input');
    if (files) ctrl.prefill(text); // 首次绘制可能还没创建输入框。
    else if (input && text) { input.value = text; input.dispatchEvent(new Event('input', { bubbles: true })); }
    ctrl.focusInput();
    return complete;
  }
  function close() {
    if (!D.open) return;
    D.open = false;
    host.hidden = true;
    syncButtons();
    if (D.opener?.isConnected && host.contains(doc.activeElement)) D.opener.focus({ preventScroll: true });
    else if (host.contains(doc.activeElement)) doc.activeElement.blur();
  }
  /** 进入助手整页：收起侧栏并卸掉控制器（整页会按 conv 重新打开同一对话）。 */
  function suspend() {
    close();
    D.ctrl?.dispose();
    D.ctrl = null; D.ready = null;
    body.replaceChildren();
  }
  const offPage = bus?.on?.('page:change', ({ id }) => {
    D.removed.clear();
    if (id === 'assistant') suspend();
    else if (D.open) paintChips();
  });
  syncButtons();
  return {
    open, close, suspend, paintChips,
    toggle: () => (D.open ? (close(), false) : open()),
    isOpen: () => D.open,
    controller: () => D.ctrl,
    conv: () => D.conv,
    remember: id => { D.conv = id || D.conv; },
    dropRef(key) { D.removed.add(String(key)); D.extra = D.extra.filter(ref => keyOf(ref) !== key); paintChips(); },
    expand() { const id = D.ctrl?.S.convId || D.conv; router.go(id ? `assistant?conv=${encodeURIComponent(id)}` : 'assistant'); },
    dispose() { offPage?.(); suspend(); },
  };
}
