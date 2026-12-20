/** 一个差异集合同时服务问题侧与题目侧。翻页和更换关键词不会丢弃选择。 */
import { html, raw } from '../../core/html.js';
import { morph } from '../../core/dom.js';
import { dialog } from '../../ui/dialog.js';
import { icon } from '../../ui/icon.js';
import { read } from '../../domain/problems.js';
import { identity, resultText, graphQuery } from './lookup.js';

export function draftLinks(node) {
  const issue = !!node.problem;
  const base = new Map((node.questions || node.problems).map(item => [identity(item), item]));
  const changes = new Map();
  const checked = id => changes.get(id)?.checked ?? base.has(id);
  function toggle(item, next) {
    const id = identity(item);
    if (next === base.has(id)) changes.delete(id);
    else if (changes.size >= 100 && !changes.has(id)) return false;
    else changes.set(id, { checked: next, item: base.get(id) || item });
    return true;
  }
  function payload() {
    const items = new Map();
    for (const { checked, item } of changes.values()) {
      const p = issue ? node.problem : item;
      if (!items.has(p.id)) items.set(p.id, { id: p.id, expected_revision: p.revision, add: [], remove: [] });
      items.get(p.id)[checked ? 'add' : 'remove'].push(issue ? item.question_id : node.question.question_id);
    }
    return { items: [...items.values()] };
  }
  return { issue, base, changes, checked, toggle, payload };
}

function body(state) {
  const { draft, query, only, results, loading, error, conflict, busy } = state;
  const add = [...draft.changes.values()].filter(v => v.checked).length, remove = draft.changes.size - add;
  const blocked = busy || conflict;
  const disable = flag => raw(flag ? 'disabled' : '');
  return html`<div class="prb-link-search">
      <input class="ui-input" type="search" aria-label="查找关联对象" placeholder="${draft.issue ? '输入题号、学科或题干' : '输入问题标题或说明'}"
        value="${query}" autocomplete="off" data-link-query ${disable(busy)}>
      <button class="ui-btn" data-links="filter" aria-pressed="${only ? 'true' : 'false'}" ${disable(busy)}>已关联 ${draft.base.size}</button>
    </div>
    <div class="prb-link-summary" role="status">${icon('link')}<strong>待添加 ${add}</strong><span>待移除 ${remove}</span>
      <small>${draft.changes.size} / 100</small></div>
    ${error ? html`<div class="prb-error" role="alert"><span>${error}</span>
      ${conflict ? html`<button class="ui-btn ui-btn--sm" data-links="rebase" ${disable(loading || busy)}>重新核对</button>` :
        state.failed ? html`<button class="ui-btn ui-btn--sm" data-links="retry">重试</button>` : ''}
    </div>` : ''}
    <div class="prb-link-list" aria-busy="${loading ? 'true' : 'false'}" data-key="options">
      ${results.map(item => {
        const id = identity(item), change = draft.changes.get(id);
        return html`<label class="prb-link-option" data-key="${id}">
          <input type="checkbox" data-link-id="${id}" ${raw(draft.checked(id) ? 'checked' : '')}
            ${disable(blocked || (!draft.base.has(id) && (!state.available || item.available === false)))}>
          ${resultText(item)}
          ${change ? html`<small>${change.checked ? '待添加' : '待移除'}</small>` : ''}
        </label>`;
      })}
      ${loading ? html`<p class="prb-muted">正在查找…</p>` : !results.length && !error ? html`<p class="prb-muted">没有匹配的${draft.issue ? '题目' : '问题'}</p>` : ''}
      ${state.next && !loading ? html`<button class="ui-btn ui-btn--ghost" data-links="more" ${disable(busy)}>加载更多</button>` : ''}
    </div>`;
}

