/** 视图设置只保存在本机。当前图、画布位置与用户设置分别管理。 */
const KEY = 'omrs.problems.graph.v1';
export const defaults = Object.freeze({ numbers: true, shared: false, pin: false, size: 1, line: 1, preview: 'side' });

export function preferences(value) {
  const result = { ...defaults };
  for (const key of ['numbers', 'shared', 'pin']) if (typeof value?.[key] === 'boolean') result[key] = value[key];
  for (const key of ['size', 'line']) if (Number.isFinite(value?.[key])) result[key] = Math.max(0.6, Math.min(1.8, value[key]));
  if (value?.preview === 'float') result.preview = 'float';
  return result;
}
export function loadPreferences() {
  try { return preferences(JSON.parse(localStorage.getItem(KEY))); } catch { return preferences(); }
}
export function setPreference(s, key, value) {
  s.prefs = preferences({ ...s.prefs, [key]: value });
  try { localStorage.setItem(KEY, JSON.stringify(s.prefs)); } catch { /* 隐私模式仅在当前页面生效。 */ }
}

/** 只隐藏普通题，保留全部问题和正在查看的中心。 */
export function visibleGraph(data, shared) {
  if (!shared) return data;
  const questions = data.questions.filter(q => q.problem_count > 1 || q.question_id === data.center);
  const kept = new Set(questions.map(q => q.question_id));
  return { ...data, questions, links: data.links.filter(([, id]) => kept.has(id)) };
}

export function adjacent(links) {
  const pairs = new Map();
  const add = (id, other) => {
    if (!pairs.has(id)) pairs.set(id, new Set());
    pairs.get(id).add(other);
  };
  for (const [p, q] of links) { add(p, q); add(q, p); }
  return pairs;
}
export const ZOOM_MIN = 0.18, ZOOM_MAX = 12;
export const FIT = Object.freeze({ x: 0, y: 0, k: 1 });

/** 坐标相对于画布中心，缩放前后锚点在屏幕上保持不动。 */
export function zoomAt(z, factor, px, py) {
  const k = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, z.k * factor));
  const r = k / z.k;
  return { x: px - (px - z.x) * r, y: py - (py - z.y) * r, k };
}

export const centerY = height => height / 2 + (height < 350 ? 12 : 0);

export function projection(bounds, width, height, zoom, countBottom = 0) {
  // 超过 500 个问题时，范围提示会多占一行。适应画布时给它留出空间。
  const room = Math.max(height < 350 ? 94 : 100, Math.min(height / 2, countBottom * 2));
  const horizontal = Math.min(Math.max(1, width - 18) / bounds.w, 1.65);
  const vertical = Math.min(Math.max(1, height - room) / bounds.h, 1.65);
  const sx = Math.min(horizontal, vertical * 1.9) * zoom.k;
  const sy = Math.min(vertical, horizontal * 1.9) * zoom.k;
  return { sx, sy, scale: Math.sqrt(sx * sy), x: zoom.x + width / 2 - (bounds.x + bounds.w / 2) * sx,
    y: zoom.y + centerY(height) - (bounds.y + bounds.h / 2) * sy };
}
