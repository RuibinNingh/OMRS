/**
 * 数据复盘页（P6 第 2 轮起的 features 页面；原 assets/data.js）。
 * - 契约：page = { id: 'data', title, mount(root, ctx) → unmount, actions }；动作命名空间 'data'。
 * - 数据：/api/analytics 每次进入页面、点「刷新」、以及统计快照变化（store.data，写操作之后）时重拉；
 *   所有图表与明细共用 analytics 响应。首次加载超过 300ms 才出骨架；失败时显示原因与「重试」，已有数据时保留旧数据只在顶部报错。
 * - 导出：GET /api/export-review 存成文件（core/download）。
 * - 总览里的数字经 data.list 下钻到题目分区；题目弹窗经 domain，上下题沿用当前筛选的完整结果。
 */
import { morph } from '../../core/dom.js';
import { get } from '../../core/api.js';
import { downloadResponse } from '../../core/download.js';
import { bindTabs, selectTab } from '../../ui/tabs.js';
import { toast } from '../../ui/toast.js';
import { viewQ, qvSetContext } from '../../domain/question/index.js';
import * as S from './state.js';
import { view } from './view.js';
import { activeItems, composition, countOf, questionRows } from './progress.js';

const s = S.state;
const boundTabs = new WeakSet();
let ctl = null;

function createController(root) {
  let token = 0;
  let slow = 0;
  let tablist;

  function env() {
    const a = s.analytics || {};
    const items = activeItems(a.items);
    const today = S.todayOf(a);
    const questions = questionRows(items, s, today);
    qvSetContext('data-progress', questions.uids);
    const weeks = S.weeks(a.accuracy?.weekly, today);
    return {
      s, a, today, questions, weeks, total: items.length, counts: composition(items),
      tally: Object.fromEntries(['due', 'trouble', 'revived'].map(key => [key, countOf(items, key, today)])),
      recent: S.recent(weeks), days: S.dueDays(a.forecast), subjects: S.subjectRows(a, items), labels: S.labelRows(a, items),
      dist: S.distributions(a, items), killCount: items.reduce((sum, item) => sum + S.num(item.kill_count), 0),
    };
  }
  function paint() {
    morph(root, view(env()));
    tablist = root.querySelector('.dat-bar [role="tablist"]');
    if (tablist && !boundTabs.has(tablist)) {
      bindTabs(tablist);
      tablist.addEventListener('ui-tabs:change', event => { s.section = event.detail.id; });
      boundTabs.add(tablist);
    }
  }

  function openList(filter) {
    Object.assign(s, { filter, subject: '', query: '', page: 1 });
    const tab = root.querySelector('#dat-tab-questions');
    selectTab(tablist, tab);
    paint();
    tab.focus();
  }

  async function load() {
    const mine = ++token;
    clearTimeout(slow);
    if (s.analytics) { s.phase = 'loading'; paint(); }
    else slow = setTimeout(() => { if (mine === token && ctl) { s.phase = 'loading'; paint(); } }, 300);
    const res = await get('/api/analytics');
    if (mine !== token) return;
    clearTimeout(slow);
    if (res.ok && res.data && typeof res.data === 'object') {
      s.analytics = res.data;
      s.phase = 'ready';
      s.error = '';
    } else {
      s.phase = 'error';
      s.error = res.error?.message || '未知错误';
    }
    if (ctl) paint();
  }

  async function exportReview() {
    if (s.exporting) return;
    s.exporting = true;
    s.exportError = '';
    paint();
    try {
      const response = await fetch('/api/export-review', { credentials: 'same-origin' });
      if (!response.ok) {
        let message = `HTTP ${response.status}`;
        try { message = (await response.json()).msg || message; } catch (error) { /* 非 JSON 错误体 */ }
        throw new Error(message);
      }
      const name = await downloadResponse(response, `OMRS-复盘-${new Date().toISOString().slice(0, 10)}.md`);
      toast(`已导出 ${name}`, { kind: 'ok' });
    } catch (error) {
      s.exportError = error.message || '未知错误';
    } finally {
      s.exporting = false;
      if (ctl) paint();
    }
  }

  return { paint, load, exportReview, openList,
    toggle(name) { s.open = (s.open ?? S.subjectRows(s.analytics, activeItems(s.analytics.items))[0]?.name) === name ? '' : name; paint(); },
    group(value) { s.group = value; paint(); },
    filter(key, value) { s[key] = value; if (key !== 'page') s.page = 1; paint(); },
    dispose() { clearTimeout(slow); token += 1; } };
}

export const page = {
  id: 'data',
  title: '数据复盘',
  mount(root, ctx) {
    ctl = createController(root);
    const change = event => {
      if (event.target.id === 'dat-subject') ctl?.filter('subject', event.target.value);
      if (event.target.name === 'dat-group') ctl?.group(event.target.value);
    };
    root.addEventListener('change', change);
    const offs = [
      ctx.store.subscribe(() => { ctl?.paint(); ctl?.load(); }, st => st.data),
      ctx.bus.on('labels', () => ctl?.paint()),
    ];
    ctl.paint();
    ctl.load();
    return () => { root.removeEventListener('change', change); offs.forEach(off => off()); ctl?.dispose(); ctl = null; };
  },
  actions: {
    refresh: () => ctl?.load(),
    export: () => ctl?.exportReview(),
    list: ({ arg }) => ctl?.openList(arg),
    toggle: ({ arg }) => ctl?.toggle(arg),
    detail: ({ arg }) => viewQ(arg, 'data-progress'),
    filter: ({ arg }) => ctl?.filter('filter', arg),
    search: ({ value }) => ctl?.filter('query', value),
    page: ({ arg }) => ctl?.filter('page', Number(arg)),
  },
};
