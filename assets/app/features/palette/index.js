/**
 * 顶栏「搜索 / 问 AI」命令面板（Ctrl/⌘+K 或点顶栏搜索框）：输入即列出匹配的页面、题目（题号、科目、分类、知识点、标记）
 * 与常用动作；助手启用且有输入时，最后一行固定为「问 AI：<输入>」，回车或点它打开 AI 侧栏并发送（附当前页上下文）。
 * Ctrl/⌘+Enter 直接问 AI。只读本地快照，不请求接口、不调模型。由 main.js 调 installPalette({ router })。
 * 不是路由页面；动作命名空间 'palette'。见 AI/frontend/shell.md「命令面板」。
 */
import { html, each } from '../../core/html.js';
import { morph, toElement } from '../../core/dom.js';
import { defineActions } from '../../core/events.js';
import { registerKeys } from '../../core/keys.js';
import { icon } from '../../ui/icon.js';
import { openModal, topModal } from '../../ui/overlay.js';
import { itemsNow } from '../../domain/data.js';
import { viewQ } from '../../domain/question/index.js';
import { aiAvailable, askAi } from '../../domain/ai-context.js';

const MAX_QUESTIONS = 6;
const ACTIONS = [
  { id: 'create', label: '录入题目', hint: '拍照、粘贴或手写录入', icon: 'plus', run: ({ router }) => router.go('create') },
  { id: 'zuoyebang', label: '作业帮搜题', hint: '拍题搜索，加入错题本', icon: 'search', run: ({ router }) => router.go('zuoyebang') },
  { id: 'instant', label: '开始即时练习', hint: '按推荐抽题练习', icon: 'play', run: ({ router }) => router.go('instant') },
  { id: 'mobile', label: '打开手机上传页', hint: '/m 收件箱上传', icon: 'camera', run: ({ win }) => { win.location.assign('/m'); } },
  { id: 'dock', label: '打开 AI 侧栏', hint: 'Ctrl/⌘+J', icon: 'sparkle', ai: true, run: () => askAi('', { send: false }) },
];

const norm = value => String(value ?? '').toLowerCase();

/** 组装结果：页面、题目、动作，最后是「问 AI」。纯函数，Node 单测直接调用。 */
export function paletteResults(query, { pages = [], items = [], groupOf = () => '', ai = false } = {}) {
  const q = norm(query).trim();
  const hit = (...fields) => !q || fields.some(field => norm(field).includes(q));
  const out = [];
  pages.filter(page => (page.id !== 'assistant' || ai) && hit(page.title, page.id, groupOf(page.id)))
    .forEach(page => out.push({ type: 'page', key: `page:${page.id}`, label: page.title, hint: groupOf(page.id), id: page.id }));
  if (q) {
    const scored = items.filter(item => hit(item.uid, item.subject, item.category, item.tag, ...(item.knowledge_tags || []), ...(item.labels || [])))
      .map(item => ({ item, rank: norm(item.uid).startsWith(q) ? 0 : norm(item.uid).includes(q) ? 1 : 2 }))
      .sort((a, b) => a.rank - b.rank || String(a.item.uid).localeCompare(String(b.item.uid), 'zh-CN'));
    scored.slice(0, MAX_QUESTIONS).forEach(({ item }) => out.push({ type: 'question', key: `q:${item.uid}`, label: item.uid,
      hint: [item.subject, item.category, item.suspended ? '已停用' : ''].filter(Boolean).join(' · '), id: item.uid }));
  }
  ACTIONS.filter(action => (!action.ai || ai) && hit(action.label, action.hint))
    .forEach(action => out.push({ type: 'action', key: `act:${action.id}`, label: action.label, hint: action.hint, id: action.id }));
  if (ai && q) out.push({ type: 'ai', key: 'ai', label: `问 AI：${String(query).trim()}`, hint: '在 AI 侧栏发送，附带当前页面上下文', id: String(query).trim() });
  return out;
}

const TYPE_LABEL = { page: '页面', question: '题目', action: '动作', ai: 'AI' };
const TYPE_ICON = { page: 'grid', question: 'file', ai: 'sparkle' };

