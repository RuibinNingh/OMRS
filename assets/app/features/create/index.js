/** 录入页只负责引导，附件处理和发送均由 AI 侧栏接管。 */
import { morph, render } from '../../core/dom.js';
import { get } from '../../core/api.js';
import { bindFileDrop } from '../../ui/filedrop.js';
import { askAi, setAiAvailable } from '../../domain/ai-context.js';
import { openReview } from '../../domain/ai-review.js';
import { consumeDraftTarget, currentDraftCounts } from '../../domain/drafts.js';
import { createQuick } from './quick.js';
import { createRoots, entryView, pendingView, disabledReason } from './view.js';
import { receiveShare } from './share.js';

let quick;

export const page = {
  id: 'create', title: '录入题目',
  mount(root, ctx) {
    render(root, createRoots());
    quick = createQuick(root, ctx);
    const guide = root.querySelector('#entry-guide');
    const notice = root.querySelector('#entry-notice');
    let alive = true, ready = false, seq = 0;
    async function attach(files) {
      if (!alive || !ready || !files.length) return false;
      notice.textContent = '';
      const ok = await askAi('请把这些题录成草稿', { files, send: false });
      if (!ok) notice.textContent = '图片未全部附上，请检查图片或助手设置。';
      return ok;
    }
    function paste(event) {
      if (!ready || !root.classList.contains('active') || event.defaultPrevented
          || event.target.closest?.('.ai-dock, [role="dialog"], #ib-stage-quick')) return;
      const files = [...event.clipboardData.files].filter(file => file.type.startsWith('image/'));
      if (files.length) { event.preventDefault(); void attach(files); }
    }
    async function init() {
      const [status, cfg] = await Promise.all([get('/api/agent/status'), get('/api/config')]);
      if (!alive) return;
      const reason = disabledReason(status.data, cfg.data);
      if (status.ok) setAiAvailable(status.data.enabled);
      ready = !reason;
      morph(guide, entryView(reason));
      bindFileDrop(guide.querySelector('[data-filedrop]'), attach, () => { notice.textContent = '请选择图片文件。'; });
      const camera = guide.querySelector('#entry-camera');
      camera.onchange = () => { void attach([...camera.files]); camera.value = ''; };
      guide.querySelector("[data-arg='entry-photo']").onclick = () => camera.click();
      guide.querySelector("[data-arg='entry-paste']").onclick = async () => {
        try {
          const files = [];
          for (const item of await navigator.clipboard.read()) {
            const type = item.types.find(value => value.startsWith('image/'));
            if (type) files.push(new File([await item.getType(type)], '截图', { type }));
          }
          if (files.length) await attach(files);
          else notice.textContent = '剪贴板中没有图片。';
        } catch { notice.textContent = '无法读取剪贴板，请直接按 Ctrl / ⌘ + V 粘贴。'; }
      };
      await receiveShare(attach, notice);
    }
    async function recent(counts) {
      if (!counts) return;
      const token = ++seq;
      const count = counts.cropping + counts.review;
      const result = count ? await get('/api/drafts/list?status=pending&limit=3') : null;
      if (alive && seq === token) morph(root.querySelector('#entry-pending'), pendingView(count, result?.data?.drafts));
    }
    const off = ctx.bus.on('drafts:counts', recent);
    document.addEventListener('paste', paste);
    void recent(currentDraftCounts());
    void init();
    const target = consumeDraftTarget();
    if (target) void openReview(target, { kind: 'draft' });
    return () => {
      alive = false;
      off();
      document.removeEventListener('paste', paste);
      quick.dispose();
    };
  },
  actions: {
    review: ({ arg }) => openReview(arg || '', { kind: 'draft' }),
    readImage: ({ arg }) => quick.readClipboard(arg),
    removeImage: ({ arg }) => quick.removeImage(arg),
    classify: () => quick.classify(),
    questionText: () => quick.questionText(),
    answerText: () => quick.answerText(),
    acceptCause: () => quick.acceptCause(),
    openLabels: ({ el }) => quick.openLabels(el),
    reset: () => quick.reset(),
    submit: () => quick.submit(),
    boardAdd: ({ el, event }) => quick.boardAdd(el, event?.shiftKey),
  },
};
