/** 可聚焦的文字层。按屏幕像素避让节点及其他标签，文字不跟着画布一起拉伸。 */
export function shorten(text, width, measure) {
  if (measure(text) <= width) return text;
  const chars = [...text];
  let lo = 0, hi = chars.length;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (measure(chars.slice(0, mid).join('') + '…') > width) hi = mid;
    else lo = mid;
  }
  return chars.slice(0, lo).join('') + '…';
}

function occupancy() {
  const grid = new Map();
  function visit(x, y, w, h, rect) {
    for (let a = Math.floor(x / 64); a <= (x + w) / 64; a++) {
      for (let b = Math.floor(y / 32); b <= (y + h) / 32; b++) {
        const key = a * 65536 + b, cell = grid.get(key);
        if (rect) {
          if (cell) cell.push(rect); else grid.set(key, [rect]);
        } else if (cell) {
          for (const r of cell) if (r.left < x + w && r.right > x && r.top < y + h && r.bottom > y) return true;
        }
      }
    }
    return false;
  }
  return { busy: visit, add: (x, y, w, h) => visit(x, y, w, h, { left: x, top: y, right: x + w, bottom: y + h }) };
}

const move = (x, y) => `translate(${Math.round(x)}px,${Math.round(y)}px)`;
export function createLabels(layer, sim) {
  const fragment = document.createDocumentFragment();
  const ctx = document.createElement('canvas').getContext('2d');
  const font = getComputedStyle(layer);
  ctx.font = `${font.fontWeight} ${font.fontSize} ${font.fontFamily}`;
  const sizes = new Map();
  const measure = text => {
    if (!sizes.has(text)) sizes.set(text, Math.ceil(ctx.measureText(text).width));
    return sizes.get(text);
  };
  const order = sim.nodes.slice().sort((a, b) => Number(b.kind === 'problem') - Number(a.kind === 'problem') || b.degree - a.degree);
  // 大图只为可见标签和当前键盘目标挂接按钮，方向键仍然遍历完整序列。
  const dense = order.length > 320;
  function buttonFor(n) {
    if (n.button) return n.button;
    const button = document.createElement('button');
    button.type = 'button';
    button.className = `prb-node ${n.kind === 'problem' ? 'prb-pn' : 'prb-qn'}`;
    button.dataset.node = n.id;
    button.tabIndex = n === order[0] ? 0 : -1;
    button.setAttribute('aria-label', n.kind === 'problem' ? `${n.text}，${n.degree} 道关联题`
      : `题目 ${n.text}，${n.off ? '已归档或不可用' : n.degree > 1 ? '共享题' : '关联题'}`);
    n.label = document.createElement('span');
    n.button = button;
    button.append(n.label);
    return button;
  }
  if (dense) fragment.append(buttonFor(order[0]));
  else for (const n of order) fragment.append(buttonFor(n));
  layer.replaceChildren(fragment);
  const draw = ({ width, height, zoom, prefs, current, near, moving }) => {
    const space = occupancy(), labels = occupancy(), small = width < 560;
    const maxWidth = small ? 88 : zoom.k > 1.6 ? 210 : 144;
    const priority = [], rest = [];
    for (const n of order) {
      n.rect = null;
      const active = current === n.id, related = near?.has(n.id);
      const visible = n.sx > -16 && n.sy > -16 && n.sx < width + 16 && n.sy < height + 16;
      if (visible) {
        const r = n.radius + 1;
        space.add(n.sx - r, n.sy - r, r * 2, r * 2);
        if (n.kind === 'problem') labels.add(n.sx - r, n.sy - r, r * 2, r * 2);
        if (active) priority.unshift(n);
        else if (related) priority.push(n);
        else if (n.kind === 'problem' ? zoom.k >= 0.5 : prefs.numbers && zoom.k >= (n.degree > 1 ? 1.4 : 2)) rest.push(n);
      }
      n.displayLabel = false;
    }
    for (const n of priority.concat(rest)) {
      const important = n.id === current || near?.has(n.id);
      const problem = n.kind === 'problem';
      if (!important && !problem && zoom.k < 2.8 && order.length > 500) continue;
      if (n.maxWidth !== maxWidth) {
        n.caption = shorten(n.text, maxWidth, measure);
        n.width = measure(n.caption) + 8;
        n.maxWidth = maxWidth;
      }
      const w = n.width, h = 20, d = n.radius + 3;
      const placements = [[-w / 2, d], [-w / 2, -d - h], [d, -h / 2], [-d - w, -h / 2]];
      let candidate = null;
      for (const [dx, dy] of placements) {
        const x = n.sx + dx, y = n.sy + dy;
        if (x < 2 || y < 2 || x + w > width - 2 || y + h > height - 2) continue;
        if (!space.busy(x, y, w, h)) { candidate = { x, y, w, h }; break; }
        if ((important || (problem && order.length < 200 && !labels.busy(x, y, w, h))) && !candidate) candidate = { x, y, w, h };
      }
      if (!candidate) continue;
      const { x, y } = candidate;
      space.add(x, y, w, h);
      labels.add(x, y, w, h);
      n.rect = candidate; n.displayLabel = true;
      if (!n.button?.isConnected) layer.append(buttonFor(n));
      if (n.label.textContent !== n.caption) n.label.textContent = n.caption;
      n.label.style.transform = move(x + w / 2 - n.sx, y + h / 2 - n.sy) + ' translate(-50%,-50%)';
    }
    for (const n of order) {
      if (dense && !n.displayLabel && n.button?.tabIndex !== 0 && n.id !== current) {
        if (n.button?.isConnected) n.button.remove();
        continue;
      }
      if (!n.button?.isConnected) layer.append(buttonFor(n));
      if (n.displayLabel || !moving || n.id === current) n.button.style.transform = move(n.sx - 16, n.sy - 16);
      const state = n.id === current ? 'selected' : near?.has(n.id) ? 'near' : current ? 'dim' : '';
      if (n.button.dataset.emphasis !== state) n.button.dataset.emphasis = state;
      if (n.label.hidden === n.displayLabel) n.label.hidden = !n.displayLabel;
    }
  };
  return { order, draw, focus(n) {
    if (!n.button?.isConnected) layer.append(buttonFor(n));
    n.button.focus({ preventScroll: true });
  } };
}
