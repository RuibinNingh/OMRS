/** 复用 OMRS 原图画布：调整作业帮题框、画出漏识别的题；不改变上游候选与位置关联。 */
import { createCanvasController } from '../../domain/image-crop/process-canvas.js';
import { newRegion } from '../../domain/image-crop/process-state.js';
import { regionBounds, searchRegions, regionKey, drawnKey } from './zyb-state.js';

const isDrawn = id => /^d\d+$/.test(String(id));

export function createPaper(host, state, { select, changed }) {
  const stage = host.querySelector('#zyb-paper');
  const data = { item: null, selR: null, dragging: false };
  let key = '', alive = true, rules = '';
  // 序号勾选框按原图百分比定位；规则写进独立样式表，不在元素上留行内样式。
  const doc = host.ownerDocument, sheet = new doc.defaultView.CSSStyleSheet();
  doc.adoptedStyleSheets = [...doc.adoptedStyleSheets, sheet];
  function placeBadges() {
    const number = /^-?\d+(\.\d+)?$/;
    const next = [...host.querySelectorAll('#zyb-badges .zyb-badge')].filter(({ dataset: { x, y } }) => number.test(x) && number.test(y))
      .map(({ dataset: { x, y } }) => `.zyb-badge[data-x="${x}"][data-y="${y}"]{left:${x}%;top:${y}%}`).join('\n');
    if (next !== rules) { rules = next; sheet.replaceSync(next); }
  }
  const nextId = () => `d${Math.max(0, ...state.drawn.map(box => Number(box.id.slice(1)) || 0)) + 1}`;
  const control = createCanvasController(host, () => data, () => {
    const item = data.item;
    if (!item) return;
    if (state.adjusting) {
      // 只记下正在调整的那个框；其它题框仍按作业帮原坐标提交。
      for (const region of item.regions.filter(row => !isDrawn(row.id) && row.id === data.selR)) {
        state.boxes[region.index] = { x: region.x * item.width, y: region.y * item.height,
          width: region.w * item.width, height: region.h * item.height };
      }
    }
    if (state.drawing) {
      const before = new Set(state.drawn.map(box => box.id));
      state.drawn = item.regions.filter(row => isDrawn(row.id)).map(row => ({ id: row.id,
        x: row.x * item.width, y: row.y * item.height, width: row.w * item.width, height: row.h * item.height }));
      // 新画的框自动勾选；人工删掉的勾选不随移动恢复。
      const picked = { ...state.picked };
      state.drawn.filter(box => !before.has(box.id)).forEach(box => { picked[drawnKey(box.id)] = true; });
      state.picked = picked;
    }
    changed();
  }, {
    stageSelector: '#zyb-paper', imageId: 'zyb-paper-image', maskId: 'zyb-cut-mask', current: value => value.item,
    imageUrl: item => item.url,
    createRegion: ({ start }) => state.drawing ? newRegion(1, 'question', start.x, start.y, 0, 0, {}, nextId) : null,
    canEdit: () => (state.adjusting || state.drawing) && !state.busy && !state.job && !state.submitting,
    // 画框时自动题框只作参照，不接收指针，在其上拖动也是画新框。
    passive: region => state.drawing && !isDrawn(region.id),
  });
  // 调整模式点其它题框切题；画框模式下已画的框可拖动或缩放。
  function pointer(event) {
    const hit = event.target.closest('[data-rid]');
    if (!hit) return;
    const id = hit.dataset.rid;
    if (state.adjusting && (isDrawn(id) || Number(id) !== state.region)) {
      event.stopImmediatePropagation(); if (!isDrawn(id)) void select(Number(id));
    }
  }
  function click(event) {
    const hit = event.target.closest('[data-rid]');
    if (hit && !state.adjusting && !state.drawing && !isDrawn(hit.dataset.rid)) void select(Number(hit.dataset.rid));
  }
  stage.addEventListener('pointerdown', pointer, true);
  stage.addEventListener('click', click);
  function paint() {
    if (alive) placeBadges();
    if (!alive || data.dragging) return;
    const image = state.search?.image;
    const next = JSON.stringify([state.search?.id, image, state.boxes, state.region, state.showBoxes, state.adjusting, state.drawing,
      state.drawn, state.picked, state.entered, stage.clientWidth]);
    if (next === key) return;
    key = next;
    const rows = searchRegions(state);
    data.item = image ? { id: state.search.id, file: '搜题原图', url: image.url, width: image.width, height: image.height,
      regions: state.showBoxes ? [...rows.filter(row => regionBounds(state, row.index)).map(row => {
        const box = regionBounds(state, row.index);
        return { id: String(row.index), index: row.index, card: 1, role: 'question',
          x: box.x / image.width, y: box.y / image.height, w: box.width / image.width, h: box.height / image.height };
      }), ...state.drawn.map(box => ({ ...newRegion(1, 'question', box.x / image.width, box.y / image.height,
        box.width / image.width, box.height / image.height, {}, () => box.id) }))] : [] } : null;
    data.selR = state.adjusting && state.region != null ? String(state.region)
      : state.drawing && state.drawn.some(box => box.id === data.selR) ? data.selR : null;
    stage.classList.toggle('is-adjusting', state.adjusting);
    stage.classList.toggle('is-drawing', state.drawing);
    control.paint();
    stage.querySelector('img')?.classList.add('zyb-source-image');
    if (!image) return;
    const keyOf = id => isDrawn(id) ? drawnKey(id) : regionKey(Number(id));
    const scale = image.width / Math.max(1, stage.clientWidth);
    // 覆盖层的分组与传入的框一一对应（被动框没有 data-rid），按顺序标注。
    [...stage.querySelectorAll('.crp-overlay > g')].forEach((group, i) => {
      const region = data.item.regions[i];
      if (!region) return;
      const id = region.id, drawn = isDrawn(id) ? state.drawn.find(box => box.id === id) : null;
      const box = drawn || regionBounds(state, Number(id));
      const rect = group.querySelector('.crp-box'), label = group.querySelector('.crp-label');
      rect?.classList.toggle('is-selected', !drawn && Number(id) === state.region && !state.drawing);
      rect?.classList.toggle('is-drawn', !!drawn);
      rect?.classList.toggle('is-picked', !!state.picked[keyOf(id)] || !!state.entered[keyOf(id)]);
      if (!label || !box) return;
      label.textContent = drawn ? `画框 ${state.drawn.indexOf(drawn) + 1}` : String(rows.findIndex(row => row.index === Number(id)) + 1).padStart(2, '0');
      label.setAttribute('x', '0'); label.setAttribute('y', '0');
      label.setAttribute('transform', `translate(${box.x + 7 * scale} ${box.y + 18 * scale}) scale(${scale})`);
    });
  }
  const resize = new ResizeObserver(paint);
  resize.observe(stage);
  return { paint, dispose() { alive = false; doc.adoptedStyleSheets = doc.adoptedStyleSheets.filter(item => item !== sheet); resize.disconnect(); control.dispose(); stage.removeEventListener('pointerdown', pointer, true); stage.removeEventListener('click', click); } };
}
