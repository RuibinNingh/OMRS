/** 分享目标只接收本站 SW 暂存的一批图片，成功附图后释放缓存。 */
export async function receiveShare(attach, notice) {
  const id = new URLSearchParams(location.hash.split('?')[1]).get('shared');
  if (!id) return;
  try {
    if (id === 'empty' || id === 'unavailable' || !/^[a-z0-9]{8,24}$/.test(id)) throw new Error();
    const cache = await caches.open('omrs-share');
    const keys = (await cache.keys()).filter(key => new URL(key.url).pathname.startsWith(`/__share/${id}/`));
    const files = await Promise.all(keys.map(async key => {
      const res = await cache.match(key);
      if (Date.now() - Number(res.headers.get('X-Shared-At')) > 86400000) throw new Error();
      const blob = await res.blob();
      return new File([blob], decodeURIComponent(res.headers.get('X-Name')), { type: blob.type });
    }));
    if (!files.length) throw new Error();
    if (await attach(files)) await Promise.all(keys.map(key => cache.delete(key)));
    else notice.textContent = '分享图片未全部附上，请检查设置和附件后补选。';
  } catch { notice.textContent = '未收到可用的分享图片，请重新选图。'; }
}
