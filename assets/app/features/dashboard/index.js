/**
 * 仪表盘（P6 起的 features 页面；原 assets/dashboard.js + actions.js）。
 * - 契约：page = { id, title, mount(root, ctx) → unmount, actions }；动作命名空间 'dashboard'。
 * - 数据：统计快照读 store.data（domain/data.js 发布），Session 列表经 domain/sessions；两者变化（'data'、bus 的 'sessions'）都重绘。
 *   最近动态自己拉 /api/history（domain/history），每次数据刷新后重拉；Ledger 时区改了（bus 'ledger:tz'）只重新投影。
 * - 跳转：题库 → 切页后发 'questions:preset'；即时练习 → 'instant:load'；反馈录入 → 'feedback:session'；
 *   复习调度 → 'schedule:view'（打开「安排复习」）。页面之间不互相 import。
 */
import { morph } from '../../core/dom.js';
import { businessToday } from '../../core/date.js';
import { itemsOf, dueDays } from '../../domain/items.js';
import { listSessions } from '../../domain/sessions.js';
import { reloadData, lastError } from '../../domain/data.js';
import { fetchHistoryPage } from '../../domain/history.js';
import { buildPlan, lowMasteryPreset } from './plan.js';
import * as S from './state.js';
import { view } from './view.js';
import { createDetails } from './details.js';

const s = S.state;
let ctl = null;

function createController(root, ctx) {
  let recentToken = 0;
  let slow = 0;
  let today = null;
  let selectedDay = null;
  let categoryRows = [];
  const details = createDetails();

  function env() {
    const data = ctx.store.get().data;
    const items = itemsOf(data);
    const now = businessToday();
    const base = { items, data: data || {}, sessions: listSessions(), dueDays, today: now };
    s.plan = buildPlan(base);
    today = S.todaySummary(base);
    const weak = S.weakSubjects(items);
    if (!weak.some(row => row.key === s.subject)) s.subject = weak[0]?.key || '';
    const heat = S.heatmap(data?.recent_activity, now);
    selectedDay = S.activityDay(data, s.day, heat);
    categoryRows = S.weakCategories(items, s.subject);
    const err = lastError();
    return {
      ready: !!data, error: err && !items.length ? err.message : '', today, plan: s.plan, showAll: s.showAll,
      kpis: S.kpis(data, now), heat, weak, subject: s.subject, categories: categoryRows, selectedDay,
      forecast: S.forecastDays(data, now, s.forecastDay),
      recent: s.recent, recentRows: S.recentAchievements(s.recent.commits, s.recent.retraction),
    };
  }

  const paint = () => {
    const open = new Set([...root.querySelectorAll('.dsh-recent details[open]')].map(node => node.dataset.key));
    morph(root, view(env()));
    for (const node of root.querySelectorAll('.dsh-recent details')) if (open.has(node.dataset.key)) node.open = true;
  };

  async function loadRecent() {
    const token = ++recentToken;
    clearTimeout(slow);
    if (!s.recent.commits.length) {
      // 超过 300ms 还没回来才显示骨架（设计规范 §4.6）
      slow = setTimeout(() => { if (token === recentToken && ctl) { s.recent.phase = 'loading'; paint(); } }, 300);
    }
    const res = await fetchHistoryPage(null, 40);
    clearTimeout(slow);
    if (token !== recentToken) return;
    s.recent = res.ok
      ? { phase: 'ready', commits: res.commits, retraction: res.retraction, error: '' }
      : { ...s.recent, phase: 'error', error: res.error };
    if (ctl) paint();
  }

  function go(action) {
    if (!action) return;
    details.close();
    const { router, bus } = ctx;
    switch (action.go) {
      case 'questions': router.go('questions'); bus.emit('questions:preset', action.preset || {}); break;
      case 'instant': router.go('instant'); bus.emit('instant:load', action.preset || {}); break;
      case 'review': router.go('schedule'); bus.emit('schedule:view', 'arrange'); break;
      case 'feedback':
        router.go('feedback');
        if (action.session) bus.emit('feedback:session', action.session);
        break;
      case 'page': router.go(action.page); break;
      default: break;
    }
  }

  return {
    paint,
    loadRecent,
    run(arg) {
      const [row, order] = String(arg || '').split(':');
      const list = row === 'today' ? today?.actions : s.plan[Number(row)]?.actions;
      go(list?.[Number(order)]);
    },
    more() { s.showAll = !s.showAll; paint(); },
    weak(subject) { go({ go: 'questions', preset: lowMasteryPreset(subject) }); },
    lowMastery() { go({ go: 'questions', preset: lowMasteryPreset() }); },
    subject(subject) { s.subject = subject; paint(); },
    category(index) {
      const category = categoryRows[Number(index)];
      if (!category) return;
      const preset = lowMasteryPreset(s.subject, category.key);
      if (!category.low) preset['q-filter-low-mastery'] = '0';
      go({ go: 'questions', preset });
    },
    day(day) { s.day = day; paint(); },
    dayQuestions() { details.activity(selectedDay); },
    forecastDay(day) { s.forecastDay = day; paint(); },
    composition(kind) { void details.recommendation(kind); },
    retryRecommendation() { void details.retry(); },
    question(key) { details.question(key); },
    openReview() { go({ go: 'review' }); },
    page(id) { go({ go: 'page', page: id }); },
    async retry() { await reloadData(); },
    dispose() { clearTimeout(slow); recentToken += 1; details.close(); },
  };
}

export const page = {
  id: 'dashboard',
  title: '仪表盘',
  mount(root, ctx) {
    ctl = createController(root, ctx);
    const offs = [
      ctx.store.subscribe(() => { ctl?.paint(); ctl?.loadRecent(); }, st => st.data),
      ctx.bus.on('sessions', () => ctl?.paint()),
      ctx.bus.on('ledger:tz', () => ctl?.paint()),
      ctx.bus.on('history:changed', () => ctl?.loadRecent()),
    ];
    ctl.paint();
    if (ctx.store.get().data) ctl.loadRecent();
    return () => { offs.forEach(off => off()); ctl?.dispose(); ctl = null; };
  },
  actions: {
    run: ({ arg }) => ctl?.run(arg),
    more: () => ctl?.more(),
    weak: ({ arg }) => ctl?.weak(arg),
    lowMastery: () => ctl?.lowMastery(),
    subject: ({ arg }) => ctl?.subject(arg),
    category: ({ arg }) => ctl?.category(arg),
    day: ({ arg }) => ctl?.day(arg),
    dayQuestions: () => ctl?.dayQuestions(),
    forecastDay: ({ arg }) => ctl?.forecastDay(arg),
    composition: ({ arg }) => ctl?.composition(arg),
    retryRecommendation: () => ctl?.retryRecommendation(),
    question: ({ arg }) => ctl?.question(arg),
    openReview: () => ctl?.openReview(),
    go: ({ arg }) => ctl?.page(arg),
    retry: () => ctl?.retry(),
    recentRetry: () => ctl?.loadRecent(),
  },
};
