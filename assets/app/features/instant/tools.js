/** 即时练习的阅读菜单、题目工具与队列抽屉；不改变反馈轮次和题序。 */
import { morph } from '../../core/dom.js';
import { pushKeyLayer } from '../../core/keys.js';
import { openMenu, closeMenu } from '../../ui/menu.js';
import { openDrawer } from '../../ui/drawer.js';
import { viewQ, editQuestion } from '../../domain/question/index.js';
import { questionItem } from '../../domain/question/ref.js';
import { boardQuickAdd, boardPickerClose } from '../../domain/board/index.js';
import { openLabelPicker, closePicker as closeLabelPicker } from '../../domain/labels/index.js';
import * as S from './state.js';
import { queueView } from './view.js';

const storage = () => { try { return globalThis.localStorage; } catch { return null; } };

export function createPracticeTools(root, s, ctx, { paint, env, persist }) {
  let drawer = null, menuVersion = 0, releaseKeys = null, alive = true;
  const wide = globalThis.matchMedia?.('(min-width: 1161px)');
  const anchor = action => root.querySelector(`[data-action="instant.${action}"]`);
  const current = () => questionItem(S.currentItem(s)) || S.currentItem(s);
  const focusBack = action => () => anchor(action);
  function closeQueue() { const open = drawer; drawer = null; open?.close(); }
  const resized = () => closeQueue();
  wide?.addEventListener('change', resized);

  async function menu(el, items, label, kind) {
    const version = ++menuVersion;
    releaseKeys?.();
    releaseKeys = pushKeyLayer({});
    s.menu = kind;
    paint();
    try {
      const value = await openMenu(el, items, { label });
      return alive && version === menuVersion ? value : null;
    } finally {
      if (version === menuVersion) {
        releaseKeys?.(); releaseKeys = null; s.menu = ''; paint();
      }
    }
  }

  const api = {
    settings() { s.settingsOpen = s.focused || !s.settingsOpen; s.focused = false; paint(); },
    focus() { s.focused = !s.focused; closeQueue(); paint(); },
    async layoutMenu(el) {
      const value = await menu(el, [
        { value: 'stack', label: '上下阅读', icon: s.layout === 'stack' ? 'check' : 'list', hint: '长题与长答案' },
        { value: 'split', label: '左右对照', icon: s.layout === 'split' ? 'check' : 'table', hint: '窄屏自动上下排列' },
      ], '阅读排版', 'layout');
      if (!value || value === s.layout) return;
      s.layout = value; S.saveLayout(storage(), value); paint();
    },
    queue() {
      if (!s.queue.length) return;
      if (drawer) { closeQueue(); return; }
      drawer = openDrawer({ title: '练习队列', returnFocus: focusBack('queue'), onClose() { drawer = null; } });
      drawer.el.classList.add('inst-queue-drawer');
      api.refresh();
    },
    closeQueue,
    queueFilter(value) { s.queueFilter = Object.hasOwn(S.QUEUE_FILTERS, value) ? value : 'all'; paint(); },
    refresh() { if (drawer) morph(drawer.body, queueView(s, env(), 'drawer')); },
    reflection() {
      const item = current();
      if (item?.uid) void viewQ(item.uid, [item.uid], { openReflection: true, returnFocus: focusBack('reflection') });
    },
    details() {
      const item = current();
      if (item?.uid) void viewQ(item.uid, [item.uid], { returnFocus: focusBack('tools') });
    },
    edit() { const item = current(); if (item?.uid) void editQuestion(item); },
    labels(el) { const item = current(); if (item?.uid) openLabelPicker(item, el || anchor('tools')); },
    board(el, direct = false) { const item = current(); if (item?.uid) boardQuickAdd(item, { anchor: el || anchor('tools'), direct }); },
    async tools(el) {
      const item = current();
      if (!item?.uid) return;
      const round = s.roundVersion;
      const row = s.results[item.uid];
      const value = await menu(el, [
        { value: 'details', label: '查看详情', icon: 'eye' },
        { value: 'edit', label: '编辑 Markdown', icon: 'edit' },
        { value: 'labels', label: '编辑标记', icon: 'tag' },
        { value: 'board', label: '加入展示板', icon: 'plus' },
        { divider: true },
        { value: 'library', label: '在题库定位', icon: 'external' },
        { value: 'reset', label: '重置本题判定', icon: 'undo', disabled: s.submitting || !!row?.submitted || !S.isJudged(row) },
      ], '题目操作', 'tools');
      if (!value || s.roundVersion !== round || S.currentItem(s)?.question_id !== item.question_id || S.currentItem(s)?.uid !== item.uid) return;
      if (value === 'reset') {
        if (S.resetVerdict(s, item.uid)) { persist(); paint(); }
      } else if (value === 'library') {
        ctx.router.go('questions');
        ctx.bus.emit('questions:preset', { 'q-search': item.uid });
      } else api[value]?.();
    },
    dispose() {
      alive = false; menuVersion += 1;
      closeMenu(); boardPickerClose(); closeLabelPicker(); releaseKeys?.(); releaseKeys = null;
      closeQueue(); wide?.removeEventListener('change', resized);
      s.focused = false; s.menu = '';
    },
  };
  return api;
}

export function restoreReading(s) { s.layout = S.readLayout(storage()); }
