/**
 * PWA 客户端：安全上下文里注册 /sw.js，记住浏览器给的安装提示，供设置页「安装为应用」调用。
 * HTTP 局域网访问不注册 SW，也没有安装能力；页面其余行为不受影响。
 */
let deferred = null;
const listeners = new Set();
const notify = () => listeners.forEach(fn => { try { fn(); } catch (error) { console.error('[pwa] 监听出错', error); } });

export function initPwa(win = globalThis) {
  if (!win.isSecureContext || !win.navigator || !('serviceWorker' in win.navigator)) return false;
  win.navigator.serviceWorker.register('/sw.js').catch(error => console.warn('[pwa] SW 注册失败', error));
  win.addEventListener('beforeinstallprompt', event => { deferred = event; notify(); });
  win.addEventListener('appinstalled', () => { deferred = null; notify(); });
  return true;
}

export function installState(win = globalThis) {
  const standalone = win.matchMedia?.('(display-mode: standalone)')?.matches || win.navigator?.standalone === true;
  if (standalone) return { can: false, reason: '已经在应用窗口里运行。' };
  if (!win.isSecureContext) return { can: false, reason: '需要通过 HTTPS（或本机 localhost）打开 OMRS 才能安装。' };
  if (deferred) return { can: true, reason: '安装后有独立窗口和桌面图标，手机还能从相册直接分享图片到 AI 录入。' };
  return { can: false, reason: '浏览器暂未给出安装入口：可能已经安装过，或需从 Chrome 菜单选择「安装应用 / 添加到主屏幕」。' };
}

export async function promptInstall() {
  if (!deferred) return 'unavailable';
  const event = deferred;
  deferred = null;
  try {
    await event.prompt();
    const choice = await event.userChoice;
    return choice?.outcome || 'dismissed';
  } catch { return 'dismissed'; }
  finally { notify(); }
}

export function onInstallChange(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}
