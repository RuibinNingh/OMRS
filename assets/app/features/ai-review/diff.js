/** 修改前后原文的词级差异：中文按字、英文与数字按词、LaTeX 命令整体比较；纯函数，不渲染。 */
const TOKEN = /\\[A-Za-z]+|[A-Za-z0-9_.]+|\s+|[\s\S]/gu;
const MAX_CELLS = 400000;

export const tokenize = text => String(text ?? '').match(TOKEN) || [];

function merge(parts) {
  const out = [];
  for (const part of parts) {
    if (!part.text) continue;
    const last = out[out.length - 1];
    if (last && last.op === part.op) last.text += part.text;
    else out.push({ ...part });
  }
  return out;
}

/** 返回 [{ op: 'eq' | 'del' | 'ins', text }]；超长时只保留首尾相同部分，中间整体替换。 */
export const diffText = (before, after) => diffTokens(tokenize(before), tokenize(after));

/** 已切好的片段逐项比较；join 为 false 时保留片段边界，供整段比较。 */
export function diffTokens(a, b, { join = true } = {}) {
  let start = 0;
  while (start < a.length && start < b.length && a[start] === b[start]) start++;
  let endA = a.length, endB = b.length;
  while (endA > start && endB > start && a[endA - 1] === b[endB - 1]) { endA--; endB--; }
  const same = tokens => tokens.map(text => ({ op: 'eq', text }));
  const midA = a.slice(start, endA), midB = b.slice(start, endB);
  const middle = [];
  if (midA.length * midB.length > MAX_CELLS) {
    middle.push(...midA.map(text => ({ op: 'del', text })), ...midB.map(text => ({ op: 'ins', text })));
  } else {
    const n = midA.length, m = midB.length;
    const lcs = Array.from({ length: n + 1 }, () => new Uint32Array(m + 1));
    for (let i = n - 1; i >= 0; i--) {
      for (let j = m - 1; j >= 0; j--) {
        lcs[i][j] = midA[i] === midB[j] ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1]);
      }
    }
    let i = 0, j = 0;
    while (i < n || j < m) {
      if (i < n && j < m && midA[i] === midB[j]) { middle.push({ op: 'eq', text: midA[i] }); i++; j++; }
      else if (i < n && (j === m || lcs[i + 1][j] >= lcs[i][j + 1])) { middle.push({ op: 'del', text: midA[i] }); i++; }
      else { middle.push({ op: 'ins', text: midB[j] }); j++; }
    }
  }
  const parts = [...same(a.slice(0, start)), ...middle, ...same(a.slice(endA))];
  return join ? merge(parts) : parts;
}

/** 只有很少相同内容时，逐词差异比整段对照更难读。 */
export function diffUseful(parts) {
  const same = parts.filter(part => part.op === 'eq').reduce((sum, part) => sum + part.text.trim().length, 0);
  const total = parts.reduce((sum, part) => sum + part.text.trim().length, 0);
  return total > 0 && same / total >= 0.25;
}

/** 列表字段：保留、移除、新增三类，保持原顺序。 */
export function diffList(before, after) {
  const a = Array.isArray(before) ? before.map(String) : [], b = Array.isArray(after) ? after.map(String) : [];
  return [...a.map(text => ({ op: b.includes(text) ? 'eq' : 'del', text })), ...b.filter(text => !a.includes(text)).map(text => ({ op: 'ins', text }))];
}
