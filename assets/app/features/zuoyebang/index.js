/** 独立作业帮页面：取图搜题、逐题选结果、加入错题本前确认 AI 识别结果。 */
const onControl = event => !!event?.target?.closest?.('button, a[href], [role="button"], summary, input, textarea, select');
import { createZuoyebang } from './zyb.js';
import { provideAiContext } from '../../domain/ai-context.js';
let workspace = null;
export const page = {
  id: 'zuoyebang', title: '作业帮', workbench: true,
  mount(root, ctx) {
    workspace = createZuoyebang(root, ctx);
    void workspace.enter();
    // AI 侧栏上下文：当前显示的作业帮结果（渲染 id）；不触发识别
    const offAi = provideAiContext('zuoyebang', () => { const id = workspace?.renderId(); return id ? [{ kind: 'zuoyebang_render', id }] : []; });
    return () => { offAi(); workspace?.dispose(); workspace = null; };
  },
  actions: {
    zybRegion: ({ arg }) => workspace?.region(arg),
    zybNext: () => workspace?.next(),
    zybPrev: () => workspace?.prev(),
    zybPick: () => workspace?.pick(),
    zybRetake: () => workspace?.retake(),
    zybKeep: () => workspace?.keep(),
    zybBoxes: ({ el }) => workspace?.boxes(el.checked),
    zybAdjust: () => workspace?.adjust(),
    zybCamera: () => workspace?.camera(),
    zybCapture: () => workspace?.capture(),
    zybSource: ({ arg }) => workspace?.source(arg),
    zybPaste: () => workspace?.paste(),
    zybMenu: ({ arg }) => workspace?.menu(arg),
    zybLogin: () => workspace?.login(),
    zybAccount: ({ arg }) => workspace?.account(arg),
    zybSettings: () => workspace?.settings(),
    zybSearch: () => workspace?.search(),
    zybSelect: ({ arg }) => workspace?.select(arg),
    zybRender: () => workspace?.render(),
    zybRegenerate: () => workspace?.regenerate(),
    zybExtract: () => workspace?.extract(),
    zybReview: () => workspace?.review(),
    zybCloseReview: () => workspace?.closeReview(),
    zybRole: ({ arg }) => workspace?.role(arg),
    zybZoom: ({ arg }) => workspace?.zoom(arg),
    zybHtml: ({ arg }) => workspace?.html(arg),
    zybExpand: ({ arg }) => workspace?.expand(arg),
    zybMode: ({ arg }) => workspace?.mode(arg),
    zybTextView: ({ arg }) => workspace?.textView(arg),
    zybLabels: ({ el }) => workspace?.labels(el),
    zybCommit: () => workspace?.commit(),
    zybHistory: ({ arg }) => workspace?.history(arg),
    zybBoard: ({ el, event }) => workspace?.board(el, event?.shiftKey),
    zybOpen: () => workspace?.open(),
  },
  // 桌面快捷键：←/→ 切题，1–9 选第几个结果，Enter 加入错题本（焦点在按钮上时让按钮自己处理）。
  keys: {
    arrowleft: () => (workspace ? workspace.prev() : false),
    arrowright: () => (workspace ? workspace.next() : false),
    ...Object.fromEntries([1, 2, 3, 4, 5, 6, 7, 8, 9].map(n => [String(n), () => (workspace ? workspace.nth(n - 1) : false)])),
    enter: event => (workspace?.canReview() && !onControl(event) ? workspace.review() : false),
  },
};
