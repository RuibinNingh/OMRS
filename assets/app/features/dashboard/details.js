/** 仪表盘的只读题目清单，复用共享抽屉与题目弹窗。 */
import { html, each } from '../../core/html.js';
import { morph } from '../../core/dom.js';
import { get } from '../../core/api.js';
import { button } from '../../ui/button.js';
import { openDrawer } from '../../ui/drawer.js';
import { skeleton } from '../../ui/skeleton.js';
import { status } from '../../ui/status.js';
import { empty } from '../../ui/empty.js';
import { viewQ } from '../../domain/question/index.js';

const LABELS = { new: '新题', review: '复习', killed_review: '击杀复核', relearn: '重练', early: '提前巩固' };
const keyOf = item => item.question_id || item.uid;
export const recommendationKind = item => ['new_fresh', 'new_backlog'].includes(item.kind) ? 'new' : item.kind;

function questionList(items, kind = 'recommendation') {
  if (!items.length) return empty({ title: '当前没有这类题目', hint: '推荐会随练习与计划进度更新。', compact: true });
  return html`<ol class="dsh-detail-list">${each(items, keyOf, item => html`<li>
    ${button({ label: `${item.subject || '未分类'} · ${item.category || item.uid}`, iconRight: 'arrow-right', variant: 'ghost', action: 'dashboard.question', arg: keyOf(item) })}
    <p>${item.uid}</p><p>${kind === 'activity' ? `当天练习 ${item.count} 次 · ${item.correct} 对 · ${item.count - item.correct} 错` : item.reason?.text || '当前今日推荐'}</p>
  </li>`)}</ol>`;
}

export function createDetails() {
  let drawer = null, token = 0, currentKind = '', questions = [];
  const close = () => { token += 1; drawer?.close(false); drawer = null; };
  function open(title, body, footer) {
    close();
    drawer = openDrawer({ title, body, footer, onClose: () => { drawer = null; token += 1; } });
  }
  async function recommendation(kind) {
    if (!LABELS[kind]) return;
    const reuse = drawer && currentKind === kind;
    currentKind = kind;
    questions = [];
    if (reuse) morph(drawer.body, skeleton({ lines: 4 }));
    else open(`${LABELS[kind]} · 新增建议`, skeleton({ lines: 4 }),
      button({ label: '打开今日推荐', action: 'dashboard.openReview', variant: 'primary' }));
    const mine = ++token;
    const result = await get('/api/recommend?due_count=0&prof_count=0');
    if (mine !== token || !drawer) return;
    if (!result.ok) {
      morph(drawer.body, html`${status({ tone: 'danger', text: `读取推荐失败：${result.error?.message || '未知错误'}`, block: true })}
        ${button({ label: '重试', action: 'dashboard.retryRecommendation' })}`);
      return;
    }
    questions = (result.data?.today?.items || result.data?.items || []).filter(item => recommendationKind(item) === kind);
    morph(drawer.body, html`<p class="dsh-detail-note">当前建议 ${questions.length} 题，点击查看完整题面。</p>${questionList(questions)}`);
  }
  return {
    recommendation, close,
    retry: () => recommendation(currentKind),
    activity(day) {
      if (!day?.questions?.length) return;
      open(`${day.key} · 练过的题`, html`<p class="dsh-detail-note">当天练过 ${day.questionCount} 道题${day.questionCount > day.questions.length ? `，展示最近 ${day.questions.length} 道` : ''}。点击查看当前题面。</p>${questionList(day.questions, 'activity')}`);
      questions = day.questions;
    },
    question(key) { if (questions.some(item => keyOf(item) === key)) void viewQ(key, questions.map(keyOf)); },
  };
}
