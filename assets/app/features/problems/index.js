/** 问题工作台：大量浏览、批量管理、草稿保护与材料关联。 */
import { morph } from '../../core/dom.js';
import { registerKeys } from '../../core/keys.js';
import { manageLinks } from './link-picker.js';
import { createLookup } from './lookup.js';
import { upload } from '../../domain/problems.js';
import { viewQ } from '../../domain/question/modal.js';
import { view } from './view.js';
import { previews } from './preview.js';
import { createWorkspace } from './store.js';
import { setPreference } from './graph-model.js';
import { attachGraph } from './graph-control.js';
import { toast } from '../../ui/toast.js';
import { confirm, prompt } from '../../ui/dialog.js';

export const page = {
  id: 'problems', title: '问题', workbench: true,
  mount(root, ctx) {
    let alive = true, timer = null, graph = null, reader;
    const model = createWorkspace(s => {
      morph(root, view(s));
      graph?.sync(); reader?.sync();
      const box = root.querySelector('[data-prb-check-all]');
      if (box) box.indeterminate = s.items.some(p => s.chosen.has(p.id)) && !s.items.every(p => s.chosen.has(p.id));
    });
    const { s } = model;
    const query = new URLSearchParams(window.location.hash.split('?')[1] || '');
    s.mode = query.get('view') === 'list' || query.has('problem') ? 'list' : 'graph';
    const message = e => model.notice(e.message || String(e), true);
    const guard = async () => !s.busy && !s.uploading && (!model.dirty() || await confirm('还有未保存的问题', {
      hint: '离开会放弃本次修改。', okText: '放弃修改', cancelText: '继续编辑', danger: true,
    }));
    const focus = () => root.querySelector('[data-prb-field="title"]')?.focus();
    const reload = () => { clearTimeout(timer); return s.mode === 'graph' ? model.loadGraph() : model.load(); };
    const localDepth = () => matchMedia('(max-width:760px)').matches ? 1 : 2;
    function toggleMenu(name) {
      reader.dismissHover(false);
      s.menu = s.menu === name ? '' : name;
      model.emit();
    }
    async function setMode(mode) {
      if (mode === s.mode) return;
      if (!await guard() || !alive) {
        const previous = root.querySelector(`input[name="prb-mode"][value="${s.mode}"]`);
        if (previous) previous.checked = true;
        return;
      }
      lookup.dismiss(true, false); model.cancelGraph(); reader.reset(); s.graph = null;
      s.mode = mode; s.menu = ''; s.selection = ''; s.choosing = false;
      ctx?.router.replaceQuery?.(`view=${mode}`);
      model.close(); s.filter = ''; s.chosen.clear(); s.offset = 0;
      await reload();
    }
    const browse = async change => {
      if (!await guard() || !alive) return;
      model.close(); change(); s.chosen.clear(); s.offset = 0; await reload();
    };
    async function manage(operation, targets) {
      if (!targets.length || s.busy) return;
      if (targets.length > 100) { model.notice('每次最多处理100个问题，请减少勾选。', true); return; }
      if (!await guard() || !alive) return;
      const ids = targets.map(p => ({ id: p.id, expected_revision: p.revision }));
      if (operation === 'trash' && !await confirm(`删除 ${targets.length} 个问题？`, {
        hint: '问题将移入回收站，随时可以恢复。关联题目和错因记录会保留。', danger: true, okText: '移入回收站',
      })) return;
      if (!alive) return;
      const result = await model.mutate('manage_problems', { operation, items: ids });
      if (!result) return;
      const detailId = s.detail?.id;
      const affected = ids.some(p => p.id === detailId);
      s.chosen.clear();
      if (affected) model.close();
      await reload();
      model.notice(operation === 'trash' ? `已将 ${ids.length} 个问题移入回收站` : `已恢复 ${ids.length} 个问题`);
    }
    const acts = {
      async new() { if (await guard() && alive) { reader.reset(); model.create(); focus(); } },
      async open(el) { if (await guard() && alive) await model.open(el.dataset.id); },
      async back() { if (await guard() && alive) { const id = s.detail?.id; s.selection = ''; model.close(); root.querySelector(`[data-prb="open"][data-id="${id}"]`)?.focus(); } },
      edit() { s.editing = !s.editing; model.emit(); if (s.editing) focus(); },
      async cancel() { if (await guard() && alive) { if (s.creating) model.close(); else { s.draft = { ...s.detail }; s.editing = false; model.emit(); } } },
      filter: el => browse(() => { s.filter = el.dataset.value; }),
      clear: () => browse(() => { s.query = ''; s.filter = ''; }),
      async prev() { if (!s.loading) { s.offset = Math.max(0, s.offset - s.limit); await reload(); } },
      async next() { if (!s.loading && s.offset + s.limit < s.total) { s.offset += s.limit; await reload(); } },
      refresh() { model.notice(''); return reload(); },
      clearSelected() { s.chosen.clear(); model.emit(); },
      trash: el => manage('trash', el.dataset.id ? [s.detail?.id === el.dataset.id ? s.detail : s.items.find(p => p.id === el.dataset.id)] : [...s.chosen.values()]),
      restore: el => manage('restore', el.dataset.id ? [s.detail] : [...s.chosen.values()]),
      async save() {
        if (s.uploading) return;
        const p = s.draft;
        if (!p.title.trim()) { model.notice('先给问题起一个标题。', true); focus(); return; }
        const result = await model.mutate(s.creating ? 'create_problem' : 'update_problem', {
          ...(s.creating ? {} : { id: p.id, expected_revision: s.detail.revision }),
          title: p.title, description_md: p.description_md,
        });
        if (result) { model.accept(result.problem); await model.open(result.problem.id); await reload(); model.notice(s.detailError ? '问题已保存，详情刷新失败，可重新打开查看。' : '问题已保存'); }
      },
      async confirm() {
        if (!await guard()) return;
        const p = s.detail, reason = await prompt('确认观察的依据');
        if (!reason || !alive) return;
        const res = await model.mutate('update_problem', { id: p.id, expected_revision: p.revision, basis: 'user_confirmed', reason });
        if (res) { await model.open(p.id); await reload(); model.notice('已确认观察依据'); }
      },
      async picker() {
        if (!await guard() || !alive) return;
        const detail = s.detail, preview = s.preview;
        const node = detail ? { problem: detail, questions: detail.questions } : preview;
        if (!node) return;
        const result = await manageLinks(node, model);
        if (!result || !alive) return;
        if (s.mode === 'graph') {
          const local = s.graph?.center;
          const removed = node.question && !result.linked.size;
          await model.loadGraph(removed ? '' : local, localDepth(), true);
        } else await model.load();
        if (detail && detail === s.detail) await model.open(detail.id);
        if (preview && preview === s.preview) await reader.refresh(result.linked);
        if (alive) toast('关联已更新', { kind: 'ok' });
      },
      selectResult: el => lookup.select(el.dataset.id),
      moreResults: () => lookup.more(),
      clearQuery() {
        lookup.dismiss(true);
        if (s.mode === 'list') { s.offset = 0; s.chosen.clear(); return reload(); }
      },
      zoomIn: () => graph.scale(1.25),
      zoomOut: () => graph.scale(0.8),
      zoomFit: () => graph.fit(),
      settings: () => toggleMenu('settings'),
      help: () => toggleMenu('help'),
      resetLayout: () => graph.reset(),
      retryGraph: () => s.retryPreview ? s.retryPreview() : model.loadGraph(s.retry?.center, s.retry?.depth),
      local() {
        s.menu = '';
        if (s.graph.center) return model.loadGraph('');
        const id = s.selection || s.detail?.id;
        if (id && graph.node(id)) return model.loadGraph(id, localDepth());
        s.choosing = !s.choosing; model.emit();
      },
      question: el => viewQ(el.dataset.id, s.detail.questions.filter(q => q.available).map(q => q.question_id)),
    };
    const run = (fn, ...args) => Promise.resolve().then(() => fn(...args)).catch(message);
    const click = e => {
      const preview = e.target.closest('[data-preview]');
      if (preview && !preview.disabled && !s.busy) { run(reader.act, preview); return; }
      const el = e.target.closest('[data-prb]');
      if (el && !el.disabled && !s.busy && acts[el.dataset.prb]) run(acts[el.dataset.prb], el);
    };
    const input = e => {
      const pref = e.target.dataset.graphPref;
      if (pref && e.target.type === 'range') { setPreference(s, pref, Number(e.target.value)); graph.paint(); return; }
      const key = e.target.dataset.prbField;
      if (!key || e.isComposing) return;
      if (['title', 'description_md'].includes(key)) s.draft[key] = e.target.value;
      else s[key] = e.target.value;
      if (key === 'query') {
        if (s.mode === 'graph') { reader.dismissHover(); s.menu = ''; lookup.search(); return; }
        clearTimeout(timer); s.offset = 0; s.chosen.clear(); model.invalidateList();
        timer = setTimeout(reload, 220);
      }
      else if (['title', 'description_md'].includes(key)) {
        const hint = root.querySelector('[data-prb-dirty]');
        if (hint) hint.textContent = model.dirty() ? '有未保存的修改' : '所有修改已保存';
      }
    };
    async function attach(file) {
      const target = s.draft;
      s.uploading++; model.emit();
      try {
        const asset = await upload(file);
        if (!alive || s.draft !== target) return;
        target.description_md += `\n\n${asset.markdown}`; model.emit();
        const editor = root.querySelector('[data-prb-field="description_md"]');
        if (editor) editor.value = target.description_md;
      } finally { s.uploading--; model.emit(); }
    }
    const change = async e => {
      const el = e.target;
      if (el.dataset.graphPref) {
        setPreference(s, el.dataset.graphPref, el.type === 'checkbox' ? el.checked : el.type === 'range' ? Number(el.value) : el.value);
        model.emit(); graph.paint(); return;
      }
      if (el.name === 'prb-mode') { await setMode(el.value); return; }
      if (el.dataset.prbCheck) {
        const p = s.items.find(p => p.id === el.dataset.prbCheck);
        if (el.checked) s.chosen.set(p.id, p); else s.chosen.delete(p.id);
        model.emit();
      }
      if (el.matches('[data-prb-check-all]')) {
        for (const p of s.items) { if (el.checked) s.chosen.set(p.id, p); else s.chosen.delete(p.id); }
        model.emit();
      }
      if (el.dataset.prbField === 'sort' || el.dataset.prbField === 'limit') {
        s[el.dataset.prbField] = el.dataset.prbField === 'limit' ? Number(el.value) : el.value; s.offset = 0; await reload();
      }
      if (el.matches('[data-prb-upload]') && el.files[0]) await attach(el.files[0]);
    };
    const paste = async e => {
      if (!e.target.matches('[data-prb-field="description_md"]')) return;
      let file = [...(e.clipboardData?.files || [])][0];
      const source = e.clipboardData?.getData('text/plain') || '';
      if (!file && /^\s*(?:<\?xml[^>]*>\s*)?<svg[\s>]/i.test(source)) file = new File([source], '粘贴图示.svg', { type: 'image/svg+xml' });
      if (file) { e.preventDefault(); await attach(file); }
    };
    const dragover = e => { if (e.target.matches('[data-prb-field="description_md"]')) e.preventDefault(); };
    const drop = async e => {
      if (!e.target.matches('[data-prb-field="description_md"]') || !e.dataTransfer?.files[0]) return;
      e.preventDefault(); await attach(e.dataTransfer.files[0]);
    };
    const offKeys = registerKeys('problems', {
      '/': () => root.querySelector('[data-prb-field="query"]')?.focus(),
      'escape': { inInput: true, handler: () => {
        if (s.lookup) { lookup.dismiss(); return; }
        if (s.previewPending) { reader.close(); return; }
        if (s.menu || s.choosing) { s.choosing = false; toggleMenu(''); return; }
        if (s.peek) { reader.dismissHover(); return; }
        if (s.preview || s.previewError) { reader.close(); return; }
        if (s.detail || s.opening) { run(acts.back); return; }
        if (s.graph?.center && s.mode === 'graph') { model.loadGraph(''); return; }
        return false;
      } },
      'mod+enter': { inInput: true, handler: () => { if (!s.draft || s.detail?.deleted_at) return false; run(acts.save); } },
    });
    const offGuard = ctx?.router.setLeaveGuard(guard);
    graph = attachGraph(root, s, {
      pick: id => run(reader.open, id), hover: id => reader.hover(id), move: () => reader?.position(),
      interact: () => reader.dismissHover(),
      blank: () => {
        if (s.menu || s.choosing) { s.choosing = false; toggleMenu(''); }
        else if (s.detail || s.opening) run(acts.back);
        else reader.close();
      },
    });
    reader = previews(root, model, graph, { guard, error: message });
    const lookup = createLookup(root, model, id => run(reader.open, id));
    const beforeUnload = e => { if (model.dirty()) { e.preventDefault(); e.returnValue = ''; } };
    const listeners = { click, input, change: e => run(change, e), paste: e => run(paste, e), dragover, drop: e => run(drop, e), compositionend: input };
    for (const [name, fn] of Object.entries(listeners)) root.addEventListener(name, fn);
    window.addEventListener('beforeunload', beforeUnload);
    model.emit(); reload();
    if (query.has('problem')) run(() => model.open(query.get('problem')));
    return () => {
      alive = false; clearTimeout(timer); model.dispose(); offKeys(); offGuard?.(); lookup.dispose(); reader.dispose(); graph.dispose();
      window.removeEventListener('beforeunload', beforeUnload);
      for (const [name, fn] of Object.entries(listeners)) root.removeEventListener(name, fn);
    };
  },
};
