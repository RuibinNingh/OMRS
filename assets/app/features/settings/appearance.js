/** 外观与显示：偏好只保存在当前浏览器；「安装为应用」调用浏览器的安装提示。 */
import { ledgerTimeZone } from '../../domain/history.js';
import { readEntryQuality, writeEntryQuality } from '../../core/entry-quality.js';
import { installState, onInstallChange, promptInstall } from '../../core/pwa.js';

const put = (key, value) => { try { localStorage.setItem(key, value); } catch { /* 本次设置仍可生效。 */ } };

export function createAppearance(root, bus) {
  const syncInstall = () => {
    const state = installState();
    const button = root.querySelector('#st-install-app');
    const hint = root.querySelector('#st-install-hint');
    if (button) button.disabled = !state.can;
    if (hint) hint.textContent = state.reason;
  };
  const stopInstall = onInstallChange(syncInstall);
  const sync = () => {
    syncInstall();
    const html = document.documentElement;
    root.querySelectorAll('#st-theme-switch .theme-opt').forEach(button =>
      button.classList.toggle('active', button.dataset.theme === (html.dataset.theme || 'light')));
    root.querySelectorAll('#st-density-switch .theme-opt').forEach(button =>
      button.classList.toggle('active', button.dataset.density === (html.dataset.density || 'compact')));
    const invert = root.querySelector('#st-invert-img');
    if (invert) invert.checked = html.dataset.invertImg === '1';
    const zone = root.querySelector('#st-ledger-time-zone');
    if (zone) zone.value = ledgerTimeZone();
    const quality = root.querySelector('#st-entry-quality');
    if (quality) quality.value = readEntryQuality();
  };
  return {
    sync,
    async install() {
      const outcome = await promptInstall();
      syncInstall();
      const hint = root.querySelector('#st-install-hint');
      if (hint && outcome === 'accepted') hint.textContent = '已安装：之后可以从桌面或主屏幕图标直接打开 OMRS。';
    },
    dispose: stopInstall,
    entryQuality(value) { writeEntryQuality(value); sync(); },
    theme(mode) { const value = mode === 'dark' ? 'dark' : 'light'; put('omrs-theme', value); document.documentElement.dataset.theme = value; sync(); },
    density(mode) { const value = mode === 'comfortable' ? 'comfortable' : 'compact'; put('omrs-density', value); document.documentElement.dataset.density = value; sync(); },
    invert(on) { const value = on ? '1' : '0'; put('omrs-invert-img', value); document.documentElement.dataset.invertImg = value; sync(); },
    timeZone(zone) { put('omrs-ledger-time-zone', zone || 'local'); sync(); bus.emit('ledger:tz'); },
  };
}
