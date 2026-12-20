/** 暂览和点击分别计代。侧栏阅读历史只记录显式打开的节点。 */
import { read } from '../../domain/problems.js';
import { qvRender, qvUnmount } from '../../domain/question/mount.js';
import { viewQ } from '../../domain/question/modal.js';
import { currentQuestion } from './preview-view.js';

const clamp = (n, lo, hi) => Math.max(lo, Math.min(hi, n));

/** 在节点四周试放，优先不挡中心、少遮邻近节点、少贴边的位置。 */
export function placeCard(anchor, nodes, width, height, w, h, transient = false) {
  const delta = anchor.radius + 16;
  const x = anchor.sx, y = anchor.sy;
  const places = [[x + delta, y - h / 2], [x - w - delta, y - h / 2], [x - w / 2, y + delta], [x - w / 2, y - h - delta]];
  // 稍微让开路径，避免盖住刚刚选中的题目和与它直接相连的问题。
  for (const gap of transient ? [] : [54, 120, 184]) {
    places.push([x + delta + gap, y - h / 2, gap], [x - w - delta - gap, y - h / 2, gap]);
  }
  const verticalGap = height - h >= 116 ? 56 : 8;
  let best = Infinity, result;
  for (const [left, top, gap = 0] of places) {
    const a = clamp(left, 8, width - w - 8), b = clamp(top, verticalGap, height - h - verticalGap);
    let cost = (Math.abs(left - a) + Math.abs(top - b)) / 12 + gap / 9;
    for (const n of nodes) {
      const r = n.rect;
      if (r && r.x < a + w && r.x + r.w > a && r.y < b + h && r.y + r.h > b) {
        cost += n === anchor ? 80 : n.related ? 20 : 1;
      }
      if (n.sx < a - 4 || n.sx > a + w + 4 || n.sy < b - 4 || n.sy > b + h + 4) continue;
      cost += n === anchor ? 10000 : n.related ? 30 : n.kind === 'problem' ? 4 : 1;
    }
    if (cost < best) { best = cost; result = { x: Math.round(a), y: Math.round(b) }; }
  }
  return result;
}

export function issueIndex(questions, preferred) {
  const index = questions.findIndex(q => q.question_id === preferred);
  return index >= 0 ? index : Math.max(0, questions.findIndex(q => q.available));
}

