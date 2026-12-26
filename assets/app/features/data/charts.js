/**
 * 数据复盘的图。横向用百分比、纵向用像素，不设 viewBox：任何宽度下线宽、圆点和字号都不变形，也不用量容器。
 * 颜色由 data-tone 映射到 --chart-*；每根柱子可悬停看数值，读屏经 aria-label 读到完整序列。
 */
import { html, each } from '../../core/html.js';
import { pct, ticks } from './state.js';
import { STAGES } from './progress.js';

const r1 = value => Math.round(value * 10) / 10;
const r2 = value => Math.round(value * 100) / 100;
const AXIS = 24;

/** 三态横条：width 是整条占容器的百分比；非零段保底可见，准确数字由旁边的文字给出。 */
export function stackBar(counts, { width = 100, size = 'md' } = {}) {
  const total = counts.reduce((sum, n) => sum + n, 0);
  if (!total) return '';
  const parts = counts.map((value, i) => ({ value, tone: STAGES[i].tone, label: STAGES[i].label })).filter(part => part.value);
  const span = Math.max(1.2 * parts.length, width);
  const floor = Math.min(1 / parts.length, 1 / span);
  const raw = parts.map(part => Math.max(floor, part.value / total));
  const sum = raw.reduce((a, b) => a + b, 0);
  let x = 0;
  const drawn = parts.map((part, i) => { const from = x; x += raw[i] / sum * 100; return { ...part, from, width: x - from }; });
  return html`<svg class="dat-stack" data-size="${size}" width="${r2(span)}%" role="img" aria-label="${parts.map(part => `${part.label} ${part.value} 题`).join('，')}">
    ${drawn.map(part => html`<rect x="${r2(part.from)}%" y="0" width="${r2(part.width)}%" height="100%" class="dat-mark" data-tone="${part.tone}"><title>${part.label} ${part.value} 题</title></rect>`)}
    ${drawn.slice(1).map(part => html`<line x1="${r2(part.from)}%" x2="${r2(part.from)}%" y1="0" y2="100%" class="dat-gap"/>`)}
  </svg>`;
}

const grid = (values, y, format = String) => values.map(value => html`<line x1="0" x2="100%" y1="${y(value)}" y2="${y(value)}" class="dat-grid-line"/>
  <text x="-8" y="${r1(y(value) + 4)}" text-anchor="end" class="dat-axis">${format(value)}</text>`);

/** 柱顶圆角、底边贴基线：矩形向下多画 4px，由内层 svg 裁掉。分段自高向低叠画，段间留 2px 空隙。 */
function bar(parts, { center, width, y, base }) {
  let total = 0;
  const steps = parts.filter(([value]) => value > 0).map(([value, tone]) => { total += value; return { top: Math.min(y(total), base - 1.5), tone }; });
  steps.reverse();
  /* 相邻两段都够高才留空隙，否则空隙会盖掉只有一两题的薄段 */
  const tall = i => (steps[i + 1]?.top ?? base) - steps[i].top >= 5;
  return steps.map((step, i) => html`<rect x="${r2(center - width / 2)}%" width="${r2(width)}%" y="${r1(step.top)}" height="${r1(base - step.top + (i ? 0 : 4))}"${i ? '' : html` rx="4"`} class="dat-mark" data-tone="${step.tone}"/>${
    i && tall(i) && tall(i - 1) ? html`<rect x="${r2(center - width / 2)}%" width="${r2(width)}%" y="${r1(step.top - 1)}" height="2" class="dat-gap-fill"/>` : ''}`);
}

function chart({ label, height, marks, overlay = '' }) {
  return html`<figure class="dat-chart"><svg class="dat-svg" width="100%" height="${height + AXIS}" role="img" aria-label="${label}">${marks}${overlay}</svg></figure>`;
}
const slots = count => ({ step: 100 / count, center: i => (i + 0.5) * 100 / count });
const tick = (x, height, text, wide) => html`<text x="${r2(x)}%" y="${height + 18}" text-anchor="middle" class="dat-axis${wide ? ' dat-axis--wide' : ''}">${text}</text>`;
const hit = (i, step, height) => html`<rect x="${r2(i * step)}%" y="0" width="${r2(step)}%" height="${height}" class="dat-hit"/>`;

/** 分析页的柱图：rows = [{ key, label, parts: [[value, tone]…], title }]，只标最高的一根。 */
export function columnChart(rows, { label, thin = false, showTick = () => true } = {}) {
  const height = 116;
  const totals = rows.map(row => row.parts.reduce((sum, [value]) => sum + value, 0));
  const scale = ticks(Math.max(0, ...totals));
  const y = value => r1(height * (1 - value / scale.at(-1)));
  const { step, center } = slots(rows.length);
  const width = step * (thin ? 0.4 : 0.62);
  const peak = totals.indexOf(Math.max(...totals));
  return chart({ height, label: `${label}：${rows.map(row => row.title).join('；')}`, marks: html`${grid(scale, y)}
    <svg width="100%" height="${height}">${rows.map((row, i) => bar(row.parts, { center: center(i), width, y, base: height }))}</svg>
    ${each(rows, row => row.key, (row, i) => html`<g><title>${row.title}</title>${hit(i, step, height)}
      ${i === peak && totals[i] ? html`<text x="${r2(center(i))}%" y="${r1(y(totals[i]) - 5)}" text-anchor="middle" class="dat-value">${totals[i]}</text>` : ''}
      ${showTick(i, rows.length) ? tick(center(i), height, row.label) : ''}</g>`)}` });
}

