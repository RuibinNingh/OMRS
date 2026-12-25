/** 进入大图、切换视图与回到原生审核。勾选和执行统一由 batch.js 管理。 */
import { createMosaicLoader, mosaicRows, pageSize } from './mosaic.js';
import { batchBusy } from './batch.js';

export function mosaicNavigation({ root, state: s, batch, guard, paint, alive, closeDetail, select, load, syncTarget, openNext = () => {} }) {
  const b = s.batch, sync = createMosaicLoader({ state: s, paint, alive });
  const scroll = () => root.querySelector('.arv-mosaic-scroll');
  const top = () => { if (matchMedia('(max-width: 1160px)').matches) window.scrollTo({ top: 0, behavior: 'instant' }); };
  let saved = null;
  function remember() {
    if (!b.focus) saved = { top: scroll()?.scrollTop || 0, window: window.scrollY };
  }
  function restore(id) {
    if (saved) {
      if (scroll()) scroll().scrollTop = saved.top;
      window.scrollTo({ top: saved.window, behavior: 'instant' });
    }
    if (id) root.querySelector(`[data-action="ai-review.batchFocus"][data-arg="${CSS.escape(id)}"]`)?.focus({ preventScroll: true });
  }
  async function show() {
    if (s.embedded || s.view !== 'pending' || b.explicit || !await guard() || !alive()) return false;
    b.previous = s.selectedId;
    closeDetail();
    b.explicit = true; b.focus = ''; saved = null;
    syncTarget(); paint(); top();
    return true;
  }
  async function hide(id = '') {
    if (!b.explicit || batchBusy(b)) return;
    const target = id || s.items.find(row => row.id === b.previous)?.id;
    b.explicit = false; b.focus = ''; b.previous = ''; b.labelPages.clear();
    batch.cancel(); syncTarget(); top();
    if (target) await select(target);
    else {
      paint(); await openNext();
      root.querySelector('[data-action="ai-review.batchShow"]')?.focus({ preventScroll: true });
    }
  }
  function focus(id) {
    if (!b.explicit || b.stage !== 'idle') return;
    const from = b.focus;
    remember(); b.focus = id; paint();
    if (id) {
      top(); root.querySelector('.arv-zoom-back')?.focus({ preventScroll: true });
    } else restore(from);
  }
  function step(delta) {
    if (!b.focus) return;
    const rows = mosaicRows(s);
    const to = rows[rows.findIndex(row => row.id === b.focus) + Number(delta)];
    if (to) focus(to.id);
  }
  async function page(delta) {
    if (b.stage !== 'idle' || s.loadingMore) return;
    const n = b.page + Number(delta);
    if ((n + 1) * pageSize > s.items.length && s.hasMore && !await load(true)) return;
    if (alive() && b.explicit && !b.focus && n >= 0 && n * pageSize < s.items.length) {
      b.page = n; paint(); top();
    }
  }
  return {
    sync, show, hide, focus, step, page,
    mode(mode) { b.mode = mode; paint(); top(); },
    loaded(value) { batch.loaded(value, mosaicRows(s)); },
    retry(id) { b.cache.delete(id); paint(); },
    labelPage(arg) { const [id, page] = JSON.parse(arg); b.labelPages.set(id, page); paint(); },
    async prepare() {
      if (!b.explicit && !await show()) return;
      remember(); top(); await batch.prepare();
    },
    cancel() { batch.cancel(); restore(); },
  };
}

export function mosaicActions(current) {
  return {
    batchShow: () => current()?.mosaic.show(), batchHide: () => current()?.mosaic.hide(),
    batchSingle: ({ arg }) => current()?.mosaic.hide(arg), batchMode: ({ arg }) => current()?.mosaic.mode(arg),
    batchFocus: ({ arg }) => current()?.mosaic.focus(arg || ''), batchPage: ({ arg }) => current()?.mosaic.page(arg),
    batchStep: ({ arg }) => current()?.mosaic.step(arg), batchVisible: ({ el }) => current()?.mosaic.loaded(el.checked),
    batchRetry: ({ arg }) => current()?.mosaic.retry(arg), batchLabelPage: ({ arg }) => current()?.mosaic.labelPage(arg),
    batchPrepare: () => current()?.mosaic.prepare(), batchCancel: () => current()?.mosaic.cancel(),
  };
}
