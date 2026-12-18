import { masteryChangeText, nextReviewSummary, nextReviewText } from '../../domain/question/next-review.js';
/**
 * 即时练习：视图模板（只产出 html``，由 index.js 用 morph 差量写入 #panel-instant）。
 * 约定：会出现 / 消失的块都带 data-key，morph 按 key 对齐，不会因为某块缺席而把后面的节点整排重建；
 * 题面挂载点带 data-morph="skip" 与「uid + 是否翻开 + 排版」的 key——只有换题、翻答案或切换排版时才换新挂载点，判定、打分、切队列都不碰题面。
 */
import { html, each, cls } from '../../core/html.js';
import { button } from '../../ui/button.js';
import { icon } from '../../ui/icon.js';
import { select } from '../../ui/select.js';
import { tag } from '../../ui/tag.js';
import { empty } from '../../ui/empty.js';
import { skeleton } from '../../ui/skeleton.js';
import { progress } from '../../ui/progress.js';
import { status } from '../../ui/status.js';
import { kbd } from '../../ui/kbd.js';
import { labelChip, labelChips } from '../../domain/labels/index.js';
import { counts, currentItem, isJudged, nextOpenIndex, queueEntries, QUEUE_FILTERS } from './state.js';
import { formatMastery, formatPercent } from '../../core/format.js';
import { masteryOf, VALUE_POOL_LABELS } from '../../domain/items.js';
import { dueLabel } from '../../domain/question/review-cycle.js';

const pct = value => formatPercent(value);
const masteryText = item => formatMastery(masteryOf(item), { newLabel: item.recall === null ? '新题' : '—' });
const SOURCE = { due: ['到期', 'warning'], proficiency: ['巩固', 'info'] };

export function dueText(days) {
  if (days == null) return ['未排期', ''];
  if (days < 0) return [`逾期 ${-days} 天`, 'is-overdue'];
  if (days === 0) return ['今日到期', 'is-due'];
  return [`${days} 天后到期`, ''];
}

function options(values, placeholder, value) {
  return [{ value: '', label: placeholder }, ...values.map(v => ({ value: v, label: v }))]
    .concat(value && !values.includes(value) ? [{ value, label: value }] : []);
}

