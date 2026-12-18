/**
 * 外壳：连接路由与页面。页面登记表（各页 features/<页>/index.js 导出的页面契约）决定
 * 顶栏标题、文档标题、导航高亮（侧栏一级入口 + 顶栏二级标签，aria-current）、面板显隐与工作台布局（.content.is-workbench）。
 * 导航两级：侧栏 5 个一级入口（.nav-primary[data-group]），顶栏 .subnav 只显示当前分组的二级标签（a.tab[data-tab]）。
 * 进入页面调 mount(root, ctx)，离开时执行它返回的卸载函数。
 * 新页面契约里的 actions / keys 在登记时一次性注册：动作命名空间与快捷键作用域都是页面 id（切页时外壳切作用域）。
 * 在 window.__omrs 暴露 { bus, store, router, emit }，供 domain 层跳页与测试脚本使用（页面里用 mount 收到的 ctx）；统计快照由 domain/data.js 经 bus 发 'data'，这里同步进 store.data。
 * 全局动作 app.*：跨页共用的按钮（仪表盘 / 题库 / 目录的「重新扫描」）走 data-action="app.scan"。
 */
import { createRouter } from './core/router.js';
import { createBus } from './core/bus.js';
import { createStore } from './core/store.js';
import { bindEvents, defineActions } from './core/events.js';
import { bindKeys, registerKeys, setScope } from './core/keys.js';
import { scanVault } from './domain/scan.js';
import { get } from './core/api.js';
import { syncMobileChrome } from './mobile-nav.js';

/** 页面所属的一级分组（今天 / 录入 / 题库 / 回顾 / 设置），按顶栏二级导航里的链接判断；助手整页不属于任何分组。 */
export const groupOf = (id, doc = document) => doc.querySelector(`.subnav [data-tab="${id}"]`)?.closest('[data-group]')?.dataset.group || '';

export function applyChrome(page, doc = document) {
  const title = doc.getElementById('topbar-title');
  if (title) title.textContent = page.title;
  doc.title = `${page.title} · OMRS`;
  const group = groupOf(page.id, doc);
  doc.querySelectorAll('.subnav .tab[data-tab], .topbar-action[data-tab]').forEach(tab => {
    const on = tab.dataset.tab === page.id;
    tab.classList.toggle('active', on);
    if (on) tab.setAttribute('aria-current', 'page');
    else tab.removeAttribute('aria-current');
  });
  let tabs = 0;
  doc.querySelectorAll('.subnav-group').forEach(box => {
    box.hidden = box.dataset.group !== group;
    if (!box.hidden) tabs = box.querySelectorAll('.tab[data-tab]').length;
  });
  // 分组里不止一页时，二级标签本身就是标题，h1 只留给读屏
  doc.querySelector('.topbar')?.toggleAttribute('data-subnav', tabs > 1);
  doc.querySelectorAll('.nav-primary[data-group]').forEach(link => {
    const on = link.dataset.group === group;
    link.classList.toggle('active', on);
    if (on) link.setAttribute('aria-current', 'true');
    else link.removeAttribute('aria-current');
  });
  doc.querySelectorAll('.content > .panel').forEach(panel => panel.classList.toggle('active', panel.id === `panel-${page.id}`));
  doc.querySelector('.content')?.classList.toggle('is-workbench', !!page.workbench);
  syncMobileChrome(page, group, doc);
}

/** 侧栏折叠成纯图标时，给一级入口挂 data-tooltip（悬停或键盘聚焦显示分组名）；展开时撤掉。 */
function syncCollapsedTooltips(doc) {
  const collapsed = doc.documentElement.getAttribute('data-sidebar') === 'collapsed';
  doc.querySelectorAll('.sidebar-nav .nav-primary').forEach(link => {
    if (collapsed) link.setAttribute('data-tooltip', link.querySelector('.nav-label')?.textContent.trim() || '');
    else link.removeAttribute('data-tooltip');
  });
}

