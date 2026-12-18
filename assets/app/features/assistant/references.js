/** 助手引用芯片与侧栏状态，用业务日期判断到期。 */
import { escape } from '../../core/html.js';
import { get } from '../../core/api.js';
import { businessToday, dayKey } from '../../core/date.js';
import { itemsNow } from '../../domain/data.js';
import { setAiAvailable } from '../../domain/ai-context.js';

const today = () => dayKey(businessToday());
export function refRenderer(code) {
  const item = itemsNow().find(i => i.uid === code);
  if (item) {
    const tone = item.suspended ? 'off' : item.is_leech ? 'leech' : item.due_date && item.due_date <= today() ? 'due' : 'ok';
    return `<button type="button" class="ast-ref" data-action="assistant.openQ" data-arg="${escape(code)}"><i class="ast-ref__dot is-${tone}"></i>${escape(code)}</button>`;
  }
  if (/^(EXP|SES|FIXTURE)-[\w-]+$/.test(code)) return `<button type="button" class="ast-ref" data-action="assistant.openSession" data-arg="${escape(code)}">${escape(code)}</button>`;
  if (/^CMT-\d{6}$/.test(code)) return `<span class="ast-ref ast-ref--commit">${escape(code)}</span>`;
  return `<code>${escape(code)}</code>`;
}
/**
 * AI 入口状态：按 /api/agent/status 设置 <html data-ai="on|off">（未启用时 .ai-only 入口隐藏，见 domain/ai-context.js）；
 * 运行中给带 data-ai-status 的入口（顶栏 AI 按钮、手机底栏 AI 键）加活动点，等确认时加警示角标。返回状态。
 */
export async function syncAssistantNav(doc = document, status) {
  const st = status || (await get('/api/agent/status')).data;
  if (!st) return null;
  if ('enabled' in st) setAiAvailable(!!st.enabled, doc);
  const active = (st.active || [])[0];
  doc.querySelectorAll('[data-ai-status]').forEach(el => {
    el.classList.toggle('is-live', !!active);
    el.classList.toggle('is-waiting', active?.status === 'waiting');
  });
  return st;
}
