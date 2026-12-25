/** 工作台入口：装配共享服务并启动当前路由。 */
import { connectReview, connectReviewPanel } from './domain/ai-review.js';
import { installReviewNotice } from './domain/review-notice.js';
import { lazyPage } from './core/lazy-page.js';
import { toast } from './ui/toast.js';
import { startShell, applyChrome } from './shell.js';
import { page as instantPage } from './features/instant/index.js';
import { page as feedbackPage } from './features/feedback/index.js';
import { page as questionsPage } from './features/questions/index.js';
import { page as dashboardPage } from './features/dashboard/index.js';
import { page as schedulePage } from './features/schedule/index.js';
import { page as catalogPage } from './features/catalog/index.js';
import { page as assistantPage, installAssistantDock } from './features/assistant/index.js';
import { installPalette } from './features/palette/index.js';
import { installMobileNav } from './mobile-nav.js';
import { connectSessions, refreshSessions } from './domain/sessions.js';
import { connectData, reloadData } from './domain/data.js';
import { connectHistory } from './domain/history.js';
import { connectLabels, bindLabelEvents, loadLabels, pickerOpen, closePicker, managerOpen, closeManager } from './domain/labels/index.js';
import { bindQuestionDom } from './domain/question/index.js';
import { installIcons } from './ui/icon.js';
import { bindTooltips } from './ui/tooltip.js';
import { registerKeys } from './core/keys.js';
import { startActivityTracking } from './core/activity.js';
import { connectDrafts } from './domain/drafts.js';
import { initPwa } from './core/pwa.js';
import { installReauth } from './domain/reauth.js';

installIcons(document);
bindTooltips(document);
bindQuestionDom(document);
void startActivityTracking(document);
initPwa(window);
installReauth();
// 跳页后立即接收筛选、会话或练习事件的页面同步挂载；独立页面首次打开时加载。
const pages = [
  dashboardPage, schedulePage, catalogPage, questionsPage, instantPage, feedbackPage, assistantPage,
  lazyPage('problems', '问题', () => import('./features/problems/index.js'), true),
  lazyPage('ai-review', '审核中心', () => import('./features/ai-review/index.js'), true),
  lazyPage('data', '数据复盘', () => import('./features/data/index.js')),
  lazyPage('history', '历史记录', () => import('./features/history/index.js')),
  lazyPage('reports', '报告', () => import('./features/reports/index.js')),
  lazyPage('settings', '设置', () => import('./features/settings/index.js')),
  lazyPage('zuoyebang', '作业帮', () => import('./features/zuoyebang/index.js'), true),
  lazyPage('create', '录入题目', () => import('./features/create/index.js')),
];
const { router, bus } = startShell(window, pages);
connectDrafts({ bus, router, document, window });
installReviewNotice({ bus, router });
connectReview({ bus, router, document, window });
connectReviewPanel(ctx => {
  let panel, disposed = false;
  return {
    async open(...args) {
      if (!panel) {
        try {
          const module = await import('./features/ai-review/detail-panel.js');
          if (disposed) return;
          panel ||= module.createReviewPanel(ctx);
        } catch {
          if (!disposed) toast('审核详情加载失败，请检查网络后刷新页面。', { kind: 'error' });
          return;
        }
      }
      if (!disposed) return panel.open(...args);
    },
    dispose() { disposed = true; panel?.dispose(); },
  };
});
connectData({ emit: (type, payload) => bus.emit(type, payload) });
connectSessions({ emit: (type, payload) => bus.emit(type, payload) });
connectHistory({ emit: (type, payload) => bus.emit(type, payload) });
connectLabels(bus);
bindLabelEvents(document);
registerKeys('global', { escape: { inInput: true, inDialog: true, handler: () => {
  if (pickerOpen()) { closePicker(); return true; }
  if (managerOpen()) { closeManager(); return true; }
  return false;
} } });
installAssistantDock({ router, bus, doc: document });
installPalette({ router, doc: document, win: window });
installMobileNav({ router, doc: document, win: window });
applyChrome(router.page(router.resolve(window.location.hash)), document);
router.start();
try { await Promise.all([loadLabels(), reloadData(), refreshSessions()]); }
catch (error) { console.error('[omrs] 初始数据加载出错', error); }