function filterBar(s, env) {
  const f = s.filters, c = counts(s);
  const { subjects, categories, ktags } = env.facets;
  const loading = s.loading || s.phase === 'loading';
  const labels = env.labels;
  const range = s.cardId ? s.cardTitle : [f.subject, f.category, f.ktag, ...f.labels].filter(Boolean).join(' · ') || '全部题目';
  return html`<section class="inst-bar" data-key="bar" aria-label="练习设置">
    <div class="inst-bar__line" data-key="line">
      <div class="inst-bar__summary"><span class="inst-bar__range" title="${range}">${range}</span>
        <span class="inst-bar__progress">${c.total ? `已判定 ${c.judged} / ${c.total} · 待提交 ${c.pending}` : '按推荐算法取题'}</span></div>
      <div class="inst-bar__actions">
        ${s.cardId ? '' : html`<button class="ui-btn" data-action="instant.settings" aria-expanded="${s.settingsOpen && !s.focused ? 'true' : 'false'}" aria-controls="instant-settings">${icon('sliders')}<span>设置</span></button>`}
        <button class="ui-btn" data-action="instant.layoutMenu" aria-haspopup="menu" aria-expanded="${s.menu === 'layout' ? 'true' : 'false'}">${icon('table')}<span>排版</span></button>
        ${button({ label: s.focused ? '退出专注' : '专注模式', icon: 'target', iconOnly: true, pressed: s.focused, action: 'instant.focus', disabled: !c.total, title: s.focused ? '退出专注模式' : '专注模式' })}
        ${c.total ? html`<button class="ui-btn inst-queue-toggle" data-action="instant.queue" aria-label="练习队列" aria-haspopup="dialog">${icon('list')}<span>队列</span></button>` : ''}
        <button class="${cls('ui-btn', !c.total && 'ui-btn--primary', loading && 'is-loading')}" data-action="instant.load" aria-label="${loading ? '正在取题' : c.total ? '换一组' : '加载推荐'}" aria-busy="${loading ? 'true' : 'false'}" title="${c.total ? '按当前筛选重新取一组题' : '加载推荐题目'}"${loading || s.submitting ? html` disabled` : ''}>${icon(c.total ? 'refresh' : 'play')}<span class="ui-btn__label">${loading ? '正在取题' : c.total ? '换一组' : '加载推荐'}</span></button>
      </div>
    </div>
    ${s.cardId ? html`<div class="inst-bar__card" data-key="practice"><span>临时练习 · 固定题序</span>${s.chatDeleted ? '' : button({ label: '重新练一轮', size: 'sm', action: 'instant.restartPractice', disabled: s.submitting })}</div>` : ''}
    ${s.chatDeleted ? status({ tone: 'warning', text: '关联对话已删除，当前练习仍可继续提交。', block: true }) : ''}
    ${s.unavailable.length ? status({ tone: 'warning', text: `${s.unavailable.length} 道题已删除或停用，按原题序跳过：${s.unavailable.map(i => i.uid_at_creation).join('、')}`, block: true }) : ''}
    ${!s.cardId && s.settingsOpen && !s.focused ? html`<div class="inst-settings" id="instant-settings" data-key="settings">
      <div class="inst-bar__filters" data-change="instant.filter">
        ${select({ id: 'instant-subject', label: '科目', options: options(subjects, '全部科目', f.subject), value: f.subject })}
        ${select({ id: 'instant-category', label: '分类', options: options(categories, '全部分类', f.category), value: f.category })}
        ${select({ id: 'instant-ktag', label: '知识点', options: options(ktags, '全部知识点', f.ktag), value: f.ktag })}
        <label class="inst-count"><span class="inst-count__label">题数</span><input class="inst-count__input" type="number" id="instant-count" inputmode="numeric" min="1" max="50" value="${f.count}"></label>
        ${button({ label: '清空筛选', variant: 'ghost', action: 'instant.clearFilters' })}
      </div>
      ${labels.length ? html`<div class="inst-bar__labels" role="group" aria-label="标记筛选">
        <span class="inst-bar__cap">标记</span>
        ${each(labels, l => l.name, l => html`<button type="button" class="ui-btn ui-btn--sm ui-btn--ghost inst-lblf" data-key="${l.name}" data-action="instant.label" data-arg="${l.name}" aria-pressed="${f.labels.includes(l.name) ? 'true' : 'false'}" title="${l.name}">${labelChip(l.name)}</button>`)}
        ${f.labels.length > 1 ? html`<span class="inst-bar__mode" data-change="instant.labelMode">${select({ id: 'instant-label-mode', label: '标记匹配方式', size: 'sm', value: f.labelMode, options: [{ value: 'any', label: '任一命中' }, { value: 'all', label: '全部命中' }] })}</span>` : ''}
      </div>` : ''}
      <p class="inst-bar__note">修改筛选后点击「加载推荐」应用；提交判定才记录练习，不创建复习调度。</p>
    </div>` : ''}
  </section>`;
}

function tools(s, row) {
  return html`<div class="inst-tools" data-key="tools" role="group" aria-label="题目工具">
    ${button({ label: '记错因', icon: 'edit', action: 'instant.reflection' })}
    <span class="inst-tools__desktop">${button({ label: '编辑', action: 'instant.edit' })}${button({ label: '标记', icon: 'tag', action: 'instant.labels' })}${button({ label: '加入展示板', icon: 'plus', action: 'instant.board' })}</span>
    <button class="ui-btn" data-action="instant.tools" aria-label="更多题目操作" aria-haspopup="menu" aria-expanded="${s.menu === 'tools' ? 'true' : 'false'}">${icon('more-h')}<span>更多</span></button>
    ${row.submitted ? tag({ label: '已提交', tone: 'success' }) : isJudged(row) ? tag({ label: '待提交', tone: 'warning' }) : ''}
  </div>`;
}

