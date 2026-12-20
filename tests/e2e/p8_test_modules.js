// 仅供 E2E：历史断言读取具名全局；导入主应用实际使用的模块，不恢复生产全局。
if (location.protocol === 'http:' || location.protocol === 'https:') {
// HTML 的主模块可能带内容版本地址；沿用同一根路径，避免创建另一套领域单例。
const moduleBase = new Promise(resolve => {
  const discover = () => {
    const main = document.querySelector('script[type="module"][src$="app/main.js"]');
    resolve(main ? new URL('../', main.src) : new URL('/assets/', location.origin));
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', discover, { once: true });
  else discover();
});
const m = async p => import(new URL(p.slice('/assets/'.length), await moduleBase).href);
window.__p8TestReady = Promise.all([
  m('/assets/app/domain/data.js'),
  m('/assets/app/domain/items.js'),
  m('/assets/app/domain/sessions.js'),
  m('/assets/app/domain/question/index.js'),
  m('/assets/app/features/questions/index.js'),
  m('/assets/app/features/schedule/state.js'),
  m('/assets/app/features/schedule/arrange.js'),
  m('/assets/app/features/instant/state.js'),
  m('/assets/app/domain/labels/index.js'),
]).then(([data, items, sessions, question, questions, schedule, arrange, instant, labels]) => {
  const getter = (name, read) => Object.defineProperty(window, name, { configurable: true, get: read });
  getter('DATA', data.currentData);
  getter('SESSIONS', sessions.listSessions);
  getter('ACTIVE_FB_SESSION', sessions.activeSessionId);
  getter('SCH_VIEW', () => schedule.state.view);
  getter('SCH_EXPORT_RETURN', () => schedule.state.exportReturn);
  getter('REC_DATA_V2', () => arrange.arrange.data);
  getter('REC_LOADING', () => arrange.arrange.loading);
  getter('REC_ERROR', () => arrange.arrange.error);
  getter('INSTANT_QUEUE', () => instant.state.queue);
  getter('QUESTION_CACHE', question.detailCacheObject);
  getter('LABELS', labels.allLabels);
  window.reloadData = data.reloadData;
  window.getDueDays = items.dueDays;
  window.viewQ = question.viewQ;
  window.closeModal = question.closeModal;
  window.questionsLoadPreset = preset => { questions.loadPreset(preset); window.__omrs.router.go('questions'); window.__omrs.emit('questions:render'); };
  window.instLoadPractice = preset => { window.__omrs.router.go('instant'); window.__omrs.emit('instant:load', preset); };
  window.renderFb = () => window.__omrs.emit('feedback:render');
  window.resetFeedbackForm = () => window.__omrs.emit('feedback:reset');
  window.fbClearResults = () => window.__omrs.emit('feedback:clear-results');
  window.fbSessionProgress = sessions.sessionProgress;
});
}
