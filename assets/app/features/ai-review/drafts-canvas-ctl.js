/** 草稿画布控制：正文框只更新本地编辑值，保存由草稿控制器显式执行。 */
import { createDraftCanvas, draftCanvasItem, fullBox } from './drafts-canvas.js';
import { newRegion } from '../../domain/image-crop/process-state.js';
import { imageSha, insertBlock } from './drafts-state.js';

const ZOOMS = ['fit', 'width', 'zoom'];
const ZOOM_KEY = 'omrs.review.cropZoom';
function savedZoom() { try { return ZOOMS.includes(localStorage.getItem(ZOOM_KEY)) ? localStorage.getItem(ZOOM_KEY) : 'fit'; } catch (_) { return 'fit'; } }

export function createDraftCanvasControl(host, state, { markChanged, paint, block }) {
  state.canvasZoom ||= savedZoom(); state.drawNew = false;
  const data = { item: null, selR: null, drawRole: 'question', drawCard: 1, dragging: false };
  let controller = null;
  let stage = null;
  let nextDrawnBlock = 0;
  let created = null;
  let drawn = null;
  const pendingBox = row => !row.box || fullBox(row.box);

  let lastDraft = null;
  function refresh() {
    data.item = draftCanvasItem(state.draft, state.value, state.canvasSha);
    if (state.draft?.id !== lastDraft) { lastDraft = state.draft?.id; state.drawNew = false; }
    data.selR = state.selectedBlock;
    data.drawRole = state.drawSection === '答案' ? 'answer' : 'question';
    controller?.paint();
  }
  function changed() {
    const item = data.item;
    if (!item || !state.value) return;
    for (const row of state.value.blocks.filter(row => row.kind === 'image' && row.image_sha === state.canvasSha)) {
      const region = item.regions.find(region => region.id === (row.id || row._key));
      row.box = region ? { x: region.x, y: region.y, w: region.w, h: region.h } : null;
      row.box_origin = region ? region.origin || 'manual' : null;
    }
    if (drawn) {
      // 画完一个框后轮到同图下一个仍为整图／未框的配图；都框好则下一次拖动新增配图。
      const next = state.value.blocks.find(row => row.kind === 'image' && row.image_sha === state.canvasSha
        && (row.id || row._key) !== drawn && pendingBox(row));
      state.selectedBlock = next ? next.id || next._key : null; data.selR = state.selectedBlock;
    }
    created = null; drawn = null;
    markChanged();
  }
  function discardDraw({ region }) {
    // 过小的误触框不留下自动新建的空图片块。
    if (!created || region?.id !== created.key) return;
    state.value.blocks = state.value.blocks.filter(row => row._key !== created.key);
    state.selectedBlock = created.previous; data.selR = created.previous; created = null; drawn = null;
  }
  function createRegion({ start }) {
    const candidates = state.value.blocks.filter(row => row.kind === 'image' && row.image_sha === state.canvasSha);
    let target = candidates.find(row => (row.id || row._key) === state.selectedBlock)
      || (!state.drawNew && (candidates.find(row => !row.box) || candidates.find(row => fullBox(row.box))));
    if (!target) {
      // 没有选中目标时，拖出的框直接成为当前用途（题目／答案）的新配图。
      target = { _key: `local-draw-${++nextDrawnBlock}`, section: state.drawSection === '答案' ? '答案' : '题目', kind: 'image',
        text: null, image_sha: state.canvasSha, note: '', box: null, box_origin: null };
      if (!insertBlock(state.value.blocks, target)) return null;
      created = { key: target._key, previous: state.selectedBlock }; state.drawNew = false;
    }
    state.selectedBlock = target.id || target._key; drawn = state.selectedBlock;
    return newRegion(1, target.section === '答案' ? 'answer' : 'question', start.x, start.y, 0, 0,
      { id: state.selectedBlock, origin: target.box_origin === 'ai' ? 'ai_edited' : target.box_origin === 'original' ? 'manual' : target.box_origin || 'manual',
        ai_box: target.ai_box || null, target: 'body' });
  }
  function bind() {
    const next = host.querySelector('#drf-stage-img');
    if (next === stage) { controller?.paint(); return; }
    controller?.dispose(); controller = null; stage = next;
    if (!next) return;
    controller = createDraftCanvas(host, data, {
      afterEdit: changed, createRegion, onDiscardDraw: discardDraw,
      canEdit: () => !state.busy && ['cropping', 'review'].includes(state.draft?.status),
      onSelect: ({ region }) => { state.selectedBlock = region.id; },
    });
    controller.paint();
  }
  function image(sha) {
    if (!state.value?.source_images.includes(sha)) return;
    state.canvasSha = sha; state.drawNew = false;
    const target = state.value.blocks.find(row => row.kind === 'image' && row.image_sha === sha && !row.box)
      || state.value.blocks.find(row => row.kind === 'image' && row.image_sha === sha);
    state.selectedBlock = target?.id || target?._key || null;
    refresh(); paint();
  }
  function selectBlock(key) {
    const row = block(key);
    if (!row || row.image_sha !== state.canvasSha) return;
    state.selectedBlock = key; data.selR = key; state.drawNew = false; controller?.paint(); paint();
  }
  function section(value) {
    if (!['题目', '答案'].includes(value)) return;
    state.drawSection = value; data.drawRole = value === '答案' ? 'answer' : 'question'; paint();
  }
  /** 「新框」：取消当前选择，下一次拖动为指定部分新建配图。 */
  function newTarget(value) {
    if (!['题目', '答案'].includes(value)) return;
    state.selectedBlock = null; data.selR = null; state.drawSection = value; state.drawNew = true;
    data.drawRole = value === '答案' ? 'answer' : 'question'; refresh(); paint();
  }
  function zoom(value) {
    if (!ZOOMS.includes(value)) return;
    state.canvasZoom = value;
    try { localStorage.setItem(ZOOM_KEY, value); } catch (_) { /* 隐私模式下只在本页生效 */ }
    paint(); requestAnimationFrame(() => controller?.paint());
  }
  function deselect() {
    if (!state.selectedBlock) return false;
    state.selectedBlock = null; data.selR = null; refresh(); paint(); return true;
  }
  function clearBox(key) {
    const row = block(key);
    if (!row || row.kind !== 'image' || state.busy || ['done', 'discarded'].includes(state.draft?.status)) return;
    row.box = null; row.box_origin = null; refresh(); markChanged();
  }
  return { refresh, bind, isDragging: () => data.dragging, image, selectBlock, section, newTarget, deselect, zoom, clearBox,
    dispose() { controller?.dispose(); } };
}