/** 跨页共用的动作。scan：调 scanVault()，期间按钮置忙防重复点；在目录页时顺带重读目录树，「未进题库」提示随之更新。 */
function defineAppActions(win, router, bus) {
  let scanning = false;
  defineActions('app', {
    create: () => router.go('create'),
    collapse: () => {
      const collapsed = win.localStorage.getItem('omrs-sidebar-collapsed') === '1';
      win.localStorage.setItem('omrs-sidebar-collapsed', collapsed ? '0' : '1');
      win.document.documentElement.setAttribute('data-sidebar', collapsed ? '' : 'collapsed');
    },
    drawer: () => win.document.body.classList.toggle('drawer-open'),
    closeDrawer: () => win.document.body.classList.remove('drawer-open'),
    async scan({ el }) {
      if (scanning) return;
      scanning = true;
      const buttons = [...win.document.querySelectorAll('[data-action="app.scan"]')];
      buttons.forEach(b => { b.disabled = true; b.setAttribute('aria-busy', 'true'); });
      try {
        const scanned = await scanVault();
        if (scanned && router.current() === 'catalog') bus.emit('catalog:refresh');
      } finally {
        buttons.forEach(b => { b.disabled = false; b.removeAttribute('aria-busy'); });
        scanning = false;
        el?.isConnected && el.focus?.({ preventScroll: true });
      }
    },
  });
}

export function startShell(win, pages) {
  const doc = win.document;
  const bus = createBus();
  const store = createStore({ data: null });
  let unmount = null;
  const router = createRouter({
    win,
    fallback: 'dashboard',
    onEnter(page, prev) {
      if (typeof unmount === 'function') {
        try { unmount(); } catch (error) { console.error('[shell] 卸载页面出错', error); }
      }
      unmount = null;
      applyChrome(page, doc);
      setScope(page.id);
      doc.body.classList.remove('drawer-open');
      try {
        unmount = page.mount(doc.getElementById(`panel-${page.id}`), { bus, store, router });
      } catch (error) {
        console.error(`[shell] 进入「${page.title}」出错`, error);
      }
      bus.emit('page:change', { id: page.id, prev });
    },
  });
  pages.forEach(page => {
    router.register(page);
    if (page.actions) defineActions(page.id, page.actions);
    if (page.keys) registerKeys(page.id, page.keys);
  });
  bus.on('data', data => store.set({ data }));
  bindEvents(doc);
  bindKeys(doc);
  defineAppActions(win, router, bus);
  doc.addEventListener('keydown', event => { if (event.key === 'Escape') doc.body.classList.remove('drawer-open'); });
  doc.addEventListener('click', event => { if (event.target.closest('.sidebar-nav a') && win.matchMedia('(max-width:860px)').matches) doc.body.classList.remove('drawer-open'); });
  get('/api/status').then(res => { const foot = doc.getElementById('sidebar-foot'); if (foot && res.ok && res.data?.version) foot.textContent = `${res.data.version} · 本地服务`; });
  // 一级入口记住分组里上次停留的页面（href 同步更新，新标签页打开也去那里）
  const lastInGroup = new Map();
  bus.on('page:change', ({ id }) => {
    const group = groupOf(id, doc);
    if (!group) return;
    lastInGroup.set(group, id);
    doc.querySelectorAll(`a[data-group="${group}"]`).forEach(link => link.setAttribute('href', `#/${id}`));
  });
  // 导航是 <a href="#/页面">：普通点击同步切页（旧代码与冒烟测试都假定点击后立即切换）；带修饰键时交给浏览器
  doc.addEventListener('click', event => {
    const link = event.target.closest?.('a.tab[data-tab], a[data-group]');
    if (!link || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    const group = link.dataset.group;
    const first = group && doc.querySelector(`.subnav-group[data-group="${group}"] .tab[data-tab]`)?.dataset.tab;
    router.go(link.dataset.tab || lastInGroup.get(group) || first || 'dashboard');
  });
  syncCollapsedTooltips(doc);
  new win.MutationObserver(() => syncCollapsedTooltips(doc))
    .observe(doc.documentElement, { attributes: true, attributeFilter: ['data-sidebar'] });
  win.__omrs = Object.freeze({ bus, store, router, emit: (type, payload) => bus.emit(type, payload) });
  return { bus, store, router };
}
