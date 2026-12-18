/**
 * AI 侧栏的上下文与唤起登记表（features 之间不能互相 import，各页经这里把「当前对象」交给 AI 侧栏）。
 * - provideAiContext(page, fn)：页面挂载时登记，fn() 返回 refs 数组 [{kind, id}]；返回注销函数，卸载时调用。
 *   复习调度页由本文件内置：当前选中的 Session。
 * - aiContextFor(page, extra)：侧栏打开或发送时取上下文 { page, refs }，没有引用时返回 null。kind 白名单与服务端一致。
 * - registerAsk(fn) / askAi(text, { refs, send })：侧栏登记唤起函数；其它页面的「AI 讲解」等就地动作调 askAi。
 * - setAiAvailable(on)：助手启用状态，同步到 <html data-ai="on|off">，CSS 据此隐藏 .ai-only 入口。
 * 不在这里调用模型；页面加载不触发任何 AI 请求。见 AI/frontend/assistant.md「AI 侧栏」。
 */
import { activeSessionId } from './sessions.js';

export const AI_REF_KINDS = Object.freeze({ question: '题目', session: '复习 Session', zuoyebang_render: '作业帮结果', filter: '题库筛选' });
export const AI_MAX_REFS = 20;
const providers = new Map([['schedule', () => (activeSessionId() ? [{ kind: 'session', id: activeSessionId() }] : [])]]);
const availability = new Set();
let asker = null;
let available = false;

/** 清洗引用：白名单 kind、单行 id（≤200 字）、去重、最多 20 条；与 omrs/agent/context.py 的校验一致。 */
export function cleanRefs(refs) {
  const out = [];
  const seen = new Set();
  for (const ref of Array.isArray(refs) ? refs : []) {
    const kind = String(ref?.kind || '');
    const id = String(ref?.id ?? '').trim();
    if (!AI_REF_KINDS[kind] || !id || id.length > 200 || /[\u0000-\u001f]/.test(id) || seen.has(`${kind}:${id}`)) continue;
    seen.add(`${kind}:${id}`);
    out.push({ kind, id });
    if (out.length >= AI_MAX_REFS) break;
  }
  return out;
}

export function provideAiContext(page, fn) {
  providers.set(page, fn);
  return () => { if (providers.get(page) === fn) providers.delete(page); };
}

export function aiContextFor(page, extra = []) {
  let own = [];
  try { own = providers.get(page)?.() || []; } catch (error) { console.error('[ai-context] 取页面上下文出错', error); }
  const refs = cleanRefs([...(extra || []), ...own]);
  return refs.length && /^[a-z][a-z0-9-]{0,31}$/.test(String(page || '')) ? { page, refs } : null;
}

/** 芯片文字：「题目 Q-001」「题库筛选 科目：数学」。 */
export const refLabel = ref => `${AI_REF_KINDS[ref.kind] || ref.kind} ${ref.id}`;

export function registerAsk(fn) {
  asker = fn;
  return () => { if (asker === fn) asker = null; };
}

/**
 * 打开 AI 侧栏；text 非空且 send 不为 false 时直接发送。fresh：当前对话已有内容时先新建对话（就地动作用）。
 * 助手未启用或侧栏未安装时返回 false。
 */
export function askAi(text = '', { refs = [], send = true, fresh = false, files } = {}) {
  if (!available || !asker) return false;
  return asker(String(text || ''), { refs: cleanRefs(refs), send: files ? false : send, fresh, ...(files ? { files } : {}) });
}

export const aiAvailable = () => available;
export function setAiAvailable(on, doc = globalThis.document) {
  available = !!on;
  doc?.documentElement?.setAttribute('data-ai', available ? 'on' : 'off');
  availability.forEach(fn => { try { fn(available); } catch (error) { console.error('[ai-context] 通知启用状态出错', error); } });
}
export function onAiAvailable(fn) {
  availability.add(fn);
  return () => availability.delete(fn);
}