function navigation(s, row) {
  const c = counts(s);
  return html`<footer class="inst-actions" data-key="actions">
    <nav class="inst-card__nav" aria-label="切题">
      ${button({ label: '上一题', icon: 'arrow-left', iconOnly: true, title: '上一题（K）', action: 'instant.prev', disabled: s.index <= 0 })}
      ${button({ label: row.revealed ? '收起答案' : '显示答案', icon: row.revealed ? 'eye-off' : 'eye', action: 'instant.toggleAnswer', variant: row.revealed ? 'default' : 'primary' })}
      ${button({ label: '下一题', icon: 'arrow-right', iconOnly: true, title: '下一题（J）', action: 'instant.next', disabled: s.index >= s.queue.length - 1 })}
    </nav>
    <div class="inst-actions__end">${button({ label: '下一道未判定', action: 'instant.nextOpen', disabled: nextOpenIndex(s.queue, s.results, s.index) < 0 })}
    ${button({ label: s.submitting ? '正在提交' : c.pending ? `提交 ${c.pending} 道` : '提交已判定', variant: 'primary', icon: 'send', action: 'instant.submit', loading: s.submitting, disabled: !c.pending })}</div>
    ${s.submitError ? status({ tone: 'danger', text: `提交失败：${s.submitError}`, block: true }) : ''}
  </footer>`;
}

function cardHead(s, item, env) {
  const [source, tone] = SOURCE[item._source] || SOURCE.due;
  const [, dueCls] = dueText(env.dueDays(item));
  const dueTone = { 'is-overdue': 'danger', 'is-due': 'warning' }[dueCls] || 'neutral';
  return html`<header class="inst-card__head" data-key="head">
    <div class="inst-card__pos">
      <h3 class="inst-card__title" id="inst-card-title">第 ${s.index + 1} 题<span class="inst-card__of"> / ${s.queue.length}</span></h3>
      <span class="inst-card__uid">${item.uid}</span>${tag({ label: source, tone })}
    </div>
    <div class="inst-card__meta">
      <span class="inst-card__context">${item.subject ? tag({ label: item.subject }) : ''}${item.category ? tag({ label: item.category }) : ''}</span>
      ${tag({ label: `掌握度 ${masteryText(item)}` })}${tag({ label: html`<span class="inst-card__pool">${VALUE_POOL_LABELS[item.value_pool] || '基础'}</span>价值 ${item.value_score ?? '—'}`, title: item.value_reason || '' })}${tag({ label: dueLabel(item), tone: dueTone })}
      <span class="inst-card__secondary">${tag({ label: `难度 ${item.difficulty ?? '?'}` })}${tag({ label: `记忆预测 ${pct(item.recall)}` })}</span>
    </div>
  </header>`;
}

function grading(row, submitting) {
  const locked = row.submitted || submitting;
  const verdict = (value, label, ico, key) => html`<button type="button" class="${cls('ui-btn', 'inst-verdict__btn', `inst-verdict__btn--${value ? 'ok' : 'no'}`)}" data-action="instant.verdict" data-arg="${value ? '1' : '0'}" aria-pressed="${row.correct === value ? 'true' : 'false'}"${locked ? html` disabled` : ''}>${icon(ico)}<span>${label}</span>${kbd(key)}</button>`;
  const score = row.score == null ? 5 : row.score;
  return html`<section class="inst-grade" data-key="grade" aria-label="判定">
    <div class="inst-verdict" role="group" aria-label="判定对错">${verdict(true, '对', 'check', '1')}${verdict(false, '错', 'x', '2')}</div>
    <label class="inst-score"><span class="inst-score__label">主观分</span><input class="inst-score__input" type="range" min="0" max="10" step="1" value="${score}" data-input="instant.score" aria-valuetext="${score} 分"${locked ? html` disabled` : ''}><output class="inst-score__value">${score}</output></label>
    ${row.submitted ? html`<p class="inst-grade__note">${icon('lock')}这题已提交，判定不能再改。</p>` : ''}
  </section>`;
}

