/** 数据复盘的题目分区：一张清单，用筛选切换；整行打开共享题目弹窗。 */
import { html, each } from '../../core/html.js';
import { button } from '../../ui/button.js';
import { select } from '../../ui/select.js';
import { empty } from '../../ui/empty.js';
import { formatMastery } from '../../core/format.js';
import { masteryOf } from '../../domain/items.js';
import { pct } from './state.js';
import { statusOf, recordOf, nextReview } from './progress.js';

const pips = (count, tone) => Array.from({ length: count }, () => html`<i class="dat-pip" data-tone="${tone}"></i>`);

function row(item, today) {
  const { attempts, wrong, pips: [good, bad] } = recordOf(item);
  const cells = { status: statusOf(item), mastery: formatMastery(masteryOf(item)), recall: pct(item.recall), next: nextReview(item, today) };
  const label = `${item.uid}，${item.subject} / ${item.category || '未分类'}，${cells.status}，练 ${attempts} 次错 ${wrong} 次，掌握度 ${cells.mastery}，记忆预测 ${cells.recall}，下次复习 ${cells.next}`;
  return html`<li data-key="${item.uid}"><button type="button" class="dat-q" data-action="data.detail" data-arg="${item.uid}" aria-label="${label}">
    <span class="dat-q__name">${item.uid}<small>${item.subject}</small></span>
    <span class="dat-q__status">${cells.status}</span>
    <span class="dat-q__record">${pips(good, 'bar')}${pips(bad, 'soft')}<small>${attempts ? `练 ${attempts} 错 ${wrong}` : '—'}</small></span>
    <span class="dat-q__n">${cells.mastery}</span><span class="dat-q__n">${cells.recall}</span><span class="dat-q__next">${cells.next}</span>
  </button></li>`;
}

export function questionsView(s, list, today) {
  return html`<section class="dat-card" data-key="questions" aria-label="题目清单">
    <div class="dat-tools">
      <div class="dat-filters" role="group" aria-label="按状态筛选">${each(list.counts, item => item.key, item => button({
    label: `${item.label} ${item.count}`, action: 'data.filter', arg: item.key, pressed: s.filter === item.key }))}</div>
      <div class="dat-search">${select({ id: 'dat-subject', label: '科目', value: s.subject,
    options: [{ value: '', label: '全部科目' }, ...list.subjects.map(value => ({ value, label: value }))] })}
        <input class="ui-input" id="dat-search" type="search" aria-label="搜索题目" placeholder="搜索题目、分类或标记" enterkeyhint="search" value="${s.query}" data-input="data.search"></div>
    </div>
    ${list.rows.length ? html`<div><div class="dat-q dat-q--head" aria-hidden="true"><span>题目</span><span>状态</span><span>战绩</span><span class="dat-q__n">掌握度</span><span class="dat-q__n">记忆预测</span><span class="dat-q__next">下次复习</span></div>
      <ul class="dat-rows">${each(list.rows, item => item.uid, item => row(item, today))}</ul></div>`
    : empty({ icon: 'search', compact: true, title: '没有符合条件的题目', hint: '换一个筛选，或清空搜索。' })}
    ${list.pages > 1 ? html`<div class="dat-pager"><span class="dat-note" role="status">第 ${list.page} / ${list.pages} 页</span>
      ${button({ label: '上一页', action: 'data.page', arg: list.page - 1, disabled: list.page <= 1 })}${button({ label: '下一页', action: 'data.page', arg: list.page + 1, disabled: list.page >= list.pages })}</div>` : ''}
  </section>`;
}
