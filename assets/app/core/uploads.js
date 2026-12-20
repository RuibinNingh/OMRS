/** 有界附件上传：原始字节分块发送，领域请求仅携带暂存引用。 */
import { post } from './api.js';

const need = result => { if (!result.ok) throw new Error(result.error?.message || '图片上传失败'); return result.data; };
export function dataUrlBlob(value) {
  const match = /^data:([^;,]+);base64,([\s\S]*)$/.exec(String(value || ''));
  if (!match) throw new Error('图片内容格式无效');
  const raw = atob(match[2]);
  const bytes = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i += 1) bytes[i] = raw.charCodeAt(i);
  return new Blob([bytes], { type: match[1] });
}

// 每个发送端只保留少量回执。文件对象用弱引用，重新选图时按摘要匹配，不保存图片副本。
const cachesBySender = new WeakMap();
function cacheFor(send) {
  if (!cachesBySender.has(send)) cachesBySender.set(send, {
    files: new WeakMap(), receipts: new Map(), pending: new WeakMap(),
  });
  return cachesBySender.get(send);
}

async function findReceipt(cache, blob, key) {
  let digest = cache.files.get(blob);
  if (!digest && blob.size <= 16 * 1024 * 1024 && globalThis.crypto?.subtle
      && [...cache.receipts.values()].some(entry => entry.key === key)) {
    try {
      const bytes = await crypto.subtle.digest('SHA-256', await blob.arrayBuffer());
      digest = Array.from(new Uint8Array(bytes), byte => byte.toString(16).padStart(2, '0')).join('');
    } catch { /* 无法在本地核对时，仍可发送原件。 */ }
  }
  return digest && cache.receipts.get(key + digest);
}

export async function uploadImage(value, { purpose = 'image', filename, signal, send = post } = {}) {
  if (value?.upload_ref) return value;
  const blob = typeof value === 'string' ? dataUrlBlob(value) : value;
  if (!(blob instanceof Blob) || !blob.size) throw new Error('图片内容为空');
  const name = filename || blob.name || `image.${({ 'image/jpeg': 'jpg', 'image/gif': 'gif', 'image/webp': 'webp' })[blob.type] || 'png'}`;
  const key = JSON.stringify([purpose, name, blob.type, blob.size]);
  const cache = purpose === 'backup' ? null : cacheFor(send);
  const metadata = { filename: name, mime: blob.type, total_bytes: blob.size, purpose };
  // 带取消信号的调用保持独立，避免一个消费者取消另一方的上传。
  if (!cache || signal) return transfer(blob, metadata, send, signal, cache, key);
  const pending = cache.pending.get(blob);
  if (pending?.key === key) return pending.task;
  const task = transfer(blob, metadata, send, signal, cache, key).finally(() => {
    if (cache.pending.get(blob)?.task === task) cache.pending.delete(blob);
  });
  cache.pending.set(blob, { key, task });
  return task;
}

async function transfer(blob, metadata, send, signal, cache, key) {
  const opts = { timeout: 600000, signal };
  const previous = cache && await findReceipt(cache, blob, key);
  if (previous) Object.assign(metadata, { reuse_ref: previous.ref, sha256: previous.digest });
  const started = need(await send('/api/uploads/start', metadata, opts));
  if (started.reused && (!previous || started.upload_ref !== previous.ref || started.sha256 !== previous.digest)) {
    throw new Error('服务器返回了不匹配的上传引用');
  }
  const done = started.reused ? started : await sendChunks(blob, started, send, opts);
  if (!done.upload_ref || Number(done.bytes) !== blob.size) throw new Error('服务器返回的图片大小不一致');
  if (cache && done.sha256) {
    cache.files.set(blob, done.sha256);
    cache.receipts.delete(key + done.sha256);
    cache.receipts.set(key + done.sha256, { key, digest: done.sha256, ref: done.upload_ref });
    if (cache.receipts.size > 32) cache.receipts.delete(cache.receipts.keys().next().value);
  }
  return { upload_ref: done.upload_ref, ...(done.svg ? { svg: done.svg } : {}) };
}

async function sendChunks(blob, started, send, opts) {
  const chunkBytes = Math.min(16 * 1024 * 1024, Number(started.chunk_bytes));
  if (!started.upload_id || !Number.isInteger(chunkBytes) || chunkBytes < 1) throw new Error('服务器返回了无效的上传参数');
  for (let offset = 0, index = 0; offset < blob.size; offset += chunkBytes, index += 1) {
    const chunk = blob.slice(offset, Math.min(blob.size, offset + chunkBytes));
    let result;
    for (let attempt = 0; attempt < 3; attempt += 1) {
      result = await send(`/api/uploads/chunk?upload_id=${encodeURIComponent(started.upload_id)}&index=${index}`, chunk,
        { ...opts, headers: { 'Content-Type': 'application/octet-stream' } });
      if (result.ok || opts.signal?.aborted || ![0, 408, 503].includes(result.status)) break;
    }
    need(result);
  }
  return need(await send('/api/uploads/complete', { upload_id: started.upload_id }, opts));
}

/** 旧小图内联兼容；超过 1MiB 的 base64 自动转引用，避免大 JSON 与重复编码。 */
export async function imageValue(value, purpose = 'image', options = {}) {
  if (typeof value === 'string' && value.length < 1024 * 1024) return value;
  return uploadImage(value, { ...options, purpose });
}

export async function uploadFiles(files, purpose, path, { send = post, ...options } = {}) {
  try {
    const images = [];
    for (const file of files || []) images.push({ ...(await uploadImage(file, { ...options, purpose, filename: file.name, send })), filename: file.name || 'image.png' });
    return await send(path, { images }, { timeout: 600000, signal: options.signal });
  } catch (error) {
    return { ok: false, status: 0, data: null, error: { message: error.message || '图片上传失败' } };
  }
}
