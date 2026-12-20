import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { lazyPage } from '../../assets/app/core/lazy-page.js';
import { dispatchAction } from '../../assets/app/core/events.js';
import { uploadImage } from '../../assets/app/core/uploads.js';

test('按需加载只挂载当前页面，首次进入共用下载，再次打开同步挂载并保留动作', async () => {
  let load, loads = 0, actions = 0, mounted = 0;
  const page = lazyPage('example', '示例', () => {
    loads++;
    return new Promise(resolve => { load = resolve; });
  });
  const root = { append() {}, ownerDocument: { createElement: () => ({ setAttribute() {}, remove() {} }) } };
  const leave = page.mount(root);
  leave();
  const leaveAgain = page.mount(root);
  load({ page: { id: 'example', title: '示例', actions: { run() { actions++; } },
    mount() { mounted++; return () => { mounted--; }; } } });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(mounted, 1);
  assert.equal(loads, 1);
  dispatchAction('example.run');
  assert.equal(actions, 1);
  leaveAgain();
  assert.equal(mounted, 0);
  const dispose = page.mount(root);
  assert.equal(mounted, 1);
  dispose();
});

test('同图并发只传一次，复用先问服务器，失效补传，同名等长不同内容和不同用途不混用', async () => {
  const starts = [], chunks = [];
  let digest, allow = true;
  const send = async (url, body) => {
    if (url.endsWith('/start')) {
      starts.push(body);
      if (allow && body.reuse_ref) return { ok: true, data: { reused: true, upload_ref: body.reuse_ref, bytes: 3, sha256: body.sha256 } };
      return { ok: true, data: { upload_id: 'u' + starts.length, chunk_bytes: 100 } };
    }
    if (url.includes('/chunk')) {
      chunks.push(await body.text());
      digest = createHash('sha256').update(chunks.at(-1)).digest('hex');
      return { ok: true };
    }
    return { ok: true, data: { upload_ref: body.upload_id, bytes: 3, sha256: digest } };
  };
  const file = new Blob(['abc']);
  const stage = (image, purpose = 'create') => uploadImage(image, { send, purpose });
  const [first, second] = await Promise.all([stage(file), stage(file)]);
  assert.deepEqual(first, second);
  assert.equal(starts.length, 1);
  assert.deepEqual(await stage(file), first);
  assert.equal(starts[1].reuse_ref, first.upload_ref);
  if (globalThis.crypto?.subtle) assert.deepEqual(await stage(new Blob(['abc'])), first);
  await stage(new Blob(['def']));
  assert.equal(starts.at(-1).reuse_ref, undefined);
  await stage(file, 'assistant');
  assert.equal(starts.at(-1).reuse_ref, undefined);
  allow = false;
  assert.notDeepEqual(await stage(file), first);
  assert.equal(starts.at(-1).reuse_ref, first.upload_ref);
  assert.deepEqual(chunks, ['abc', 'def', 'abc', 'abc']);
});