function card(s, env) {
  const original = currentItem(s);
  const item = env.item ? env.item(original) : original;
  const row = s.results[item.uid] || { revealed: false, correct: null, score: null, submitted: false };
  const labels = item.labels || [];
  const ktags = item.knowledge_tags || [];
  const reveal = row.revealed ? '1' : '0';
  const layout = row.revealed ? s.layout : 'stack';
  return html`<article class="inst-card" data-key="card" aria-labelledby="inst-card-title">
    ${cardHead(s, item, env)}
    ${tools(s, row)}
    ${labels.length || ktags.length ? html`<div class="inst-card__tags" data-key="tags">${labelChips(labels)}${ktags.map(t => tag({ label: t, tone: 'accent' }))}</div>` : ''}
    <div class="inst-card__qv" data-key="qv:${item.uid}:${reveal}:${layout}" data-morph="skip" data-qv-host data-uid="${item.uid}" data-reveal="${reveal}" data-layout="${layout}"></div>
    ${row.revealed || isJudged(row) ? grading(row, s.submitting) : ''}
    ${results(s)}
    <p class="inst-card__keys" data-key="keys">${kbd('J')}${kbd('K')} 切题 · ${kbd('空格')} 显示／收起答案 · ${kbd('1')}${kbd('2')} 判对错 · ${kbd('0–9')} 打分 · ${kbd('Enter')} 下一道未判定 · ${kbd('E')} 编辑 · ${kbd('Ctrl', 'Enter')} 提交</p>
    ${navigation(s, row)}
  </article>`;
}

function mainArea(s, env) {
  if (s.phase === 'loading') {
    return html`<div class="inst-card inst-card--wait" data-key="loading">${skeleton({ lines: 6, label: '正在按推荐算法取题' })}</div>`;
  }
  if (s.phase === 'error') {
    return html`<div class="inst-state" data-key="error">${empty({ icon: 'alert-circle', title: '取题失败', hint: s.error || '服务没有响应，请稍后重试。', action: { label: '重试', action: 'instant.load', icon: 'refresh' }, bordered: true })}</div>`;
  }
  if (s.phase === 'empty') {
    return html`<div class="inst-state" data-key="empty">${empty({ icon: 'filter', title: '当前筛选下没有可练的题', hint: '放宽科目、分类、知识点或标记后再试。', action: { label: '清空筛选并重新取题', action: 'instant.clear' }, bordered: true })}</div>`;
  }
  if (!s.queue.length) {
    return html`<div class="inst-state" data-key="idle">${empty({ icon: 'play', title: '还没开始练习', hint: '按今日推荐的执行顺序取题；判定结果只写练习记录，不会建调度 Session。', action: { label: '开始练习', action: 'instant.load', icon: 'play' }, bordered: true })}</div>`;
  }
  return card(s, env);
}

function queueItem(s, item, i, env) {
  item = env.item ? env.item(item) : item;
  const row = s.results[item.uid];
  const judged = isJudged(row);
  const state = row?.submitted ? 'submitted' : judged ? (row.correct ? 'ok' : 'no') : 'open';
  const mark = { submitted: ['check-circle', '已提交'], ok: ['check', '判对'], no: ['x', '判错'], open: [null, '未判定'] }[state];
  const [, dueCls] = dueText(env.dueDays(item));
  return html`<li class="inst-q-item" data-key="${item.uid}"><button type="button" class="${cls('inst-q', `is-${state}`)}" data-action="instant.go" data-arg="${i}"${i === s.index ? html` aria-current="step"` : ''} title="${item.uid} · ${mark[1]}">
    <span class="inst-q__n">${i + 1}</span>
    <span class="inst-q__main"><span class="inst-q__uid">${item.uid}</span><span class="inst-q__meta">掌握度 ${masteryText(item)} · 价值 ${item.value_score ?? '—'} · <span class="${cls('inst-q__due', dueCls)}">${dueLabel(item)}</span></span></span>
    <span class="inst-q__mark" aria-label="${mark[1]}">${mark[0] ? icon(mark[0]) : ''}</span>
  </button></li>`;
}

