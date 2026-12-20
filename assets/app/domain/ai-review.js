/** 审核中心的跨页导航、当前状态与角标；业务决定以服务端回执为准。 */
import { get, post } from '../core/api.js';
import { html } from '../core/html.js';

const result = response => response.ok
  ? { ok: true, item: response.data?.item, operation: response.data?.item, ...response.data }
  : { ok: false, error: response.error?.message || '请求失败', status: response.status };
export const fetchReviewDetail = async id => result(await get(`/api/ai-review/detail?id=${encodeURIComponent(id)}`));
export const decideReview = async (id, revision, decision) => {
  const out = result(await post('/api/ai-review/decide', { id, expected_revision: revision, decision }));
  if (out.ok) publishReviewChange([id]);
  return out;
};
export const updateReview = async (id, revision, patch) => {
  const out = result(await post('/api/ai-review/update', { id, expected_revision: revision, patch }));
  if (out.ok) publishReviewChange([id]);
  return out;
};
export async function fetchReviewItems(filters = {}) {
  const query = new URLSearchParams(Object.entries({ limit: 30, ...filters }).filter(([, value]) => value !== '' && value != null));
  return result(await get(`/api/ai-review/items?${query}`));
}

export function createReviewNavigation({ bus, router, document: doc, window: win, request = get, timers = globalThis } = {}) {
  let snapshot = null, pending = null, queued = null, timer = null, alive = true;
  const stops = [];
  function paint() {
    // 一级「录入」与二级「审核中心」同时显示待审数，用户能看出角标指向哪个页面。
    if (!snapshot) return;
    for (const badge of doc?.querySelectorAll?.('[data-review-count]') || []) {
      badge.hidden = snapshot.pending === 0;
      badge.textContent = snapshot.pending > 99 ? '99+' : String(snapshot.pending);
      badge.setAttribute('aria-label', `审核中心 ${snapshot.pending} 项待审核`);
    }
  }
  async function read() {
    const out = await request('/api/ai-review/counts');
    if (!alive) return null;
    const counts = out.data?.counts;
    if (out.ok && Number.isSafeInteger(counts?.pending) && counts.pending >= 0) {
      snapshot = { ...counts }; paint(); bus?.emit('ai-review:counts', { ...snapshot });
    }
    return snapshot;
  }
  function refresh() {
    if (!alive) return Promise.resolve(snapshot);
    if (!pending) { pending = read().finally(() => { pending = null; }); return pending; }
    if (!queued) queued = pending.then(() => { queued = null; return refresh(); });
    return queued;
  }
  function schedule() {
    if (timer) timers.clearTimeout(timer);
    timer = null;
    if (!alive || doc?.hidden) return;
    timer = timers.setTimeout(async () => { timer = null; await refresh(); schedule(); }, 10000);
  }
  function focus() { if (!doc?.hidden) void refresh(); schedule(); }
  if (bus) {
    stops.push(bus.on('ai-review:changed', () => { void refresh(); }));
    stops.push(bus.on('drafts:changed', ids => { bus.emit('ai-review:changed', ids); }));
    stops.push(bus.on('page:change', route => { if (route?.prev !== null) void refresh(); }));
  }
  win?.addEventListener('focus', focus); doc?.addEventListener('visibilitychange', focus);
  schedule();
  return {
    refresh, counts: () => snapshot && { ...snapshot },
    async open(id = '', { kind = 'operation' } = {}) {
      const query = new URLSearchParams();
      if (id) query.set(kind === 'draft' ? 'draft' : 'operation', id);
      else if (kind === 'draft') query.set('type', 'draft');
      await router?.go(`ai-review${query.size ? '?' + query : ''}`);
      return router?.current() === 'ai-review';
    },
    changed(ids = []) { bus?.emit('ai-review:changed', { ids }); },
    dispose() {
      alive = false; if (timer) timers.clearTimeout(timer); stops.forEach(stop => stop());
      win?.removeEventListener('focus', focus); doc?.removeEventListener('visibilitychange', focus);
    },
  };
}
let service = null;
export function connectReview(options) {
  service?.dispose(); service = createReviewNavigation(options); void service.refresh();
  return () => { service?.dispose(); service = null; };
}
export const openReview = (id, options) => service?.open(id, options) || Promise.resolve(false);
export const publishReviewChange = ids => service?.changed(ids);
export const refreshReviewCounts = () => service?.refresh();
export const currentReviewCounts = () => service?.counts();

// 完整详情由审核功能拥有；聊天通过此端口创建原位面板，domain 不依赖 features。
let panelFactory = null;
export const connectReviewPanel = factory => { panelFactory = factory; };
export const createReviewPanel = ctx => panelFactory(ctx);

export const labelRevertPreview = async id => result(await get(`/api/label-plan/revert-preview?operation_id=${encodeURIComponent(id)}`));
export const revertLabelPlan = async (id, inverseDigest, requestId) => {
  const out = result(await post('/api/label-plan/revert', { operation_id: id, inverse_digest: inverseDigest, request_id: requestId }));
  if (out.ok) publishReviewChange([id]);
  return out;
};

const imageActions = { replace: '替换', crop: '裁剪', remove: '移除' };

export function questionImagePreview(edits = []) {
  return edits.length ? html`<section aria-label="题目图片审核"><h3>题目图片</h3>
    ${edits.map(edit => html`<section class="arv-change"><h4>${edit.section} · ${imageActions[edit.action]} ${edit.target}${edit.occurrence ? ` · 第 ${edit.occurrence} 处` : ''}</h4>
      <div class="arv-diff">
        <div><h4>当前图片</h4><img class="md-img" src="${edit.before_src}" width="340" alt="当前图片"></div>
        <div class="arv-after"><h4>修改后</h4>${edit.after_src
          ? html`<img class="md-img" src="${edit.after_src}" width="340" alt="修改后的图片">`
          : html`<p>从题目正文移除，原附件保留。</p>`}</div>
      </div></section>`)}
  </section>` : '';
}
