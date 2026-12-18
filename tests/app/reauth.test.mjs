import test from 'node:test';
import assert from 'node:assert/strict';
import { request, post, fetchWithReauth, setReauthHandler } from '../../assets/app/core/api.js';
import { rememberPolicyError } from '../../assets/app/features/settings/state.js';
import { ago } from '../../assets/app/features/settings/devices-view.js';
import { installState } from '../../assets/app/core/pwa.js';

const reply = (status, payload) => ({
  ok: status >= 200 && status < 300, status,
  headers: { get: () => 'application/json' },
  json: async () => payload, text: async () => JSON.stringify(payload),
});
const STALE = { status: 'error', error: 'reauth_required', msg: '距上次输入 PIN 已超过 12 小时' };

test('api：reauth_required 弹一次框，验证后用原参数重放；并发请求共用一次验证', async () => {
  let asked = 0;
  const verified = new Set();
  setReauthHandler(async () => { asked += 1; await new Promise(r => setTimeout(r, 10)); verified.add('ok'); return true; });
  const bodies = [];
  const fetchImpl = async (_path, init) => { bodies.push(init.body); return verified.size ? reply(200, { done: true }) : reply(403, STALE); };
  const [a, b] = await Promise.all([post('/api/backup/import', { restore_id: 'r1' }, { fetchImpl }), post('/api/mcp/keys', { name: 'k' }, { fetchImpl })]);
  assert.equal(asked, 1);
  assert.deepEqual([a.ok, b.ok], [true, true]);
  assert.deepEqual(bodies.slice(2).sort(), ['{"name":"k"}', '{"restore_id":"r1"}']);
  setReauthHandler(null);
});

test('api：取消验证报「已取消」；reauth:false 不弹框；其他 403 原样返回', async () => {
  setReauthHandler(async () => false);
  const cancelled = await request('/api/backup/export', { method: 'POST', body: {}, fetchImpl: async () => reply(403, STALE) });
  assert.equal(cancelled.error.code, 'reauth_cancelled');
  assert.match(cancelled.error.message, /已取消/);
  let asked = false;
  setReauthHandler(async () => { asked = true; return true; });
  const raw = await request('/api/auth/reauth', { method: 'POST', body: { pin: '1' }, reauth: false, fetchImpl: async () => reply(403, STALE) });
  assert.equal(raw.error.code, 'reauth_required');
  const other = await request('/api/x', { fetchImpl: async () => reply(403, { error: 'mcp_boundary', msg: 'no' }) });
  assert.equal(other.error.code, 'mcp_boundary');
  assert.equal(asked, false);
  setReauthHandler(null);
});

test('fetchWithReauth：下载类请求验证后重放，取消时返回 403 JSON', async () => {
  let calls = 0;
  const fetchImpl = async () => { calls += 1; return calls === 1 ? new Response(JSON.stringify(STALE), { status: 403, headers: { 'Content-Type': 'application/json' } }) : new Response('zip', { status: 200 }); };
  setReauthHandler(async () => true);
  const res = await fetchWithReauth('/api/source/export', {}, fetchImpl);
  assert.equal(res.status, 200);
  assert.equal(await res.text(), 'zip');
  calls = 0;
  setReauthHandler(async () => false);
  const denied = await fetchWithReauth('/api/source/export', {}, fetchImpl);
  assert.equal(denied.status, 403);
  assert.equal((await denied.json()).error, 'reauth_cancelled');
  setReauthHandler(null);
});

test('设置：长期登录时长与服务端同口径校验', () => {
  assert.equal(rememberPolicyError(30, 90), '');
  assert.match(rememberPolicyError(6, 90), /7 到 90/);
  assert.match(rememberPolicyError(30, 400), /30 到 365/);
  assert.match(rememberPolicyError(60, 30), /不能超过/);
  assert.match(rememberPolicyError(7.5, 90), /整数/);
});

test('设备列表：最近活动相对时间', () => {
  const now = 1_800_000_000_000;
  assert.equal(ago(now / 1000 - 30, now), '刚刚');
  assert.equal(ago(now / 1000 - 600, now), '10 分钟前');
  assert.equal(ago(now / 1000 - 7200, now), '2 小时前');
  assert.equal(ago(now / 1000 - 3 * 86400, now), '3 天前');
});

test('PWA：安装状态按运行方式与安全上下文说明原因', () => {
  const win = (secure, standalone) => ({ isSecureContext: secure, navigator: {}, matchMedia: () => ({ matches: standalone }) });
  assert.match(installState(win(true, true)).reason, /已经在应用窗口/);
  assert.match(installState(win(false, false)).reason, /HTTPS/);
  const pending = installState(win(true, false));
  assert.equal(pending.can, false);
  assert.match(pending.reason, /安装应用/);
});
