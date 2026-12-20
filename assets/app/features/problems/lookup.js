/** 搜索全库，不用输入瞬间的结果替换整张图。列表和关联选择器共享搜索接口。 */
import { html, raw } from '../../core/html.js';
import { icon } from '../../ui/icon.js';
import { read } from '../../domain/problems.js';

export const graphQuery = (find, query, cursor = 0) => `/api/problems/graph?${new URLSearchParams({ light: 1, find, query, cursor })}`;
export const identity = item => item.question_id || item.id;

export function resultText(item) {
  const summary = item.question_id
    ? [item.available ? item.subject : '已归档或不可用', item.category, item.excerpt].filter(Boolean).join(' · ')
    : item.excerpt || `${item.question_count || 0} 道关联题`;
  return html`<span class="prb-result-label"><strong>${item.title || item.uid}</strong><small>${summary}</small></span>`;
}

export function searchBox(s) {
  const { lookup: data } = s;
  return html`<div class="prb-search" data-key="search">${icon('search')}
    <input class="ui-input" data-prb-field="query" value="${s.query}" placeholder="搜索问题、题号或题干" autocomplete="off"
      aria-label="搜索问题或题目" ${raw(s.busy ? 'disabled' : '')}>
    ${s.query ? html`<button class="ui-btn ui-btn--ghost ui-btn--icon ui-btn--sm" data-prb="clearQuery" aria-label="清空搜索">${icon('x')}</button>` : html`<kbd>/</kbd>`}
    ${s.mode === 'graph' && data ? html`<section class="prb-results" aria-label="全库搜索结果">
      <div class="prb-result-caption" role="status">${data.loading ? '正在搜索…' : data.error ? '全库搜索' : `全库搜索 · ${data.total} 个结果`}</div>
      ${data.items.map((v, i) => html`<button class="prb-result" data-prb="selectResult" data-key="${identity(v)}" data-id="${identity(v)}"
        aria-current="${data.index === i ? 'true' : 'false'}">${icon(v.question_id ? 'file' : 'graph')}${resultText(v)}${icon('chevron-right')}</button>`)}
      ${!data.loading && !data.error && !data.items.length ? html`<p class="prb-muted">没有找到匹配的问题或关联题目</p>` : ''}
      ${data.error ? html`<div class="prb-error" role="alert">${data.error}<button class="ui-btn" data-prb="moreResults">重试</button></div>` :
        data.next && !data.loading ? html`<button class="ui-btn ui-btn--ghost" data-prb="moreResults">更多结果</button>` : ''}
    </section>` : ''}
  </div>`;
}

export function createLookup(root, model, open) {
  const { s } = model;
  let timer, request, enter = false;
  function cancel() {
    clearTimeout(timer); request?.abort(); request = null; enter = false;
  }
  function dismiss(clear = false, paint = true) {
    cancel(); s.lookup = null;
    if (clear) {
      s.query = '';
      const field = root.querySelector('[data-prb-field="query"]');
      if (field) field.value = '';
    }
    if (paint) model.emit();
  }
  function select(id) {
    if (!id) return;
    dismiss(true);
    root.querySelector('[data-prb-field="query"]')?.blur();
    open(id);
  }
  async function more() {
    const data = s.lookup;
    if (!data || request) return;
    const current = new AbortController();
    request = current;
    data.loading = true; data.error = ''; model.emit();
    try {
      const result = await read(graphQuery('all', s.query.trim(), data.next || 0), { signal: current.signal });
      if (request !== current) return;
      data.items.push(...result.items);
      data.next = result.next_cursor; data.total = result.total;
      if (enter && data.items.length) select(identity(data.items[data.index]));
    } catch (e) {
      if (request === current) data.error = e.message;
    } finally {
      if (request === current) { request = null; enter = false; data.loading = false; model.emit(); }
    }
  }
  function search() {
    cancel();
    if (!s.query.trim()) { dismiss(); return; }
    s.lookup = { items: [], loading: true, index: 0 };
    model.emit(); timer = setTimeout(more, 220);
  }
  function key(e) {
    if (e.isComposing || !s.lookup || e.target.dataset.prbField !== 'query') return;
    const data = s.lookup;
    if (e.key === 'Enter') {
      e.preventDefault();
      if (data.items.length) select(identity(data.items[data.index]));
      else if (data.loading) { enter = true; clearTimeout(timer); more(); }
    } else if (data.items.length && ['ArrowDown', 'ArrowUp'].includes(e.key)) {
      e.preventDefault();
      data.index = (data.index + (e.key === 'ArrowDown' ? 1 : -1) + data.items.length) % data.items.length;
      model.emit(); root.querySelector('.prb-result[aria-current="true"]')?.scrollIntoView({ block: 'nearest' });
    }
  }
  function outside(e) {
    if (s.lookup && !e.target.closest('.prb-search')) dismiss();
  }
  function focus(e) {
    if (s.mode === 'graph' && e.target.dataset.prbField === 'query' && !s.lookup && s.query) search();
  }
  root.addEventListener('keydown', key);
  root.addEventListener('focusin', focus);
  document.addEventListener('pointerdown', outside);
  return { search, dismiss, more, select,
    dispose() {
      cancel();
      root.removeEventListener('keydown', key);
      root.removeEventListener('focusin', focus);
      document.removeEventListener('pointerdown', outside);
    },
  };
}
