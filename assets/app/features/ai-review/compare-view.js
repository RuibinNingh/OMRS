/** 左右对照：改动直接标在渲染后的正文上。公式整体比较；含复杂排版时退回整段标记。 */
import { html, raw } from '../../core/html.js';
import { renderMd, renderMdInline } from '../../domain/question/index.js';
import { normalizeMathDelimiters } from '../../domain/question/math-text.js';
import { problemMarkdown } from '../../domain/problem-markdown.js';
import { diffTokens, diffUseful, diffList } from './diff.js';

const RICH = /\$\$[\s\S]+?\$\$|\$[^$\n]+\$|!\[\[[^\]]+\]\]|!\[[^\]]*\]\([^)]+\)|[A-Za-z0-9_.]+|[^\S\n]+|[\s\S]/gu;
// 这些排版依赖整行或整段，拆开后会变样。
const BLOCK = /```|\*\*|`|^\s*\||^#{1,6}\s|^\s*>|\$\$[^$]*\n[^$]*\$\$/m;

export const text = (value, problem = false) => value
  ? html`<div class="q-md">${raw((problem ? problemMarkdown : renderMd)(String(value)))}</div>` : html`<p class="arv-muted">（空）</p>`;

function side(parts, drop) {
  const lines = [[]];
  for (const part of parts) {
    if (part.op === drop) continue;
    part.text.split('\n').forEach((piece, i) => {
      if (i) lines.push([]);
      if (!piece) return;
      const body = raw(renderMdInline(piece));
      lines.at(-1).push(part.op === 'eq' ? body : part.op === 'del' ? html`<del>${body}</del>` : html`<ins>${body}</ins>`);
    });
  }
  return html`<div class="q-md">${lines.filter(line => line.length).map(line => html`<p>${line}</p>`)}</div>`;
}

/** 返回渲染后的 { before, after }。 */
export function marked(before, after, problem = false) {
  const a = normalizeMathDelimiters(before), b = normalizeMathDelimiters(after);
  if (!problem && !BLOCK.test(a) && !BLOCK.test(b)) {
    const parts = diffTokens(a.match(RICH) || [], b.match(RICH) || []);
    if (diffUseful(parts)) return { before: side(parts, 'ins'), after: side(parts, 'del') };
  }
  const paragraphs = value => value.split(/\n\s*\n/).map(row => row.trim()).filter(Boolean);
  const left = paragraphs(a), right = paragraphs(b);
  const whole = rows => rows.every(row => (row.match(/\$\$/g) || []).length % 2 === 0 && !row.includes('```'));
  if (left.length + right.length > 2 && whole(left) && whole(right)) {
    const parts = diffTokens(left, right, { join: false });
    if (parts.some(part => part.op === 'eq')) {
      const column = drop => html`${parts.filter(part => part.op !== drop)
        .map(part => part.op === 'eq' ? text(part.text, problem) : html`<div class="arv-block" data-op="${part.op}">${text(part.text, problem)}</div>`)}`;
      return { before: column('ins'), after: column('del') };
    }
  }
  return { before: text(before, problem), after: text(after, problem) };
}

/** 左边是依据，右边是结果；没有依据时只显示结果。 */
export function pair({ label = '', leftLabel = '原来', rightLabel = '改成', left = '', right }) {
  return html`<section class="arv-pair"${left ? '' : html` data-single`}>${label ? html`<h3>${label}</h3>` : ''}
    ${left ? html`<div class="arv-pane"><small>${leftLabel}</small>${left}</div>` : ''}
    <div class="arv-pane is-result">${rightLabel ? html`<small>${rightLabel}</small>` : ''}${right}</div></section>`;
}
export const fact = (label, body) => html`<div class="arv-fact"><small>${label}</small><div>${body}</div></div>`;
export const chips = (before, after) => {
  const parts = diffList(before, after);
  return parts.length ? html`<span class="arv-marks">${parts.map(part => part.op === 'del' ? html`<del>${part.text}</del>`
    : part.op === 'ins' ? html`<ins>${part.text}</ins>` : html`<span>${part.text}</span>`)}</span>` : '无';
};

/** 单行题干：长文截断时不切开公式。 */
export function excerpt(value, limit = 140) {
  let line = normalizeMathDelimiters(value).replace(/!\[\[.+?\]\]|!\[.*?\]\(.*?\)/g, '').replace(/\s+/g, ' ').trim();
  if (line.length > limit) {
    line = line.slice(0, limit);
    if ((line.match(/\$/g) || []).length % 2) line = line.slice(0, line.lastIndexOf('$')).replace(/\$$/, '');
    line += '…';
  }
  return raw(renderMdInline(line));
}
