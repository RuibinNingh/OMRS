/** 图谱阅读区。暂览、浮窗和固定侧栏共用内容，qview 独立挂载。 */
import { html, raw } from '../../core/html.js';
import { icon } from '../../ui/icon.js';
import { markdown } from '../../domain/problems.js';

const control = (action, glyph, label, disabled = false) => html`<button type="button" class="ui-btn ui-btn--ghost ui-btn--icon"
  data-preview="${action}" aria-label="${label}" title="${label}" ${raw(disabled ? 'disabled' : '')}>${icon(glyph)}</button>`;

export function currentQuestion(p) {
  return p?.question || p?.questions?.[p.index] || null;
}

function pager(items, index) {
  if (items.length < 2 || index < 0) return '';
  return html`<div class="prb-turn">
    ${control('prev', 'chevron-left', '上一题', index === 0)}<span>${index + 1} / ${items.length}</span>
    ${control('next', 'chevron-right', '下一题', index + 1 === items.length)}
  </div>`;
}

function heading(p, back, expanded) {
  const question = !p.problem;
  return html`<header class="prb-preview-head">
    ${back ? control('back', 'arrow-left', '返回上一节点') : icon(question ? 'file' : 'graph')}
    <strong>${question ? '题目预览' : '问题预览'}</strong>
    ${question && !p.transient && p.pool.includes(p.id) ? pager(p.pool, p.pool.indexOf(p.id)) : ''}
    ${p.mode === 'float' ? control('pin', 'pin', '固定到侧栏') : html`<span class="prb-expand">${control('expand', expanded ? 'chevron-down' : 'chevron-up', expanded ? '收起阅读' : '展开阅读')}</span>`}
    ${question && p.question.available ? control('full', 'expand', '展开完整题目') : ''}
    ${p.problem && !p.transient ? control('details', 'edit', '问题详情与编辑') : ''}
    ${control('close', 'x', '关闭预览')}
  </header>`;
}

function manage(p) {
  return p.transient ? '' : html`<button class="ui-btn ui-btn--ghost ui-btn--sm prb-manage" data-prb="picker">${icon('link')}管理关联</button>`;
}

function issue(p) {
  return html`<div class="prb-issue">
    <h2>${p.problem.title}</h2>
    ${p.problem.basis === 'ai_hypothesis' ? html`<small>AI 假设 · 待确认</small>` : ''}
    ${p.problem.description_md ? html`<div class="prb-markdown q-md">${raw(markdown(p.problem.description_md))}</div>` : ''}
  </div>
  <div class="prb-neighbors">
    <div class="prb-neighbor-head">
      <strong>关联题目 <span>${p.questions.length}</span></strong>${manage(p)}
      ${!p.transient ? pager(p.questions, p.index) : ''}
      ${p.questions.length && !p.transient ? control('directory', 'list', p.directory ? '关闭题目目录' : '题目目录') : ''}
    </div>
    ${p.directory ? html`<div class="prb-directory">${p.questions.map((q, i) => html`
      <button data-preview="jump" data-index="${i}" aria-current="${i === p.index ? 'true' : 'false'}">
        <span>${q.uid}</span><small>${q.available ? q.category : '归档或不可用'}</small>${i === p.index ? icon('check') : ''}
      </button>`)}</div>` : ''}
    ${p.questions.length ? '' : html`<p class="prb-muted">还没有关联题目。</p>`}
  </div>`;
}

function question(p, q) {
  if (!q) return '';
  return html`<div class="prb-paper" data-key="paper-${q.question_id}">
    <div class="prb-paper-meta">
      ${p.problem ? html`<button title="查看这道题的全部关联问题" data-preview="follow" data-id="${q.question_id}">${q.uid}${icon('arrow-right')}</button>` : html`<strong>${q.uid}</strong>`}
      <span>${[q.subject, q.category].filter(Boolean).join(' · ')}</span>
      ${p.problem && q.available ? control('full', 'expand', '展开完整题目') : ''}
    </div>
    ${!q.available ? html`<p class="prb-muted">这道题已归档或无法读取，仍保留关联。</p>` : html`
      <div data-prb-paper="${q.question_id}" data-key="qview" data-morph="skip"></div>
      ${p.transient ? '' : html`<button class="prb-reveal" aria-expanded="${p.reveal ? 'true' : 'false'}" data-preview="reveal">
        ${icon('book')}${p.reveal ? '收起答案与解析' : '答案与解析'}${icon(p.reveal ? 'chevron-up' : 'chevron-down')}
      </button>`}`}
  </div>`;
}

function related(p) {
  return html`<div class="prb-neighbors">
    <div class="prb-neighbor-head"><strong>关联问题 <span>${p.problems.length}</span></strong>${manage(p)}</div>
    <div class="prb-related">${p.problems.map(item => html`<button data-preview="follow" data-id="${item.id}">
      <span>${item.title}</span>${icon('chevron-right')}</button>`)}</div>
  </div>`;
}

export function previewView(s, p) {
  if (!p) return '';
  const q = currentQuestion(p);
  return html`<aside class="prb-preview is-${p.mode} ${p.transient ? 'is-transient' : ''}"
      aria-label="${p.transient ? '悬停预览' : '节点预览'}" data-preview-id="${p.id}" data-key="preview-${p.id}">
    ${heading(p, !p.transient && s.trail.length > 0, s.expanded)}
    <div class="prb-preview-scroll" data-key="read-${p.id}">
      ${p.problem ? issue(p) : ''}${question(p, q)}${p.question ? related(p) : ''}
    </div>
  </aside>`;
}
