/** 访问与安全 · 已登录设备：列表、改名、退出单个设备、退出其他所有设备。 */
import { get, post } from '../../core/api.js';
import { morph } from '../../core/dom.js';
import { confirm, prompt } from '../../ui/dialog.js';
import { devicesListView } from './devices-view.js';

export function createDevices(root) {
  let alive = true;
  let seq = 0;
  let devices = [];
  const el = id => root.querySelector(`#${id}`);
  const note = (text, tone = '') => {
    const target = el('st-devices-status');
    if (target) { target.textContent = text; target.dataset.tone = tone; }
  };
  const render = () => {
    const host = el('st-devices-list');
    if (host) morph(host, devicesListView(devices, Date.now()));
    const others = el('st-devices-others');
    if (others) others.disabled = !devices.some(item => !item.current);
  };

  async function load() {
    const mine = ++seq;
    const result = await get('/api/auth/devices');
    if (!alive || mine !== seq) return result;
    if (!result.ok) { note(`无法读取设备：${result.error?.message || '未知错误'}`, 'danger'); return result; }
    devices = Array.isArray(result.data?.devices) ? result.data.devices : [];
    render();
    return result;
  }

  const find = id => devices.find(item => item.id === id);

  async function rename(id) {
    const item = find(id);
    if (!item) return;
    const name = await prompt('给这台设备起个名字', item.device_name, { okText: '保存', maxLength: 40, placeholder: '例如 书房电脑、我的手机' });
    if (!alive || name == null || !name || name === item.device_name) return;
    const result = await post('/api/auth/devices/rename', { id, name });
    if (!alive) return;
    if (!result.ok) { note(`改名失败：${result.error?.message || '未知错误'}`, 'danger'); return; }
    note('已改名。', 'success');
    await load();
  }

  async function revoke(id) {
    const item = find(id);
    if (!item) return;
    const hint = item.current ? '这台设备会立即退出，需要重新输入 PIN。' : '该设备下一次操作时会被要求重新输入 PIN，其他设备不受影响。';
    if (!await confirm(`退出「${item.device_name}」？`, { hint, okText: '退出该设备', danger: true }) || !alive) return;
    const result = await post('/api/auth/devices/revoke', { id });
    if (!alive) return;
    if (!result.ok) { note(`操作失败：${result.error?.message || '未知错误'}`, 'danger'); return; }
    if (result.data?.self_revoked) { location.assign('/login'); return; }
    note('该设备已退出。', 'success');
    await load();
  }

  async function revokeOthers() {
    const count = devices.filter(item => !item.current).length;
    if (!count) return;
    if (!await confirm(`退出其他 ${count} 台设备？`, {
      hint: '除当前这台以外，所有登录都会立即失效，包括记住的设备。', okText: '全部退出', danger: true,
    }) || !alive) return;
    const result = await post('/api/auth/devices/revoke', { others: true });
    if (!alive) return;
    if (!result.ok) { note(`操作失败：${result.error?.message || '未知错误'}`, 'danger'); return; }
    note(`已退出 ${result.data?.revoked ?? count} 台设备。`, 'success');
    await load();
  }

  return { load, rename, revoke, revokeOthers, dispose() { alive = false; seq += 1; } };
}