export async function manageLinks(node, model) {
  const target = node.problem || node.question;
  const state = { draft: draftLinks(node), available: node.question?.available ?? true, query: '', only: false,
    results: [], loading: true, error: '', conflict: false, busy: false, next: null };
  let picker, timer, request, closed = false;
  const focusQuery = '[data-link-query]';
  function render() {
    if (closed) return;
    const el = picker.querySelector('.prb-link-picker');
    morph(el, body(state));
    // 当前有焦点的复选框由浏览器持有，超限或重新核对后也要还原实际勾选。
    for (const input of el.querySelectorAll('[data-link-id]')) input.checked = state.draft.checked(input.dataset.linkId);
    picker.querySelector('[data-dialog-ok]').disabled = state.busy || !state.draft.changes.size || state.conflict;
    for (const btn of picker.querySelectorAll('[data-dialog-cancel]')) btn.disabled = state.busy;
  }
  function cancel() { clearTimeout(timer); request?.abort(); request = null; }
  async function search(more = false) {
    cancel();
    const current = new AbortController();
    request = current;
    if (!more) {
      state.results = []; state.next = null;
      const list = picker.querySelector('.prb-link-list');
      if (list) list.scrollTop = 0;
    }
    const { draft, only } = state, query = state.query.trim();
    if (!state.conflict) state.error = '';
    state.failed = false; state.loading = true; render();
    try {
      if (only && !query) {
        state.results = [...draft.base.values()];
      } else {
        const data = await read(graphQuery(draft.issue ? 'questions' : 'problems', query, state.next || 0)
          + (only ? `&linked=${encodeURIComponent(identity(target))}` : ''), { signal: current.signal });
        if (request !== current) return;
        state.results.push(...data.items);
        state.next = data.next_cursor;
      }
    } catch (e) {
      if (request === current) { state.error = e.message; state.failed = true; }
    } finally {
      if (request === current) { request = null; state.loading = false; render(); }
    }
  }
  async function rebase() {
    cancel();
    state.busy = true; state.loading = false; render();
    try {
      const reload = async id => read(`/api/problems/graph?light=1&preview=${encodeURIComponent(id)}`);
      const updated = await reload(identity(target)), fresh = draftLinks(updated);
      const unlinked = [...state.draft.changes.values()].filter(v => v.checked && !fresh.base.has(identity(v.item)));
      const candidates = fresh.issue || !unlinked.length ? [] :
        (await read(graphQuery('problems', '', 0) + '&limit=100&ids=' + encodeURIComponent(unlinked.map(v => v.item.id).join(',')))).items;
      let missing = 0;
      for (const { item, checked } of state.draft.changes.values()) {
        const id = identity(item);
        const latest = fresh.issue ? item : fresh.base.get(id) || candidates.find(p => p.id === id);
        if (latest) fresh.toggle(latest, checked);
        else if (checked) missing++;
      }
      state.draft = fresh;
      state.conflict = false; state.only = false; state.query = '';
      await search();
      if (!state.failed) state.error = missing ? `${missing} 个问题已不可用，已剔除，请核对后应用。` : '已按最新版本核对，请检查增删数量后再应用。';
    } catch (e) { state.error = e.message; }
    finally { state.busy = false; render(); }
  }
  const result = await dialog({
    title: state.draft.issue ? '管理关联题目' : '管理关联问题', size: 'md', submitOnEnter: false, focus: focusQuery, id: 'prb-links',
    hint: state.draft.issue ? target.title : `${target.uid} · ${target.subject || '关联题目'}${state.available ? '' : '（仅可移除已有关系）'}`,
    body: html`<div class="prb-link-picker">${body(state)}</div>`, okText: '应用',
    dismissible: () => !state.busy,
    onOpen(el) {
      picker = el;
      const input = e => {
        if (!e.target.matches(focusQuery) || e.isComposing) return;
        cancel(); state.query = e.target.value; state.results = []; state.next = null; state.loading = true;
        render(); timer = setTimeout(search, 220);
      };
      el.addEventListener('input', input);
      el.addEventListener('compositionend', input);
      el.addEventListener('change', e => {
        const id = e.target.dataset.linkId;
        if (!id) return;
        const item = state.results.find(v => identity(v) === id);
        if (item) state.error = state.draft.toggle(item, e.target.checked) ? '' : '每次最多修改 100 条关联。';
        render();
      });
      el.addEventListener('click', e => {
        const action = e.target.closest('[data-links]')?.dataset.links;
        if (!action || state.busy) return;
        if (action === 'filter') { state.only = !state.only; search(); }
        if (action === 'more' || action === 'retry') search(!!state.next);
        if (action === 'rebase') rebase();
      });
      search();
    },
    async onOk() {
      if (state.conflict || !state.draft.changes.size || state.busy) return false;
      cancel(); state.loading = false; state.busy = true; render();
      try {
        return !!await model.mutate('manage_problem_links', state.draft.payload());
      } catch (e) {
        state.conflict = e.code === 'revision_conflict';
        state.error = state.conflict ? '关联或问题已变化，整批未保存。勾选已保留，请重新核对。' : e.message;
        setTimeout(render, 0);
        return false;
      } finally { state.busy = false; render(); }
    },
  });
  closed = true; cancel();
  if (!result.ok) return null;
  const linked = new Set(state.draft.base.keys());
  for (const [id, item] of state.draft.changes) if (item.checked) linked.add(id); else linked.delete(id);
  return { linked };
}
