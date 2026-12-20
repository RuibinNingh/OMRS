/** 地址、标题和面板同步切换。首次进入才加载实现，离页后迟到的模块不能挂载。 */
import { defineActions } from './events.js';
import { registerKeys } from './keys.js';

export function lazyPage(id, title, load, workbench = false) {
  let page, pending;
  const resolve = () => {
    pending ||= load().then(module => {
      const next = module.page;
      if (next.id !== id || next.title !== title || !!next.workbench !== workbench) {
        throw new Error(`页面登记与实现不一致：${id}`);
      }
      if (next.actions) defineActions(id, next.actions);
      if (next.keys) registerKeys(id, next.keys);
      page = next;
      return page;
    }).finally(() => { pending = null; });
    return pending;
  };

  return { id, title, workbench, mount(root, ctx) {
    if (page) return page.mount(root, ctx);
    let active = true, unmount;
    const status = root.ownerDocument.createElement('p');
    status.setAttribute('role', 'status');
    status.textContent = `正在加载${title}…`;
    root.append(status);
    resolve().then(loaded => {
      if (!active) return;
      status.remove();
      unmount = loaded.mount(root, ctx);
    }).catch(error => {
      if (!active) return;
      console.error(`[shell] 加载「${title}」失败`, error);
      status.textContent = `${title}加载失败，请检查网络后刷新页面。`;
      const reload = root.ownerDocument.createElement('button');
      reload.className = 'ui-btn';
      reload.textContent = '刷新页面';
      reload.onclick = () => root.ownerDocument.defaultView.location.reload();
      status.append(reload);
      root.append(status);
    });
    return () => { active = false; status.remove(); unmount?.(); };
  } };
}