/** 每周正确率（上）与练习次数（下）共用横轴，不用双纵轴；底色标出近 4 周。没练习的周折线断开。 */
export function weeklyChart(rows) {
  const top = 70, from = 98, height = 210;
  const { step, center } = slots(rows.length);
  const rates = rows.map(row => row.accuracy).filter(value => value != null);
  const low = Math.min(1, ...rates) < 0.4 ? 0 : 0.4;
  const rateY = value => r1(top * (1 - (value - low) / (1 - low)));
  const scale = ticks(Math.max(0, ...rows.map(row => row.reviews)), 2);
  const y = value => r1(from + (height - from) * (1 - value / scale.at(-1)));
  const last = rows.length - 1;
  const least = rates.length > 1 ? rows.findLastIndex(row => row.accuracy === Math.min(...rates)) : -1;
  const peak = rows.findIndex(row => row.reviews === Math.max(...rows.map(item => item.reviews)));
  const label = `每周练习：${rows.map(row => `${row.label} 起 ${row.reviews} 次${row.accuracy == null ? '' : `，正确率 ${pct(row.accuracy)}`}`).join('；')}`;
  return chart({ height, label, marks: html`
    <rect x="${r2((rows.length - 4) * step)}%" y="-14" width="${r2(4 * step)}%" height="${height + 14}" rx="6" class="dat-band"/>
    ${grid([low, (1 + low) / 2, 1], rateY, pct)}${grid(scale, y)}
    ${rows.slice(1).map((row, i) => (row.accuracy == null || rows[i].accuracy == null ? '' : html`<line x1="${r2(center(i))}%" y1="${rateY(rows[i].accuracy)}" x2="${r2(center(i + 1))}%" y2="${rateY(row.accuracy)}" class="dat-line"/>`))}
    <svg width="100%" height="${height}">${rows.map((row, i) => bar([[row.reviews, 'bar']], { center: center(i), width: step * 0.58, y, base: height }))}</svg>
    ${each(rows, row => row.key, (row, i) => html`<g><title>${row.label} 起的一周：练习 ${row.reviews} 次${row.accuracy == null ? '' : `，正确率 ${pct(row.accuracy)}`}</title>${hit(i, step, height)}
      ${row.accuracy == null ? '' : html`<circle cx="${r2(center(i))}%" cy="${rateY(row.accuracy)}" r="4.5" class="dat-dot"/>`}
      ${row.accuracy != null && (i === last || i === least) ? html`<text x="${r2(center(i))}%" y="${r1(rateY(row.accuracy) + (i === least && i !== last ? 19 : -10))}" text-anchor="middle" class="dat-value">${pct(row.accuracy)}</text>` : ''}
      ${row.reviews && (i === last || i === peak) ? html`<text x="${r2(center(i))}%" y="${r1(y(row.reviews) - 5)}" text-anchor="middle" class="dat-value">${row.reviews}</text>` : ''}
      ${tick(center(i), height, row.label, (last - i) % 3 !== 0)}</g>`)}` });
}

/** 未来 14 天到期：柱是到期题数（今天含逾期），虚线是每天预计练习量。 */
export function dueChart(days) {
  const height = 210;
  const { step, center } = slots(days.length);
  const scale = ticks(Math.max(0, ...days.flatMap(day => [day.due, day.cap])));
  const y = value => r1(height * (1 - value / scale.at(-1)));
  const runs = [];
  days.forEach((day, i) => { const run = runs.at(-1); if (run && run.cap === day.cap) run.to = i + 1; else runs.push({ cap: day.cap, from: i, to: i + 1 }); });
  const cap = value => Math.round(value * 10) / 10;
  const nameY = Math.min(...days.slice(-5).map(day => Math.min(y(day.cap), y(day.due)))) - 7;
  return chart({ height, label: `未来 ${days.length} 天到期：${days.map(day => `${day.label} ${day.due} 题，预计能练 ${cap(day.cap)} 题`).join('；')}`, marks: html`${grid(scale, y)}
    <svg width="100%" height="${height}">${days.map((day, i) => bar([[day.due, 'bar']], { center: center(i), width: step * 0.6, y, base: height }))}</svg>
    ${runs.map((run, i) => html`<line x1="${r2(run.from * step)}%" x2="${r2(run.to * step)}%" y1="${y(run.cap)}" y2="${y(run.cap)}" class="dat-cap"/>${
      i ? html`<line x1="${r2(run.from * step)}%" x2="${r2(run.from * step)}%" y1="${y(runs[i - 1].cap)}" y2="${y(run.cap)}" class="dat-cap"/>` : ''}`)}
    <text x="100%" y="${r1(nameY)}" text-anchor="end" class="dat-axis dat-axis--name">预计练习量</text>
    ${each(days, day => day.key, (day, i) => html`<g><title>${day.key}：${i ? '' : '含逾期共 '}${day.due} 题到期，预计能练 ${cap(day.cap)} 题</title>${hit(i, step, height)}
      ${i % 2 ? '' : tick(center(i), height, day.label, i % 4 !== 0)}</g>`)}` });
}
