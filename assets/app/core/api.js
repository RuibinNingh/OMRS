/**
 * fetch 封装：request(path, options) → Promise<{ ok, status, data, error }>，永不抛出，调用方按 ok 分支。
 * options：method、body（对象按 JSON 发；字符串 / FormData / Blob 原样）、headers、signal、timeout（毫秒，默认 30000）、
 * redirectOn401（默认 true：远端未登录时跳到登录页，与旧 core.js 的 api() 一致）、fetchImpl（测试替身）。
 * error = { status, code, message }：服务端 JSON 的 msg / error 优先；网络失败 code 为 'network'，超时或取消为 'timeout'。
 * 403 reauth_required：交给 setReauthHandler 注册的 PIN 对话框，验证通过后用原参数重放一次；取消时 code 为 'reauth_cancelled'。
 * options.reauth === false 关闭这层处理（验证接口自身用）。
 */
const isRaw = body => typeof body === 'string'
  || (typeof FormData !== 'undefined' && body instanceof FormData)
  || (typeof Blob !== 'undefined' && body instanceof Blob);

let reauthHandler = null;
let pendingReauth = null;
const CANCELLED = '已取消：需要重新输入 PIN 才能继续';

/** 注册「重新输入 PIN」处理器：() => Promise<boolean>，true 表示已验证、可以重放原请求。 */
export function setReauthHandler(fn) { reauthHandler = typeof fn === 'function' ? fn : null; }

/** 并发的多个敏感请求只弹一次框，共享同一个验证结果。 */
function askReauth() {
  if (!reauthHandler) return Promise.resolve(false);
  pendingReauth ||= Promise.resolve().then(reauthHandler).then(Boolean, () => false)
    .finally(() => { pendingReauth = null; });
  return pendingReauth;
}

export async function request(path, options = {}) {
  const result = await send(path, options);
  if (result.error?.code !== 'reauth_required' || options.reauth === false) return result;
  if (await askReauth()) return send(path, options);
  return { ...result, error: { status: result.status, code: 'reauth_cancelled', message: CANCELLED } };
}

/** 需要原始 Response 的下载类请求；reauth_required 时同样验证后重放一次，取消时返回 403 JSON。 */
export async function fetchWithReauth(path, init = {}, fetchImpl = globalThis.fetch) {
  const once = () => fetchImpl(path, { credentials: 'same-origin', ...init });
  const res = await once();
  if (res.status !== 403) return res;
  const data = await res.clone().json().catch(() => null);
  if (data?.error !== 'reauth_required') return res;
  if (await askReauth()) return once();
  return new Response(JSON.stringify({ status: 'error', error: 'reauth_cancelled', msg: CANCELLED }),
    { status: 403, headers: { 'Content-Type': 'application/json' } });
}

async function send(path, options = {}) {
  const { method = 'GET', body, headers = {}, signal, timeout = 30000, redirectOn401 = true, fetchImpl = globalThis.fetch } = options;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  const abort = () => controller.abort();
  if (signal?.aborted) abort();
  else signal?.addEventListener('abort', abort, { once: true });
  const init = { method, headers: { ...headers }, signal: controller.signal, credentials: 'same-origin' };
  if (body !== undefined) {
    if (isRaw(body)) init.body = body;
    else { init.body = JSON.stringify(body); init.headers['Content-Type'] = 'application/json'; }
  }
  try {
    const res = await fetchImpl(path, init);
    const type = (res.headers && res.headers.get('content-type')) || '';
    const data = type.includes('application/json') ? await res.json().catch(() => null) : await res.text();
    if (res.status === 401 && redirectOn401 && typeof location !== 'undefined') {
      location.assign(`/login?next=${encodeURIComponent(location.pathname + location.search + (location.hash || ''))}`);
    }
    if (!res.ok) {
      const message = (data && typeof data === 'object' && (data.msg || data.error)) || `HTTP ${res.status}`;
      const code = (data && typeof data === 'object' && typeof data.error === 'string' && /^[\w.-]+$/.test(data.error)) ? data.error : `http_${res.status}`;
      return { ok: false, status: res.status, data, error: { status: res.status, code, message } };
    }
    return { ok: true, status: res.status, data, error: null };
  } catch (err) {
    const aborted = err && err.name === 'AbortError';
    return { ok: false, status: 0, data: null, error: { status: 0, code: aborted ? 'timeout' : 'network', message: aborted ? '请求超时或已取消' : '网络连接失败' } };
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener('abort', abort);
  }
}

export const get = (path, options = {}) => request(path, { ...options, method: 'GET' });
export const post = (path, body, options = {}) => request(path, { ...options, method: 'POST', body });
