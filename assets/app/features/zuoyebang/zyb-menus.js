/** 作业帮页的弹出菜单与抽屉：换图、手机「更多」、识别结果「更多」，以及搜索记录与渲染记录。 */
import { openMenu, closeMenu } from '../../ui/menu.js';
import { openDrawer } from '../../ui/drawer.js';
import { historyView, renderLogView, serviceShort } from './zyb-view.js';

export function createMenus(state, act) {
  let drawer = null;
  function closeDrawer() { const open = drawer; drawer = null; open?.close(); }
  function show(title, body) {
    closeDrawer();
    drawer = openDrawer({ title, body, onClose() { drawer = null; } });
  }
  const history = () => show('搜索与录入记录', historyView(state));
  /** 页头菜单：桌面「换图」只列取图方式；手机「更多」另含记录与服务。 */
  async function tools(anchor, kind) {
    if (kind === 'history') { history(); return; }
    const off = !!state.busy || !!state.job;
    const source = [
      { value: 'camera', label: '拍照', icon: 'camera', disabled: off },
      { value: 'upload', label: kind === 'more' ? '换一张图片' : '上传图片', icon: 'upload', disabled: off },
      { value: 'paste', label: kind === 'more' ? '从剪贴板粘贴' : '粘贴图片', icon: 'copy', hint: kind === 'more' ? '' : 'Ctrl / ⌘ + V', disabled: off },
    ];
    const items = kind === 'more' ? [...source, { divider: true },
      { value: 'history', label: '搜索与录入记录', icon: 'clock' },
      { value: 'service', label: '作业帮服务', icon: 'sliders', hint: serviceShort(state) }] : source;
    const value = await openMenu(anchor, items, { label: kind === 'more' ? '更多操作' : '换图' });
    if (value === 'camera') act.retake();
    else if (value === 'upload') act.pick();
    else if (value === 'paste') act.paste();
    else if (value === 'history') history();
    else if (value === 'service') act.service();
  }
  /** 识别结果「更多」：HTML 源码、放大、比例与渲染记录。 */
  async function more(anchor) {
    const record = state.render;
    if (!record) return;
    const code = role => state.showHtml && state.role === role;
    const value = await openMenu(anchor, [
      { value: 'html:question', label: code('question') ? '题目改回图片' : '查看题目 HTML', icon: 'file' },
      { value: 'html:answer', label: code('answer') ? '答案改回图片' : '查看答案 HTML', icon: 'file' },
      { value: 'expand', label: '放大查看', icon: 'external', disabled: !record.images?.question?.url && !record.images?.answer?.url },
      { value: 'zoom', label: state.zoom === 'actual' ? '适应宽度' : '原始尺寸 100%', icon: 'search' },
      { divider: true },
      { value: 'log', label: '渲染记录与来源', icon: 'info' },
    ], { label: '识别结果操作' });
    if (typeof value !== 'string') return;
    if (value.startsWith('html:')) act.html(value.slice(5));
    else if (value === 'expand') act.expand(state.role);
    else if (value === 'zoom') act.zoom(state.zoom === 'actual' ? 'fit' : 'actual');
    else if (value === 'log') show('渲染记录与来源', renderLogView(state));
  }
  return { tools, more, closeDrawer, dispose() { closeMenu(); closeDrawer(); } };
}