function listView(results, active) {
  if (!results.length) return html`<p class="cmdk__empty" data-key="empty">没有匹配的页面、题目或动作</p>`;
  return each(results, row => row.key, (row, i) => html`<div class="${`cmdk__opt${i === active ? ' is-active' : ''}${row.type === 'ai' ? ' cmdk__opt--ai' : ''}`}" role="option" id="cmdk-opt-${i}" data-key="${row.key}" data-index="${i}" aria-selected="${i === active ? 'true' : 'false'}">
    <span class="cmdk__ico" aria-hidden="true">${icon(row.type === 'action' ? (ACTIONS.find(a => a.id === row.id)?.icon || 'play') : TYPE_ICON[row.type])}</span>
    <span class="cmdk__label">${row.label}</span><span class="cmdk__hint">${row.hint || ''}</span><span class="cmdk__type">${TYPE_LABEL[row.type]}</span></div>`);
}

export function installPalette({ router, doc = document, win = window }) {
  let current = null;
  const groupOf = id => doc.querySelector(`.subnav [data-tab="${id}"]`)?.closest('[data-label]')?.dataset.label || '';

  function run(row) {
    if (!row) return;
    if (row.type === 'page') router.go(row.id);
    else if (row.type === 'question') void viewQ(row.id, itemsNow().map(item => item.uid).filter(Boolean));
    else if (row.type === 'action') ACTIONS.find(action => action.id === row.id)?.run({ router, win });
    else if (row.type === 'ai') askAi(row.id, { send: true });
  }

  function open(initial = '') {
    if (current) { current.input.focus(); return; }
    if (topModal()) return;
    const el = toElement(html`<dialog class="cmdk" aria-label="搜索或问 AI"><div class="cmdk__panel">
      <label class="cmdk__field">${icon('search')}<input id="cmdk-input" class="cmdk__input" type="text" role="combobox" aria-expanded="true" aria-controls="cmdk-list" aria-autocomplete="list" autocomplete="off" spellcheck="false" placeholder="${aiAvailable() ? '搜索页面、题号、动作，或直接问 AI' : '搜索页面、题号或动作'}"></label>
      <div class="cmdk__list" id="cmdk-list" role="listbox" aria-label="结果"></div>
      <footer class="cmdk__foot"><span>↑↓ 选择</span><span>Enter 打开</span>${aiAvailable() ? html`<span class="ai-only">Ctrl/⌘+Enter 问 AI</span>` : ''}<span>Esc 关闭</span></footer></div></dialog>`);
    const input = el.querySelector('#cmdk-input');
    const list = el.querySelector('#cmdk-list');
    const self = current = { el, input, results: [], active: 0, chosen: null };
    const paint = () => {
      self.results = paletteResults(input.value, { pages: router.pages(), items: itemsNow(), groupOf, ai: aiAvailable() });
      self.active = Math.min(self.active, Math.max(0, self.results.length - 1));
      morph(list, listView(self.results, self.active));
      input.setAttribute('aria-activedescendant', self.results.length ? `cmdk-opt-${self.active}` : '');
      list.querySelector('.is-active')?.scrollIntoView?.({ block: 'nearest' });
    };
    const choose = row => { self.chosen = row; self.entry.close(true); };
    input.addEventListener('input', () => { self.active = 0; paint(); });
    input.addEventListener('keydown', event => {
      if (event.isComposing) return;
      if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        event.preventDefault();
        const n = self.results.length;
        if (n) { self.active = (self.active + (event.key === 'ArrowDown' ? 1 : n - 1)) % n; paint(); }
      } else if (event.key === 'Enter') {
        event.preventDefault();
        const ai = (event.ctrlKey || event.metaKey) ? self.results.find(row => row.type === 'ai') : null;
        choose(ai || self.results[self.active]);
      }
    });
    list.addEventListener('mousemove', event => { const index = Number(event.target.closest?.('[data-index]')?.dataset.index); if (Number.isInteger(index) && index !== self.active) { self.active = index; paint(); } });
    list.addEventListener('click', event => { const index = Number(event.target.closest?.('[data-index]')?.dataset.index); if (Number.isInteger(index)) choose(self.results[index]); });
    // 等对话框真正关闭（退场动画结束、焦点已还原）再执行，AI 侧栏与题目弹窗才能拿到焦点
    el.addEventListener('close', () => { const row = self.chosen; self.chosen = null; run(row); });
    self.entry = openModal(el, { initialFocus: '#cmdk-input', onClose: () => { if (current === self) current = null; } });
    input.value = initial;
    paint();
  }

  defineActions('palette', { open: () => open() });
  registerKeys('global', { 'mod+k': { inInput: true, inDialog: true, handler: () => {
    if (current) { current.entry.close(false); return true; }
    if (topModal()) return false;
    open();
    return true;
  } } });
  return { open, isOpen: () => !!current };
}
