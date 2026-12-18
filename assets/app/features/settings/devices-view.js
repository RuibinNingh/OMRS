/** 已登录设备列表：当前设备置顶，长期会话带「记住」标记。时间按设备本地时区显示。 */
import { html, each } from '../../core/html.js';
import { formatDate } from '../../core/format.js';
import { icon } from '../../ui/icon.js';

export function ago(seconds, now = Date.now()) {
  const diff = Math.max(0, Math.round(now / 1000 - Number(seconds)));
  if (!Number.isFinite(diff)) return '—';
  if (diff < 90) return '刚刚';
  if (diff < 3600) return `${Math.round(diff / 60)} 分钟前`;
  if (diff < 86400) return `${Math.round(diff / 3600)} 小时前`;
  return `${Math.round(diff / 86400)} 天前`;
}

const at = seconds => formatDate(Number(seconds) * 1000, 'datetime');

const row = (item, now) => html`<li class="st-device${item.current ? ' is-current' : ''}" data-key="${item.id}">
  <span class="st-device-icon" aria-hidden="true">${icon(/Android|iPhone|iPad/.test(item.device_name) ? 'phone' : 'monitor')}</span>
  <div class="st-device-main">
    <div class="st-device-name"><strong>${item.device_name}</strong>${item.current ? html`<span class="ui-badge ui-badge--accent">当前设备</span>` : ''}${item.remembered ? html`<span class="ui-badge">已记住</span>` : html`<span class="ui-badge ui-badge--neutral">临时登录</span>`}</div>
    <div class="st-device-meta">
      <span>最近活动 ${ago(item.last_activity, now)}</span>
      <span>登录于 ${at(item.issued)}</span>
      ${item.last_ip ? html`<span>IP ${item.last_ip}</span>` : ''}
      <span>有效至 ${at(item.expires_at)}</span>
    </div>
  </div>
  <div class="st-device-actions">
    <button class="ui-btn ui-btn--ghost ui-btn--sm" type="button" data-action="settings.deviceRename" data-arg="${item.id}">改名</button>
    <button class="ui-btn ui-btn--ghost ui-btn--sm st-device-revoke" type="button" data-action="settings.deviceRevoke" data-arg="${item.id}">${item.current ? '退出本机' : '退出'}</button>
  </div>
</li>`;

export const devicesListView = (devices, now = Date.now()) => devices.length
  ? html`<ul class="st-devices">${each(devices, item => item.id, item => row(item, now))}</ul>`
  : html`<p class="hint st-devices-empty">目前没有通过 PIN 登录的设备。本机直连和免 PIN 网段内的访问不需要登录，不会出现在这里。</p>`;
