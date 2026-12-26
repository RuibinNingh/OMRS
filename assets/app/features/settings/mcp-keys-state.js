/** MCP 密钥元数据投影；到期状态与日期均以设备当前时间为准。 */
import { formatDate } from '../../core/format.js';

export function keyStatus(key, now = Date.now()) {
  if (key.revoked_at) return 'revoked';
  const expiry = key.expires_at ? Date.parse(key.expires_at) : NaN;
  return Number.isFinite(expiry) && expiry <= now ? 'expired' : 'active';
}

/** 上限输入框的取值：留空表示默认；返回 { value } 或 { error }。 */
export function limitValue(text, [low, high], label) {
  const raw = String(text ?? '').trim();
  if (!raw) return { value: null };
  const number = Number(raw);
  return Number.isInteger(number) && number >= low && number <= high
    ? { value: number } : { error: `${label}须为 ${low} 到 ${high} 的整数，留空使用默认值。` };
}

export function limitSummary(key, defaults) {
  const custom = key.requests_per_minute != null || key.max_concurrent != null;
  return `每分钟 ${key.requests_per_minute ?? defaults.requests_per_minute} 次，同时 ${key.max_concurrent ?? defaults.max_concurrent} 个${custom ? '（自定义）' : '（默认）'}`;
}

export function splitKeys(keys, now = Date.now()) {
  const active = [], inactive = [];
  for (const key of keys) (keyStatus(key, now) === 'active' ? active : inactive).push(key);
  return { active, inactive };
}

export function keyTime(value, compact = false, now = Date.now()) {
  const date = formatDate(value, 'datetime');
  if (date === '—' || !compact) return date;
  return formatDate(value) === formatDate(now) ? `今天 ${formatDate(value, 'time')}` : date;
}
