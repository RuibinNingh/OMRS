/** 图表模板。主要坐标轴使用 HTML，窄屏压缩绘图区时刻度文字仍保持字号。 */
import { html, each } from '../../core/html.js';
import { masteryTone } from './state.js';
import { formatMastery } from '../../core/format.js';

const WIDTH = 600;
const HEIGHT = 150;
const r1 = value => Math.round(value * 10) / 10;

export function smoothPath(points) {
  if (!points.length) return '';
  let path = `M ${points[0].x} ${points[0].y}`;
  for (let i = 1; i < points.length; i += 1) {
    const previous = points[i - 1];
    const current = points[i];
    const middle = r1((previous.x + current.x) / 2);
    path += ` C ${middle} ${previous.y}, ${middle} ${current.y}, ${current.x} ${current.y}`;
  }
  return path;
}

function countTicks(maximum) {
  const step = Math.max(1, Math.ceil(maximum / 4));
  const last = Math.max(1, Math.ceil(maximum / step));
  return Array.from({ length: last + 1 }, (_, i) => (last - i) * step);
}

function plot(variant, ticks, label, marks, dates) {
  const native = variant === 'scatter';
  const lines = ticks.map((_, i) => {
    const ratio = i / (ticks.length - 1);
    const y = native ? `${r1(ratio * 100)}%` : r1(ratio * HEIGHT);
    return html`<line x1="0" x2="${native ? '100%' : WIDTH}" y1="${y}" y2="${y}" class="dat-svg__grid"/>`;
  });
  return html`<figure class="dat-chart dat-chart--${variant}">
    <ol class="dat-chart__scale" aria-hidden="true">${ticks.map(tick => html`<li>${tick}</li>`)}</ol>
    <svg${native ? '' : html` viewBox="0 0 ${WIDTH} ${HEIGHT}" preserveAspectRatio="none"`} class="dat-svg" role="img" aria-label="${label}">
      ${lines}${marks}
    </svg>
    ${dates}
  </figure>`;
}

/** 每日练习趋势使用次数刻度；每一天的实际数据可悬停读取。 */
export function trendSvg(t) {
  const ticks = countTicks(t.max);
  const count = t.points.length;
  const points = t.points.map((point, i) => ({ ...point, x: r1(4 + i * (WIDTH - 8) / (count - 1 || 1)),
    y: r1(HEIGHT - point.value / ticks[0] * HEIGHT) }));
  const line = smoothPath(points);
  const area = points.length ? `${line} L ${points.at(-1).x} ${HEIGHT} L ${points[0].x} ${HEIGHT} Z` : '';
  const pitch = (WIDTH - 8) / (count - 1 || 1);
  const dates = points.filter((_, i) => i === 0 || i === count - 1 || i === Math.floor(count / 2));
  return plot('trend', ticks, `每日练习趋势：合计 ${t.total} 次，单日最高 ${t.max} 次`, html`
    <defs><linearGradient id="dat-trend-fill" x2="0%" y2="100%">
      <stop class="dat-trend__fill-start" offset="0%"/><stop class="dat-trend__fill-end" offset="100%"/>
    </linearGradient></defs>
    <path d="${area}" fill="url(#dat-trend-fill)" class="dat-trend__area"/><path d="${line}" class="dat-trend__line"/>
    ${each(points, point => point.date, (point, i) => {
      const from = i === 0 ? 0 : r1(point.x - pitch / 2);
      const to = i === count - 1 ? WIDTH : r1(point.x + pitch / 2);
      return html`<g><title>${point.date}：${point.value} 次</title>
        <rect x="${from}" y="0" width="${r1(to - from)}" height="${HEIGHT}" class="dat-svg__hit"/>
        ${point.value === t.max || i === count - 1 ? html`<circle cx="${point.x}" cy="${point.y}" r="4"
          class="${point.value === t.max ? 'dat-trend__peak' : 'dat-trend__dot'}"/>` : ''}
      </g>`;
    })}`, html`<ol class="dat-chart__dates" aria-hidden="true">${dates.map(point => html`<li>${point.date.slice(5).replace('-', '/')}</li>`)}</ol>`);
}

