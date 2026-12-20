/** 同一套 Pointer Events 处理鼠标、手写笔和触摸。第二指加入后不再触发点选。 */
import { createMotion } from './graph-motion.js';

function gestures(surface, motion, actions) {
  const pointers = new Map();
  let press, moving, hover, dragNode;
  const point = e => {
    const box = surface.getBoundingClientRect();
    return { x: e.clientX - box.left, y: e.clientY - box.top };
  };
  const hit = (p, e) => motion.hit(p.x, p.y, e.pointerType === 'touch');
  function highlight(n, mouse) {
    if (hover === n && mouse) return;
    hover = n;
    motion.hover(n?.id);
    surface.classList.toggle('has-hit', !!n);
    if (mouse) actions.hover?.(n?.id);
  }
  function down(e) {
    if (e.button !== 0 || pointers.size === 2) return;
    const p = point(e);
    surface.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, p);
    highlight(null, true);
    if (pointers.size === 2) {
      actions.interact?.(); motion.end(); press = null; moving = true; dragNode = null;
    } else {
      const node = hit(p, e);
      press = { ...p, node, dx: (node?.sx ?? p.x) - p.x, dy: (node?.sy ?? p.y) - p.y };
      moving = false;
    }
  }
  function move(e) {
    const p = point(e);
    const prev = pointers.get(e.pointerId);
    if (!prev) {
      if (!pointers.size && e.pointerType === 'mouse') highlight(hit(p, e), true);
      return;
    }
    if (pointers.size === 2) {
      const other = [...pointers.values()].find(v => v !== prev);
      const distance = a => Math.max(1, Math.hypot(a.x - other.x, a.y - other.y));
      motion.scale(distance(p) / distance(prev), (prev.x + other.x) / 2, (prev.y + other.y) / 2, false);
      motion.pan((p.x - prev.x) / 2, (p.y - prev.y) / 2);
    } else {
      if (!moving) {
        if (Math.hypot(p.x - press.x, p.y - press.y) < (e.pointerType === 'touch' ? 7 : 4)) return;
        moving = true; dragNode = press.node; actions.interact?.();
        surface.classList.add('is-moving');
        if (dragNode) motion.start(dragNode);
      }
      if (dragNode) motion.drag(p.x + press.dx, p.y + press.dy);
      else motion.pan(p.x - prev.x, p.y - prev.y);
    }
    pointers.set(e.pointerId, p);
  }
  function end(e) {
    if (!pointers.delete(e.pointerId) || pointers.size) return;
    if (moving) motion.end();
    else if (press && e.type === 'pointerup') {
      if (press.node) actions.pick(press.node.id);
      else actions.blank?.();
    }
    surface.classList.remove('is-moving');
    press = dragNode = null; moving = false;
  }
  function wheel(e) {
    e.preventDefault();
    if (pointers.size) return;
    const p = point(e), unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? surface.clientHeight : 1;
    highlight(null, true);
    motion.scale(Math.exp(Math.max(-0.55, Math.min(0.55, -e.deltaY * unit * (e.ctrlKey ? 0.009 : 0.002)))), p.x, p.y);
  }
  function focus(e) {
    const n = motion.node(e.target.dataset.node);
    if (!n) return;
    highlight(n, false); motion.reveal(n);
    for (const item of motion.order) if (item.button?.tabIndex === 0 && item !== n) item.button.tabIndex = -1;
    n.button.tabIndex = 0;
  }
  function key(e) {
    const n = motion.node(e.target.dataset.node);
    if (!n || !['ArrowRight', 'ArrowLeft', 'ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) return;
    e.preventDefault();
    const items = motion.order, len = items.length;
    const delta = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : -1;
    const next = e.key === 'Home' ? 0 : e.key === 'End' ? len - 1 : (items.indexOf(n) + len + delta) % len;
    motion.focus(items[next]);
  }
  const listeners = {
    pointerdown: down, pointermove: move, pointerup: end, pointercancel: end, lostpointercapture: end,
    pointerleave: () => { if (!pointers.size) highlight(null, true); },
    focusin: focus, focusout: () => highlight(null, false), keydown: key, wheel,
    click(e) { if (e.target.dataset.node && !e.detail) actions.pick(e.target.dataset.node); },
  };
  for (const [key, fn] of Object.entries(listeners)) surface.addEventListener(key, fn, { passive: false });
  return () => {
    for (const [key, fn] of Object.entries(listeners)) surface.removeEventListener(key, fn);
  };
}

export function attachGraph(root, s, actions) {
  let surface, motion, detach;
  function dispose() {
    detach?.(); motion?.dispose();
    detach = motion = surface = null;
  }
  function sync() {
    const next = root.querySelector('.prb-surface');
    if (surface !== next) {
      dispose();
      if (!next) return;
      surface = next;
      motion = createMotion(surface, s, actions.move);
      detach = gestures(surface, motion, actions);
    }
    motion?.sync();
  }
  return {
    sync, dispose, scale: factor => motion?.scale(factor),
    fit: () => motion?.fit(), reset: () => motion?.sync(true), paint: () => motion?.schedule(),
    node: id => motion?.node(id), get nodes() { return motion?.order || []; },
    reveal: id => motion?.reveal(motion.node(id)),
  };
}
