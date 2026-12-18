import { html } from '../../core/html.js';
import { icon } from '../../ui/icon.js';
import { filedrop } from '../../ui/filedrop.js';
import { button } from '../../ui/button.js';

export function disabledReason(status, cfg) {
  if (!status || !cfg) return '无法读取 AI 配置，请刷新重试。';
  if (!status.enabled) return 'AI 助手尚未开启，请先在设置中启用。';
  if (!status.configured) return `请配置 AI 助手的${status.missing?.join('、') || '模型'}。`;
  if (!status.faux && !cfg.agent_vision && !(cfg.ai_base_url && cfg.ai_api_key_configured && (cfg.ai_model_extract || cfg.ai_model))) {
    return '主模型不看图，请开启图片支持，或在「AI 识别」中配置转述模型。';
  }
  return '';
}

export function createRoots() {
  return html`<div id="create-app">
    <section class="crw-pane entry-main">
      <h2>${icon('sparkle')} AI 录入</h2>
      <p>选图后，在 AI 侧栏点发送。草稿可在审核中心核对后入库。</p>
      <div id="entry-guide">正在检查助手设置…</div>
      <p id="entry-notice" role="status"></p>
      <div id="entry-pending"></div>
      <p>外部 AI 也能通过 MCP 创建草稿。<a href="#/settings?section=access&focus=mcp">管理 MCP 密钥</a></p>
    </section>
    <h2>快速录入</h2><section id="ib-stage-quick"></section>
  </div>`;
}

export function entryView(reason) {
  const disabled = Boolean(reason);
  return html`${reason ? html`<p role="status">${reason} <a class="ui-btn ui-btn--primary" href="#/settings?section=assistant">去设置</a></p>` : ''}
    ${filedrop({ id: 'entry-images', title: '选择图片，或拖到这里', hint: '可直接粘贴截图，每次最多 6 张', accept: 'image/*', multiple: true, disabled })}
    <div class="entry-actions">
      <input id="entry-camera" type="file" accept="image/*" capture="environment" hidden${disabled ? html` disabled` : ''}>
      ${button({ arg: 'entry-photo', label: '拍照', icon: 'camera', disabled })}
      ${button({ arg: 'entry-paste', label: '粘贴图片', disabled })}
    </div>`;
}

export function pendingView(count, drafts = []) {
  return html`${button({ label: `待审核草稿 · ${count}`, action: 'create.review', variant: 'ghost', iconRight: 'arrow-right' })}
    ${drafts.slice(0, 3).map(draft => html`<button type="button" class="entry-item" data-action="create.review" data-arg="${draft.id}">
      ${draft.subject || '未填科目'} · ${draft.blocks?.find(b => b.section === '题目' && b.kind === 'text')?.text?.slice(0, 72) || draft.category || '图片草稿'}</button>`)}`;
}
