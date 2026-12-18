/**
 * 手机外壳（≤760px）：底栏「今天 / 搜题 / AI / 拍照 / 更多」的高亮，以及「拍照」「更多」两个底部面板。
 * 底栏在 omrs_dashboard.html，样式在 styles/shell.css；AI 键走 assistant.dock（≤760px 时 AI 侧栏全屏）。
 * 「今天」回到今天分组上次停留的页面（shell.js 维护 a[data-group] 的 href）；「搜题」是题库。
 * 不适合手机的页面（展示板）在窄屏顶部提示「建议在电脑上使用」，仍可进入。
 * 动作：app.capture、app.more；app.drawer 在窄屏改开「更多」（助手整页的主导航键沿用它）。
 */
import { html, each } from './core/html.js';
import { toElement } from './core/dom.js';
import { defineActions } from './core/events.js';
import { icon } from './ui/icon.js';
import { openDrawer } from './ui/drawer.js';

const DESKTOP_FIRST = { board: '展示板编辑需要较大屏幕和鼠标拖放' };
const CAPTURE = [
  { go: '/m', icon: 'inbox', label: '拍照上传到收件箱', hint: '拍照或选图，先进收件箱，稍后整理成题' },
  { go: 'zuoyebang', icon: 'search', label: '作业帮拍题搜索', hint: '拍题即搜，选中结果加入错题本' },
  { go: 'create', icon: 'plus', label: '完整录入题目', hint: '粘贴、裁剪、AI 识别后逐卡确认' },
];

/** 切页时调用：底栏高亮与「建议在电脑上使用」提示。 */
export function syncMobileChrome(page, group, doc = document) {
  const which = page.id === 'questions' ? 'search' : group === 'today' ? 'today' : group === 'capture' ? 'capture' : 'more';
  doc.querySelectorAll('.bottom-nav [data-bottom]').forEach(item => {
    const on = item.dataset.bottom === which;
    item.classList.toggle('active', on);
    if (on && item.tagName === 'A') item.setAttribute('aria-current', 'page');
    else item.removeAttribute('aria-current');
  });
  const hint = doc.getElementById('mobile-hint');
  if (hint) {
    hint.hidden = !DESKTOP_FIRST[page.id];
    hint.querySelector('[data-hint-text]').textContent = DESKTOP_FIRST[page.id] ? `建议在电脑上使用：${DESKTOP_FIRST[page.id]}，手机上可以查看。` : '';
  }
}

/** 「更多」面板的分组与页面：读顶栏二级导航，保证与桌面导航一致。 */
function moreGroups(doc) {
  return [...doc.querySelectorAll('.subnav-group[data-group]')].map(group => ({
    id: group.dataset.group, label: group.dataset.label || '',
    pages: [...group.querySelectorAll('.tab[data-tab]')].map(tab => ({ id: tab.dataset.tab, title: tab.textContent.trim() })),
  }));
}

function sheet({ title, body, onPick, win }) {
  const content = toElement(body);
  const drawer = openDrawer({ title, content, side: 'right' });
  content.addEventListener('click', event => {
    const target = event.target.closest?.('[data-go]');
    if (!target) return;
    event.preventDefault();
    drawer.close(true);
    win.setTimeout(() => onPick(target.dataset.go), 0);
  });
  return drawer;
}

export function installMobileNav({ router, doc = document, win = window }) {
  const go = target => (target.startsWith('/') ? win.location.assign(target) : router.go(target));
  const more = () => sheet({ title: '更多', win, onPick: go, body: html`<div class="more-sheet">
    ${each(moreGroups(doc), group => group.id, group => html`<section class="more-sheet__group" data-key="${group.id}"><h3 class="more-sheet__title">${group.label}</h3>
      <div class="more-sheet__links">${each(group.pages, p => p.id, p => html`<a class="${`more-sheet__link${router.current() === p.id ? ' is-current' : ''}`}" data-key="${p.id}" data-go="${p.id}" href="#/${p.id}">${p.title}</a>`)}</div></section>`)}
    <section class="more-sheet__group ai-only" data-key="ai"><h3 class="more-sheet__title">AI</h3><div class="more-sheet__links"><a class="more-sheet__link" data-go="assistant" href="#/assistant">${icon('sparkle')}AI 助手（整页）</a></div></section>
  </div>` });
  const capture = () => sheet({ title: '拍照录题', win, onPick: go, body: html`<div class="capture-sheet">
    ${each(CAPTURE, option => option.go, option => html`<a class="capture-sheet__opt" data-key="${option.go}" data-go="${option.go}" href="${option.go.startsWith('/') ? option.go : `#/${option.go}`}">
      <span class="capture-sheet__ico" aria-hidden="true">${icon(option.icon)}</span><span class="capture-sheet__text"><strong>${option.label}</strong><small>${option.hint}</small></span></a>`)}
  </div>` });
  const narrow = () => win.matchMedia('(max-width: 760px)').matches;
  defineActions('app', {
    more: () => more(),
    capture: () => capture(),
    drawer: () => (narrow() ? more() : doc.body.classList.toggle('drawer-open')),
  });
  return { more, capture };
}
