/** 作业帮候选标题：图片只在显示层替换为占位符，不发图片请求；原文可逐字恢复。作业帮页与审核中心共用。 */
import { raw } from '../core/html.js';
import { renderMdInline } from './question/index.js';

/** 标题摘要只渲染文字与公式；图片缩写为占位符，HTML 由渲染器转义。 */
export const candidateTitleHtml = title => raw(renderMdInline(compactImages(title).value));
const IMAGE_START = /!\[\[|!\[(?:\\.|[^\]\\])*\]\(|<img(?=[\s/>])|data:image\/[a-z0-9.+-]+(?:;[^,\s"'<>]*)?,/gi;

function imageEnd(text, match) {
  const start = match.index + match[0].length;
  if (match[0] === '![[') {
    const end = text.indexOf(']]', start);
    return end < 0 ? -1 : end + 2;
  }
  if (/^data:/i.test(match[0])) {
    const tail = text.slice(start).search(/[\s"'<>\)\]]/);
    return tail < 0 ? text.length : start + tail;
  }
  const tag = /^<img/i.test(match[0]);
  let depth = 1, quote = '', angle = false;
  for (let i = start; i < text.length; i += 1) {
    const ch = text[i];
    if (!tag && ch === '\\') { i += 1; continue; }
    if (quote) { if (ch === quote) quote = ''; continue; }
    if (tag || /\s/.test(text[i - 1])) {
      if (ch === '"' || ch === "'") { quote = ch; continue; }
    }
    if (tag) { if (ch === '>') return i + 1; continue; }
    if (angle) { if (ch === '>') angle = false; continue; }
    if (ch === '<') angle = true;
    else if (ch === '(') depth += 1;
    else if (ch === ')' && --depth === 0) return i + 1;
  }
  // 兼容共享 Markdown 渲染器能识别的未配平图片地址，避免预览意外请求图片。
  const fallback = tag ? -1 : text.indexOf(')', start);
  return fallback < 0 ? -1 : fallback + 1;
}

export function compactImages(text = '') {
  const source = String(text), re = new RegExp(IMAGE_START.source, 'gi');
  const images = [];
  let value = '', last = 0, match, number = 0;
  while ((match = re.exec(source))) {
    const end = imageEnd(source, match);
    if (end < 0) continue;
    let token;
    do { number += 1; token = `[图片 ${number}]`; } while (source.includes(token));
    images.push({ token, source: source.slice(match.index, end) });
    value += source.slice(last, match.index) + token;
    last = end; re.lastIndex = end;
  }
  return { value: value + source.slice(last), images };
}

export function expandImages(value, images) {
  const byToken = new Map(images.map(image => [image.token, image.source]));
  return String(value).replace(/\[图片 \d+\]/g, token => byToken.get(token) ?? token);
}