/** 科目雷达读取已练科目的平均掌握度。 */
export function radarSvg(subjects) {
  const w = 320, h = 228, cx = w / 2, cy = 111, r = 74;
  const angle = i => -Math.PI / 2 + (Math.PI * 2 * i / subjects.length);
  const point = (value, i) => ({ x: r1(cx + Math.cos(angle(i)) * r * value), y: r1(cy + Math.sin(angle(i)) * r * value) });
  const ring = level => subjects.map((_, i) => { const p = point(level, i); return `${p.x},${p.y}`; }).join(' ');
  const clamp = value => Math.max(0, Math.min(1, Number(value) || 0));
  const dots = subjects.map((s, i) => ({ s, p: point(clamp(s.avg_mastery), i) }));
  return html`<svg viewBox="0 0 ${w} ${h}" class="dat-svg dat-svg--radar" role="img" aria-label="各科平均掌握度">
    ${[0.25, 0.5, 0.75, 1].map(level => html`<polygon points="${ring(level)}" class="dat-svg__grid"/>`)}
    ${subjects.map((s, i) => {
      const end = point(1, i), label = point(1.17, i);
      const anchor = Math.abs(label.x - cx) < 8 ? 'middle' : label.x > cx ? 'start' : 'end';
      const chars = [...s.subject];
      const text = chars.length > 5 ? `${chars.slice(0, 5).join('')}…` : s.subject;
      return html`<line x1="${cx}" y1="${cy}" x2="${end.x}" y2="${end.y}" class="dat-svg__grid"/>
        <text x="${label.x}" y="${r1(label.y + 4)}" text-anchor="${anchor}" class="dat-svg__label"><title>${s.subject}</title>${text}</text>`;
    })}
    <polygon points="${dots.map(d => `${d.p.x},${d.p.y}`).join(' ')}" class="dat-radar__area"/>
    ${dots.map(({ s, p }) => html`<circle cx="${p.x}" cy="${p.y}" r="4.5" class="dat-svg__dot" data-tone="${masteryTone(s.avg_mastery)}"><title>${s.subject} · ${formatMastery(s.avg_mastery)}</title></circle>`)}
    <text x="${cx}" y="${h - 10}" text-anchor="middle">各科平均掌握度</text>
  </svg>`;
}

/** 难度 × 掌握度气泡。圆心对齐难度和掌握度档位中心。 */
export function scatterSvg(bins, bands = 5) {
  const band = b => `${Math.round(b * 100 / bands)}–${Math.round((b + 1) * 100 / bands)}%`;
  const levels = Array.from({ length: bands + 1 }, (_, i) => `${Math.round((bands - i) * 100 / bands)}%`);
  return plot('scatter', levels, '难度与掌握度分布', html`
    ${each(bins, bin => bin.key, bin => html`<circle cx="${(bin.d - 0.5) * 10}%"
      cy="${r1(100 - (bin.b + 0.5) * 100 / bands)}%"
      r="${r1(Math.max(4, Math.min(18, Math.sqrt(bin.count) * 3.2)))}" class="dat-scatter__bubble" data-tone="${masteryTone(bin.avg)}">
      <title>难度 ${bin.d} · 掌握度 ${band(bin.b)} · ${bin.count} 题（均 ${formatMastery(bin.avg)}）</title></circle>`)}`,
  html`<ol class="dat-chart__columns" aria-label="难度">${Array.from({ length: 10 }, (_, i) => html`<li>${i + 1}</li>`)}</ol>`);
}

/** 14 天负荷使用同一纵轴、不同颜色的并列柱。 */
export function loadForecastSvg(days) {
  if (!days?.length) return '';
  const ticks = countTicks(Math.max(1, ...days.flatMap(day => [day.due, day.cap])));
  const pitch = WIDTH / days.length;
  const bar = pitch / 3;
  function graph(value, x, kind) {
    const height = r1(value / ticks[0] * HEIGHT);
    return html`<rect class="dat-load__${kind}" x="${r1(x)}" y="${HEIGHT - height}" width="${r1(bar)}" height="${height}" rx="2"/>`;
  }
  return plot('forecast', ticks, '未来 14 天需复习题数和预计练习量',
    each(days, day => day.date, (day, i) => {
      const x = i * pitch;
      return html`<g><title>${day.date}：需复习 ${day.due} 题，预计练 ${day.cap} 题</title>
        ${graph(day.due, x + pitch / 6, 'due')}${graph(day.cap, x + pitch / 6 + bar, 'cap')}
        <rect x="${r1(x)}" y="0" width="${r1(pitch)}" height="${HEIGHT}" class="dat-svg__hit"/>
      </g>`;
    }),
    html`<ol class="dat-chart__columns" aria-hidden="true">${days.map((day, i) => {
      const show = i === 0 || i === days.length - 1 || (i % 4 === 0 && i < days.length - 2);
      return html`<li>${show ? day.date.slice(5).replace('-', '/') : ''}</li>`;
    })}</ol>`);
}