export function previews(root, model, graph, callbacks) {
  const { s } = model;
  const media = matchMedia('(max-width:760px)');
  const mounts = new Map(), pending = new Map();
  let alive = true, serial = 0, hoverSerial = 0, hoverTimer, leaveTimer, hoverTarget, popup;
  const pane = transient => root.querySelector(`.prb-preview${transient ? '.is-transient' : ':not(.is-transient)'}`);
  const scroller = p => pane(p.transient)?.querySelector('.prb-preview-scroll');
  const remember = p => { if (p) p.scroll = scroller(p)?.scrollTop ?? p.scroll; };
  function position() {
    const p = s.peek || (s.preview?.mode === 'float' && s.preview);
    if (!popup || !p || !popup.isConnected) return;
    const stage = popup.parentElement, w = stage.clientWidth, h = stage.clientHeight;
    const anchor = graph.node(p.id);
    const at = anchor && Number.isFinite(anchor.sx)
      ? placeCard(anchor, graph.nodes, w, h, popup.offsetWidth, popup.offsetHeight, p.transient)
      : { x: w - popup.offsetWidth - 8, y: 8 };
    popup.style.transform = `translate(${at.x}px, ${at.y}px)`;
  }
  const resize = new ResizeObserver(position);
  function sync() {
    const next = root.querySelector('.prb-preview.is-float');
    if (popup !== next) {
      resize.disconnect(); popup = next;
      if (popup) resize.observe(popup);
    }
    for (const [el] of mounts) if (!root.contains(el)) { qvUnmount(el); mounts.delete(el); }
    for (const p of [s.preview, s.peek]) {
      if (!p) continue;
      const area = scroller(p), mount = area?.querySelector('[data-prb-paper]'), q = currentQuestion(p);
      if (!area) continue;
      if (p.restore) { area.scrollTop = p.scroll; p.restore = false; }
      if (!mount || !q?.available || mounts.get(mount)?.reveal === p.reveal) continue;
      const request = { reveal: p.reveal };
      mounts.set(mount, request);
      const restore = p.scroll;
      qvRender(mount, q.uid, {
        question_id: q.question_id, layout: 'stack', bare: true, reveal: p.reveal, showAnswer: p.reveal,
        showNotes: false, showMeta: false, showCreation: false, showHistory: false, actions: [],
      }).then(() => {
        if (!alive || mounts.get(mount) !== request) return;
        area.scrollTop = restore;
        if (restore > 0) {
          for (const image of mount.querySelectorAll('img')) if (!image.complete) {
            image.addEventListener('load', () => {
              if (alive && mounts.get(mount) === request) area.scrollTop = restore;
            }, { once: true });
          }
        }
        position();
      }).catch(callbacks.error);
    }
    position();
  }
  function load(id) {
    if (!pending.has(id)) {
      pending.set(id, read(`/api/problems/graph?light=1&preview=${encodeURIComponent(id)}`).finally(() => pending.delete(id)));
    }
    return pending.get(id);
  }
  function prepare(data, id, options = {}) {
    const pool = options.pool || s.graph.questions.filter(q => q.available).map(q => q.question_id);
    return { ...data, id, pool, index: issueIndex(data.questions || [], options.preferred),
      mode: options.transient ? 'float' : media.matches ? 'side' : options.mode || s.prefs.preview,
      transient: !!options.transient, reveal: false, directory: false, scroll: 0, restore: true };
  }
  function dismissHover(paint = true) {
    hoverSerial++; hoverTarget = null;
    clearTimeout(hoverTimer); clearTimeout(leaveTimer);
    if (s.peek) { s.peek = null; if (paint) { model.emit(); graph.paint(); } }
  }
  function hover(id) {
    if (media.matches || s.mode !== 'graph' || s.detail || s.opening || s.menu || s.choosing || s.graphLoading || s.previewPending || s.lookup || s.preview?.mode === 'float') return;
    clearTimeout(hoverTimer); clearTimeout(leaveTimer);
    const mine = ++hoverSerial;
    hoverTarget = id;
    if (s.peek && id !== s.peek.id) {
      if (!id) { leaveTimer = setTimeout(dismissHover, 170); return; }
      s.peek = null; model.emit();
    }
    if (!id || id === s.selection || s.peek) return;
    hoverTimer = setTimeout(async () => {
      try {
        const data = await load(id);
        if (!alive || mine !== hoverSerial || hoverTarget !== id || s.menu || s.mode !== 'graph' || s.detail) return;
        s.peek = prepare(data, id, { transient: true }); model.emit();
      } catch { /* 暂览不打断阅读，单击时允许明确重试。 */ }
    }, 280);
  }
  function reset(clearTrail = true) {
    serial++; dismissHover(false);
    if (s.previewPending && s.graphLoading) model.cancelGraph();
    s.previewPending = '';
    s.preview = null; s.selection = ''; s.expanded = false; s.previewError = ''; s.retryPreview = null;
    if (clearTrail) s.trail = [];
  }
  function close() {
    const local = s.graph?.center;
    reset(); s.choosing = false;
    model.cancelGraph(); model.emit();
    if (local) model.loadGraph('');
  }
  async function open(id, opts = {}) {
    const mine = ++serial;
    if (!await callbacks.guard() || !alive || mine !== serial) return;
    const old = s.preview, cached = s.peek?.id === id ? s.peek : null;
    dismissHover(false); s.menu = ''; s.previewError = ''; s.retryPreview = null;
    s.previewPending = id;
    if (s.graphLoading) model.cancelGraph();
    if (s.detail || s.opening) model.close();
    const local = opts.local ?? (s.choosing || !!s.graph?.center || media.matches || !graph.node(id));
    const depth = media.matches ? 1 : 2;
    const needGraph = local && (s.graph?.center !== id || s.graph?.depth !== depth);
    const pool = opts.pool || opts.restore?.pool || (media.matches && !s.graph?.center
      ? s.graph?.questions.filter(q => q.available).map(q => q.question_id) : null);
    try {
      // 先拿齐预览，失败时保留当前局部图和阅读位置。Esc 可取消第一次点击的慢请求。
      model.emit();
      const data = cached || await load(id);
      if (!alive || mine !== serial) return;
      if (needGraph && !await model.loadGraph(id, depth)) {
        if (alive && mine === serial) s.retryPreview = () => open(id, opts);
        return;
      }
      if (!alive || mine !== serial) return;
      remember(old);
      const preferred = opts.preferred || currentQuestion(old)?.question_id;
      const p = prepare(data, id, { ...opts, preferred, pool: pool?.includes(id) ? pool : null });
      if (opts.restore) Object.assign(p, { reveal: opts.restore.reveal, scroll: opts.restore.scroll, directory: opts.restore.directory });
      if (old && old.id !== id && !opts.replace) {
        s.trail.push({ id: old.id, pool: old.pool, scroll: old.scroll, reveal: old.reveal, directory: old.directory, question: currentQuestion(old) });
        if (s.trail.length > 40) s.trail.shift();
      }
      if (opts.back) s.trail.pop();
      s.preview = p; s.selection = id; s.choosing = false;
      requestAnimationFrame(() => { if (alive && s.preview === p) graph.reveal(id); });
    } catch (e) {
      if (!alive || mine !== serial) return;
      s.previewError = e.message; s.retryPreview = () => open(id, opts);
    } finally {
      if (alive && mine === serial) { s.previewPending = ''; model.emit(); }
    }
  }
  async function refresh(linked) {
    const p = s.preview;
    if (!p) return;
    remember(p);
    if (p.question && !linked.size) {
      p.problems = []; p.question.problem_count = 0;
      model.emit(); return;
    }
    await open(p.id, { local: false, restore: p, preferred: currentQuestion(p)?.question_id, replace: true, mode: p.mode });
  }
  function turn(p, index) {
    if (p.question) {
      const id = p.pool[index];
      if (id) return open(id, { pool: p.pool, mode: p.mode });
    } else if (p.questions[index]) {
      p.index = index; p.reveal = false; p.directory = false; p.scroll = 0; p.restore = true;
      model.emit();
      const area = scroller(p), paper = area?.querySelector('.prb-paper');
      if (paper && paper.offsetTop - area.offsetTop > area.clientHeight / 2) area.scrollTop = paper.offsetTop - 50;
    }
  }
  async function act(el) {
    const p = el.closest('.is-transient') ? s.peek : s.preview;
    if (el.dataset.preview === 'retry') return s.retryPreview?.();
    if (!p) return;
    const index = p.question ? p.pool.indexOf(p.id) : p.index;
    const q = currentQuestion(p);
    switch (el.dataset.preview) {
      case 'back': {
        const last = s.trail.at(-1);
        if (last) return open(last.id, { restore: last, mode: p.mode, preferred: currentQuestion(last)?.question_id, replace: true, back: true });
        break;
      }
      case 'follow': return open(el.dataset.id, { mode: p.transient ? s.prefs.preview : p.mode, pool: p.questions?.filter(q => q.available).map(q => q.question_id) });
      case 'full': {
        const ids = p.problem ? p.questions.filter(q => q.available).map(q => q.question_id) : p.pool;
        return viewQ(q.question_id, ids);
      }
      case 'directory': p.directory = !p.directory; model.emit(); break;
      case 'prev': return turn(p, index - 1);
      case 'next': return turn(p, index + 1);
      case 'jump': return turn(p, Number(el.dataset.index));
      case 'pin':
        if (p.transient) return open(p.id, { mode: 'side' });
        remember(p); p.mode = 'side'; p.restore = true; model.emit(); break;
      case 'reveal': remember(p); p.reveal = !p.reveal; model.emit(); break;
      case 'expand': s.expanded = !s.expanded; model.emit(); break;
      case 'details': reset(); await model.open(p.id); break;
      case 'close': if (p.transient) dismissHover(); else close(); break;
    }
  }
  function over(e) { if (e.target.closest('.is-transient')) clearTimeout(leaveTimer); }
  function out(e) {
    const card = e.target.closest('.is-transient');
    if (card && !card.contains(e.relatedTarget)) { clearTimeout(leaveTimer); leaveTimer = setTimeout(dismissHover, 170); }
  }
  function resizeMode() {
    dismissHover(false); s.expanded = false;
    if (s.preview) {
      remember(s.preview);
      if (media.matches) s.preview.mode = 'side';
      s.preview.restore = true;
      model.loadGraph(s.preview.id, media.matches ? 1 : 2);
    }
    model.emit();
  }
  root.addEventListener('pointerover', over);
  root.addEventListener('pointerout', out);
  media.addEventListener('change', resizeMode);
  return { sync, position, open, close, reset, refresh, hover, dismissHover, act,
    dispose() {
      alive = false; reset(); resize.disconnect();
      media.removeEventListener('change', resizeMode);
      root.removeEventListener('pointerover', over); root.removeEventListener('pointerout', out);
      for (const [el] of mounts) qvUnmount(el);
      mounts.clear();
    },
  };
}