function summary(s) {
  const c = counts(s);
  return html`<section class="inst-sum" data-key="sum" aria-label="进度与提交">
    <div class="inst-sum__row"><span class="inst-sum__cap">已判定</span><strong class="inst-sum__num">${c.judged}<span> / ${c.total}</span></strong></div>
    ${progress({ value: c.judged, max: Math.max(1, c.total), label: '判定进度', size: 'sm' })}
    <p class="inst-sum__meta">已提交 ${c.submitted} · 待提交 ${c.pending}</p>

  </section>`;
}

const RESULT_TONE = { 已击杀: 'success', 真不会: 'danger' };

function results(s) {
  if (!s.lastSubmit.length) return '';
  return html`<section class="inst-res" data-key="res" aria-label="本次提交结果">
    <div class="inst-res__head"><h3 class="inst-rail__cap">本次提交</h3><button type="button" class="ui-btn ui-btn--ghost ui-btn--sm ai-only" data-action="instant.aiSummary" title="在 AI 侧栏总结这次练习">${icon('sparkle')}AI 小结</button></div>
    ${nextReviewSummary(s.lastSubmit) ? html`<p class="inst-res__meta">${nextReviewSummary(s.lastSubmit)}</p>` : ''}
    <ul class="inst-res__list">${each(s.lastSubmit, (r, i) => `${r.uid}:${i}`, (r, i) => {
      const ok = r.status === 'ok';
      return html`<li class="${cls('inst-res__row', ok ? 'is-ok' : 'is-err')}" data-key="${r.uid}:${i}"><span class="inst-res__uid">${r.uid}</span>${r.label ? tag({ label: r.label, tone: RESULT_TONE[r.label] || 'warning' }) : ''}<span class="inst-res__delta">${ok ? html`<span>${masteryChangeText(r)}</span><span>${nextReviewText(r)}${r.next_review_date ? html` <small>按当前节奏</small>` : ''}</span>` : (r.msg || '失败')}</span></li>`;
    })}</ul>
  </section>`;
}

export function queueView(s, env, context = 'rail') {
  const entries = queueEntries(s);
  return html`<section class="inst-queue" data-key="queue" aria-label="队列">
    <div class="inst-queue__head"><h3 class="inst-rail__cap">练习队列</h3>
      <span data-change="instant.queueFilter">${select({ id: `instant-queue-${context}`, label: '队列状态', value: s.queueFilter, options: Object.entries(QUEUE_FILTERS).map(([value, label]) => ({ value, label })) })}</span>
    </div>
    <ol class="inst-queue__list">${each(entries, e => e.item.uid, e => queueItem(s, e.item, e.index, env))}</ol>
    ${entries.length ? '' : html`<p class="inst-bar__note">此状态下没有题目，切换筛选可查看其它题目。</p>`}
  </section>`;
}

function rail(s, env) {
  return html`<aside class="inst-rail" data-key="rail" aria-label="练习队列">
    ${summary(s)}
    ${queueView(s, env)}
  </aside>`;
}

/** 桌面右栏与窄屏抽屉共用队列模板；题目与底部操作在同一阅读区域。 */
export function view(s, env) {
  const withRail = s.queue.length > 0 && (s.phase === 'ready' || s.phase === 'loading');
  return html`<div class="${cls('inst', withRail && 'inst--rail', s.focused && 'inst--focus')}" data-key="inst">
  ${filterBar(s, env)}
  <div class="inst-work" data-key="work">
    ${withRail ? rail(s, env) : ''}
    <div class="inst-main" data-key="main">${mainArea(s, env)}</div>

  </div>
</div>`;
}
