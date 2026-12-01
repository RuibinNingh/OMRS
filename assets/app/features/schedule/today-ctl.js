import { get } from '../../core/api.js';
import { morph } from '../../core/dom.js';
import { html } from '../../core/html.js';
import { openDrawer } from '../../ui/drawer.js';
import { stepperKey, stepperValue } from '../../ui/stepper.js';
import { viewQ, qvSetContext } from '../../domain/question/index.js';
import { suspendQuestion } from '../../domain/question/ops.js';
import { questionKey } from '../../domain/question/ref.js';
import { MAX_TODAY_COUNT, todayCardId, todayExplanation, todayPips, todayQuery } from './today.js';
import { tidyList } from './today-view.js';

const welcomeKey = 'omrs-schedule-welcome-dismissed';

function welcomeDismissed(date) {
  try { return globalThis.localStorage.getItem(welcomeKey) === date; } catch { return false; }
}

export function createToday({ root, paint, filters, filterProblem, onSuspended, onCapacity, isSubmitting }) {
  const state = { data: null, loading: false, error: false, showLoading: false, count: null, draft: '', inputError: '', dismissed: false, zero: false, leaving: [], folded: new Set(), expanded: '', tipsOpen: false, rhythmDate: '' };
  const suspending = new Set();
  let seq = 0;
  let debounce = 0;
  let skeletonTimer = 0;
  let pipTimer = 0;
  let lastCount = null;
  let explanation = null;
  let tidy = null;
  let active = true;
  let dismissedDay = '';
  let hoveredKey = '';
  let focusedKey = '';

  const isReady = () => state.data && !state.loading && !state.error && !filterProblem() && !isSubmitting();

  function syncDrawer() {
    if (tidy) morph(tidy.body, tidyList(state.data?.leech_items || [], suspending));
    if (explanation && state.data) morph(explanation.body, explanationBody());
  }

  function clearTimers() {
    clearTimeout(debounce);
    clearTimeout(skeletonTimer);
  }

  function fadeRemoved(next) {
    clearTimeout(pipTimer);
    state.leaving = [];
    const before = state.data?.items || [];
    if (!before.length || lastCount === state.count || !globalThis.matchMedia('(prefers-reduced-motion: no-preference)').matches) return;
    const keep = new Set(next.items.map(questionKey));
    state.leaving = todayPips(before.filter(item => !keep.has(questionKey(item)))).map(pip => ({ ...pip, leaving: true }));
    if (!state.leaving.length) return;
    const duration = globalThis.getComputedStyle(root).getPropertyValue('--dur-2').trim();
    const time = Number.parseFloat(duration);
    if (!Number.isFinite(time) || time <= 0) { state.leaving = []; return; }
    pipTimer = setTimeout(() => { state.leaving = []; paint(); }, duration.endsWith('ms') ? time : time * 1000);
  }

  async function request(mine) {
    if (!active || mine !== seq) return;
    const response = await get(todayQuery(filters(), state.count));
    if (mine !== seq || !active) return;
    clearTimeout(skeletonTimer);
    state.loading = false;
    state.showLoading = false;
    state.error = !response.ok || !response.data?.today;
    if (!state.error) {
      fadeRemoved(response.data.today);
      state.data = response.data.today;
      if (!state.data.items.some(item => questionKey(item) === state.expanded)) state.expanded = '';
      lastCount = state.count;
      const { date, suggested_count: suggested } = state.data.plan;
      const current = state.count ?? suggested;
      if (!state.inputError) state.draft = String(current);
      state.zero = current === 0;
      state.dismissed = dismissedDay === date || welcomeDismissed(date);
    }
    paint();
    syncDrawer();
  }

  function load(wait = 0) {
    if (!active) return;
    clearTimers();
    const mine = ++seq;
    state.error = false;
    state.loading = !filterProblem();
    state.showLoading = false;
    if (!state.loading) { paint(); return; }
    if (!state.data) skeletonTimer = setTimeout(() => { state.showLoading = true; paint(); }, 300);
    if (wait) debounce = setTimeout(() => request(mine), wait);
    paint();
    if (!wait) return request(mine);
  }

  function setCount(value) {
    state.count = value;
    state.draft = String(value);
    state.inputError = '';
    state.zero = value === 0;
    const input = root.querySelector('#rec-target-count');
    if (input) input.value = state.draft;
    load(250);
  }

  function field(value) {
    const valid = stepperValue(value, 0, MAX_TODAY_COUNT);
    if (valid === null) {
      state.draft = value;
      state.inputError = '请输入 0–60 之间的整数';
      paint();
      return;
    }
    setCount(valid);
  }

  function step(delta) {
    if (!state.data) return;
    const next = (state.count ?? state.data.plan.suggested_count) + Number(delta);
    setCount(Math.max(0, Math.min(MAX_TODAY_COUNT, next)));
  }

  function onKeys(event) {
    const delta = stepperKey(event);
    if (delta) step(delta);
  }
  root.addEventListener('keydown', onKeys);

  function highlight() {
    const key = focusedKey || hoveredKey;
    for (const card of root.querySelectorAll('[data-card-key]')) card.toggleAttribute('data-active', key === card.dataset.cardKey);
  }

  function pipTarget(event) {
    return event.target.closest?.('[data-pip-key]')?.dataset.pipKey || '';
  }
  function onHover(event) {
    if (event.pointerType === 'touch') return;
    const key = pipTarget(event);
    if (hoveredKey !== key) { hoveredKey = key; highlight(); }
  }
  function onLeave(event) {
    if (event.target.closest?.('[data-pip-key]')?.contains(event.relatedTarget)) return;
    if (hoveredKey) { hoveredKey = ''; highlight(); }
  }
  function onFocus(event) { focusedKey = pipTarget(event); highlight(); }
  function onBlur() { if (focusedKey) { focusedKey = ''; highlight(); } }
  root.addEventListener('pointerover', onHover);
  root.addEventListener('pointerout', onLeave);
  root.addEventListener('focusin', onFocus);
  root.addEventListener('focusout', onBlur);

  function showPip(key) {
    const item = state.data?.items.find(i => questionKey(i) === key);
    if (!item) return;
    state.folded.delete(item.group);
    state.expanded = key;
    paint();
    const card = root.ownerDocument.getElementById(todayCardId(item));
    if (!card) return;
    card.querySelector('[data-action="schedule.todayExpand"]')?.focus({ preventScroll: true });
    card.scrollIntoView({ block: 'nearest' });
  }

  function explanationBody() {
    return html`<div class="sch-today__why">${todayExplanation(state.data.plan).map(line => html`<p>${line}</p>`)}</div>`;
  }

  async function suspend(key) {
    const question = state.data?.leech_items?.find(item => questionKey(item) === key);
    if (!question || suspending.has(key)) return;
    suspending.add(key);
    syncDrawer();
    try {
      if (await suspendQuestion(question) && active) {
        state.data.leech_items = state.data.leech_items.filter(item => questionKey(item) !== key);
        syncDrawer();
        await onSuspended();
      }
    } finally {
      suspending.delete(key);
      syncDrawer();
    }
  }

  return {
    state, load, field, step, highlight,
    items: () => isReady() ? state.data.items : [],
    retry: () => load(),
    fold(event, group) {
      event.preventDefault();
      const open = state.folded.has(group);
      if (open) state.folded.delete(group); else state.folded.add(group);
      paint();
    },
    expand(key) {
      if (!state.data?.items.some(item => questionKey(item) === key)) return;
      state.expanded = state.expanded === key ? '' : key;
      paint();
    },
    warnings(event) {
      event?.preventDefault();
      state.tipsOpen = !state.tipsOpen;
      paint();
    },
    day(date) { state.rhythmDate = state.rhythmDate === date ? '' : date; paint(); },
    pip: showPip,
    tips() {
      state.tipsOpen = true;
      paint();
      const tips = root.querySelector('#today-tips > summary');
      tips?.focus({ preventScroll: true });
      tips?.scrollIntoView({ block: 'nearest' });
    },
    dismiss() {
      if (!state.data) return;
      dismissedDay = state.data.plan.date;
      state.dismissed = true;
      try { globalThis.localStorage.setItem(welcomeKey, dismissedDay); } catch { /* 仅本次访问有效。 */ }
      paint();
    },
    why(el) {
      if (!state.data || explanation) return;
      explanation = openDrawer({ title: '为什么推荐这批题？', body: explanationBody(), returnFocus: el, onClose: () => { explanation = null; } });
    },
    tidy(el) {
      if (!state.data || tidy) return;
      tidy = openDrawer({ title: '建议整理', body: tidyList(state.data.leech_items || [], suspending), returnFocus: el, onClose: () => { tidy = null; } });
    },
    openTidy(key) {
      const question = state.data?.leech_items?.find(item => questionKey(item) === key);
      if (!question) return;
      qvSetContext('schedule-tidy', state.data.leech_items.map(item => item.uid));
      tidy?.close();
      viewQ(question.uid, 'schedule-tidy');
    },
    capacity() { onCapacity(); },
    suspend,
    dispose() {
      active = false;
      seq += 1;
      clearTimers();
      clearTimeout(pipTimer);
      explanation?.close();
      tidy?.close();
      root.removeEventListener('keydown', onKeys);
      root.removeEventListener('pointerover', onHover);
      root.removeEventListener('pointerout', onLeave);
      root.removeEventListener('focusin', onFocus);
      root.removeEventListener('focusout', onBlur);
    },
  };
}
