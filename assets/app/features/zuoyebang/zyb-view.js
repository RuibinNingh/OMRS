/** 作业帮工作区：取图后自动显示首题结果，选好版本加入错题本，AI 识别结果须人工确认。 */
import { html, each, raw } from '../../core/html.js';
import { button } from '../../ui/button.js';
import { filedrop } from '../../ui/filedrop.js';
import { labelChips } from '../../domain/labels/index.js';
import { ROLES, searchRegions, regionBounds, canRegenerate } from './zyb-state.js';
import { panelUrl, serviceStatus } from '../../domain/zuoyebang-service.js';
import { textView, compactImages } from './zyb-text.js';
import { renderMdInline } from '../../domain/question/index.js';
const action = (label, name, options = {}) => button({ label, action: `zuoyebang.zyb${name}`, ...options });
const pad = n => String(n).padStart(2, '0');
// 结果摘要只渲染文字与公式；图片缩写为占位符，不发图片请求，HTML 由渲染器转义。
export const titleHtml = title => raw(renderMdInline(compactImages(title).value));
const locked = s => !!s.busy && !['render', 'source'].includes(s.busy);
export const stageOf = s => (s.search || s.render ? 'result' : 'empty');
export const timeLabel = value => value ? new Date(value * 1000).toLocaleString('zh-CN', { hour12: false }) : '暂无记录';

export function roots() {
  return html`<div class="zyb-workspace" data-stage="empty">
    <header class="zyb-workspace-head"><div><h2>作业帮搜题</h2><p class="zyb-help">拍照、上传或粘贴试卷，选好搜索结果后加入错题本。</p></div>
      <div class="zyb-head-tools"><div id="zyb-toolbar" class="zyb-actions" role="group" aria-label="更换试卷"></div><div id="zyb-account"></div></div></header>
    <div id="zyb-status" class="zyb-status" role="status" aria-live="polite"></div>
    <section class="zyb-source">
      <div class="zyb-pane zyb-input"><div class="zyb-head"><h3>试卷原图</h3><div id="zyb-source-modes" class="zyb-actions" role="group" aria-label="图片来源模式"></div></div>
        <div id="zyb-camera-source" class="zyb-camera" data-morph="skip"><video id="zyb-video" autoplay playsinline muted hidden aria-label="实时摄像头画面"></video><span id="zyb-camera-placeholder">摄像头未开启</span></div>
        <div id="zyb-upload"></div><div id="zyb-source-preview"></div>
        <div id="zyb-paper-tools"></div><div id="zyb-paper" class="zyb-paper" data-morph="skip"></div>
        <div id="zyb-queue"></div><div id="zyb-camera-controls"></div><div id="zyb-paste"></div>
      </div>
      <details class="zyb-pane ui-disclosure zyb-history-pane"><summary>搜索与录入记录</summary><div id="zyb-history"></div></details>
    </section>
    <section class="zyb-review zyb-pane" aria-label="搜索结果">
      <div id="zyb-candidates"></div><div id="zyb-preview"></div>
      <section id="zyb-confirm"></section><div id="zyb-result"></div>
    </section>
  </div>`;
}
export function toolbarView(s) {
  if (stageOf(s) !== 'result') return html``;
  const off = !!s.busy || !!s.job;
  return html`${action('拍照', 'Retake', { icon: 'eye', disabled: off })}${action('换一张', 'Pick', { icon: 'upload', disabled: off })}${action('粘贴', 'Paste', { icon: 'image', disabled: off })}`;
}
export function accountView(s) {
  const observations = s.session?.observations || {};
  const short = s.sessionError ? '连接失败' : s.session?.connected ? '已连接' : s.service?.api_key_configured === false ? '未配置' : '待连接';
  const panel = panelUrl(s.service);
  return html`<button type="button" class="ui-btn zyb-account-trigger" data-action="zuoyebang.zybMenu" data-arg="toggle" aria-expanded="${String(!!s.accountPanel)}" aria-controls="zyb-account-panel" aria-label="作业帮服务 · ${short}"><span>服务 · ${short}</span><span aria-hidden="true">⌄</span></button>
    ${s.accountPanel ? html`<section id="zyb-account-panel" class="zyb-account-panel zyb-pane" aria-label="作业帮服务菜单">
      ${s.accountPanel === 'records' ? html`<div class="zyb-head">${action('返回服务菜单', 'Menu', { arg: 'main', variant: 'ghost' })}<h3>会话有效期记录</h3></div>${observationsView(observations)}` : html`
      <h3>独立作业帮服务</h3><p class="zyb-help">${s.service?.mode === 'external' ? '外部网关' : '本地独立网关'} · ${s.service?.base_url || '请在设置中配置'}</p>
      ${s.sessionError ? html`<p class="zyb-error" role="alert">${s.sessionError}；连接失败不代表账号过期。${s.session ? '下面保留当前配置最近一次观察。' : '尚未取得当前配置的账号观察。'}</p>` : ''}
      <p class="zyb-help">${serviceStatus(s.session)}</p><p class="zyb-help">账号导入、扫码、刷新与密钥管理只在独立服务面板操作。</p>
      <div class="zyb-account-actions">${action('打开服务设置', 'Settings')}${panel ? html`<a class="ui-btn" href="${panel}" target="_blank" rel="noopener noreferrer">打开独立管理面板</a>` : ''}${action('会话有效期记录', 'Menu', { arg: 'records' })}</div>`}
    </section>` : ''}`;
}
function observationsView(observations) {
  return html`<div class="zyb-observations">
      <p class="zyb-help">未取得官方有效期；失效时间只能确定在最后成功与首次确认失效之间。</p>
      ${['account', 'signing'].map(name => { const part = observations[name] || {}; return html`<dl><dt>${name === 'account' ? '账号' : '签名'}最后成功</dt><dd>${timeLabel(part.last_success_at)}</dd><dt>首次确认失效</dt><dd>${timeLabel(part.first_invalid_at)}</dd></dl>`; })}
      <ul>${(observations.events || []).slice(-8).reverse().map(row => html`<li>${timeLabel(row.at)} · ${{ profile_import: '导入设备会话', login: '扫码登录', refresh: '刷新账号', verify: '检查账号', search: '搜题', qr_start: '创建二维码', qr_cancel: '取消扫码' }[row.event] || row.event} · ${{ ok: '成功', network: '网络故障', signing_session: '签名失效', login_required: '账号失效', protocol: '响应异常', upstream: '上游错误' }[row.kind] || row.kind}</li>`)}</ul>
    </div>`;
}
export function cameraView(s) {
  const active = s.camera.on || s.camera.pending, locked = !!s.busy || !!s.job, canSearch = !locked && s.session?.local_session_ready;
  // 选图后自动搜题；只有已选图（搜题中、服务未就绪或失败重试）时才显示手动按钮。
  if (s.sourceMode === 'upload') return s.file ? html`<div class="zyb-actions">${action('开始搜题', 'Search', { icon: 'search', variant: 'primary', loading: s.busy === 'search', disabled: !canSearch })}</div>` : html``;
  return html`<div class="zyb-actions">
    ${active ? action('拍照搜题', 'Capture', { icon: 'image', variant: 'primary', loading: s.busy === 'capture', disabled: !s.camera.on || locked })
      : s.file ? action('开始搜题', 'Search', { icon: 'search', variant: 'primary', loading: s.busy === 'search', disabled: !canSearch }) : ''}
    ${action(active ? '关闭摄像头' : s.file ? '重拍' : '打开摄像头', 'Camera', { icon: active ? 'x' : 'eye', variant: !active && !s.file ? 'primary' : 'default', disabled: locked })}
    </div><p class="zyb-help" role="status">${active || !s.file ? s.camera.message : '照片已保留，可与候选对照或重拍。'}</p>`;
}
export function sourceModesView(s) {
  return html`${action('摄像头', 'Source', { arg: 'camera', icon: 'eye', pressed: s.sourceMode === 'camera', disabled: s.busy === 'capture' })}
    ${action('上传图片', 'Source', { arg: 'upload', icon: 'upload', pressed: s.sourceMode === 'upload', disabled: s.busy === 'capture' })}`;
}
export function sourcePreviewView(s) {
  return !s.search?.image && s.fileUrl ? html`<img class="zyb-source-image" src="${s.fileUrl}" alt="当前搜题原图"><p class="zyb-help">${s.file?.name}</p>` : html``;
}
export function uploadView(s) {
  return filedrop({ id: 'zyb-image', title: s.file || s.search ? '更换搜题图片' : '选择或拖入试卷图片', hint: '选好后自动搜题 · JPG / PNG / WebP · 不超过 8 MB', accept: 'image/jpeg,image/png,image/webp', disabled: !!s.busy || !!s.job });
}
export function pasteView(s) {
  return html`<div class="zyb-actions">${action('粘贴图片', 'Paste', { icon: 'image', disabled: !!s.busy || !!s.job })}<span class="zyb-help">Ctrl / ⌘ + V</span></div>`;
}
export function paperToolsView(s) {
  if (!s.search?.image) return html``;
  return html`<div class="zyb-head"><label class="zyb-check"><input type="checkbox" data-change="zuoyebang.zybBoxes"${s.showBoxes ? html` checked` : ''}>显示题框</label>
    ${action(s.adjusting ? '完成调整' : '调整题框', 'Adjust', { size: 'sm', pressed: s.adjusting, disabled: !!s.busy || !!s.job || !regionBounds(s) })}</div>
    ${s.adjusting ? html`<p class="zyb-help">拖动当前题框或控制点调整范围，再选择「保留原题图片」。</p>` : ''}`;
}
export function queueView(s) {
  if (!s.search) return html``;
  const rows = searchRegions(s), saved = Object.keys(s.savedLocations).length;
  return html`<div class="zyb-question-queue" role="group" aria-label="试卷题目">${rows.map((row, i) => action(`${s.savedLocations[row.index] ? '✓ ' : ''}${pad(i + 1)}`, 'Region', { arg: row.index, pressed: row.index === s.region, disabled: locked(s) }))}</div>
    <p class="zyb-help">${rows.length ? `共 ${rows.length} 道题${saved ? ` · 已加入 ${saved} 道` : ''} · 点题框或题号切换` : '没有识别出题目位置，可按整张原图加入错题本。'}</p>
    ${rows.some(row => !regionBounds(s, row.index)) ? html`<p class="zyb-help">部分题目没有坐标，可通过题号查看结果。</p>` : ''}`;
}
export function candidatesView(s) {
  if (!s.search) return html``;
  const rows = searchRegions(s), position = rows.findIndex(row => row.index === s.region);
  const candidates = s.search.candidates.filter(candidate => Number(candidate.location) === s.region);
  const crop = s.render?.source_kind === 'crop', saved = s.savedLocations[s.region];
  const step = rows.length < 2 || locked(s);
  return html`<div class="zyb-qnav">${action('上一题', 'Prev', { icon: 'chevron-left', iconOnly: true, variant: 'ghost', disabled: step })}
      <h3>${position < 0 ? '搜索结果' : `第 ${pad(position + 1)} 题`}${rows.length ? html`<small>共 ${rows.length} 题</small>` : ''}</h3>
      ${action('下一题', 'Next', { icon: 'chevron-right', iconOnly: true, variant: 'ghost', disabled: step })}
      <span class="ui-badge${saved ? ' ui-badge--success' : ''}">${saved ? '已加入错题本' : candidates.length ? `${candidates.length} 个结果` : '无匹配结果'}</span></div>
    <div class="zyb-candidates" role="group" aria-label="选择搜索结果">${each(candidates, candidate => candidate.index, candidate => html`<button class="zyb-candidate${candidate.index === s.selected ? ' on' : ''}" type="button" data-action="zuoyebang.zybSelect" data-arg="${candidate.index}" aria-pressed="${candidate.index === s.selected}"${locked(s) ? html` disabled` : ''}>
      <strong>结果 ${candidates.indexOf(candidate) + 1}</strong><span class="zyb-candidate-title">${titleHtml(candidate.title)}</span></button>`)}
      ${s.search.image ? html`<button class="zyb-candidate zyb-candidate--source${crop ? ' on' : ''}" type="button" data-action="zuoyebang.zybKeep" aria-pressed="${crop}"${s.busy || s.job || (s.region != null && !regionBounds(s)) ? html` disabled` : ''}><strong>原图</strong><span class="zyb-candidate-title">${candidates.length ? '结果都不对时，按试卷截图加入' : '没有匹配结果，按试卷截图加入'}</span></button>` : ''}</div>
    ${Number.isInteger(s.selected) && !s.render && !s.busy && !s.job ? html`<div class="zyb-actions">${action('重试渲染', 'Render')}</div>` : ''}
    ${s.search.service ? html`<details class="zyb-origin"><summary>来源信息</summary><p class="zyb-help">${s.search.service.mode === 'external' ? '外部' : '本地独立'}网关 · ${s.search.service.base_url}</p></details>` : ''}`;
}
export function previewView(s) {
  if (!s.search && !s.render) return html``;
  const record = s.render, image = record?.images?.[s.role];
  const failed = s.error && Number.isInteger(s.selected) && !record && !s.busy;
  return html`<div class="zyb-preview-tabs zyb-actions" role="group" aria-label="显示内容">${action('题目', 'Role', { arg: 'question', pressed: s.role === 'question', disabled: !record })}${action('答案与解析', 'Role', { arg: 'answer', pressed: s.role === 'answer', disabled: !record })}</div>
    ${canRegenerate(s) ? html`<div class="zyb-actions">${action('重新生成手机版', 'Regenerate', { disabled: !!s.busy || !!s.job })}<span class="zyb-help">保留人工编辑，无需重新搜题。</span></div>` : ''}
    <div class="zyb-preview-pair">${ROLES.map(role => previewSection(s, role, failed))}</div>
    ${record ? html`<div class="zyb-render-footer"><span>${record.source_kind === 'crop' ? '按试卷原图像素截取' : record.layout ? '手机宽度排版 · 完整高清长图' : '完整题干、公式与附图'}</span><div class="zyb-actions" role="group" aria-label="预览比例">${action('适应宽度', 'Zoom', { arg: 'fit', pressed: s.zoom === 'fit', size: 'sm' })}${action('100%', 'Zoom', { arg: 'actual', pressed: s.zoom === 'actual', size: 'sm' })}</div></div>
    <details class="ui-disclosure zyb-render-log"><summary>本次渲染记录</summary><dl><dt>生成时间</dt><dd>${timeLabel(record.completed_at)}</dd><dt>渲染器</dt><dd>Chromium ${record.browser || ''} · ${record.engine || '既有记录'}</dd><dt>原始附图</dt><dd>${record.source_images} 张，已本地化</dd><dt>图片指纹</dt><dd>${image?.sha256 || '无答案图片'}</dd></dl></details>` : ''}`;
}
function previewSection(s, role, failed) {
  const image = s.render?.images?.[role], current = s.role === role, title = role === 'question' ? '题目' : '答案与解析';
  const waiting = ['render', 'source'].includes(s.busy) || ['render', 'source'].includes(s.job?.type);
  const unmatched = s.search && !(s.search.candidates || []).some(candidate => Number(candidate.location) === s.region);
  return html`<section class="zyb-preview-card${current ? ' is-current' : ''}" data-preview-role="${role}" aria-label="${title}预览">
    <div class="zyb-head"><h4>${title}</h4><div class="zyb-actions">${action('HTML', 'Html', { arg: role, pressed: s.showHtml && current, disabled: !s.render, size: 'sm', variant: 'ghost' })}${action('展开', 'Expand', { arg: role, icon: 'external', disabled: !image?.url, size: 'sm', variant: 'ghost' })}</div></div>
    <div class="zyb-viewport${s.zoom === 'actual' ? ' is-actual' : ''}" tabindex="0" aria-label="${title}长图">
      ${s.showHtml && current && image ? html`<pre class="zyb-code">${image.html || '无答案正文'}</pre>` : image?.url ? html`<img id="${current ? 'zyb-rendered-image' : `zyb-rendered-${role}`}" src="${image.url}" width="${image.width}" height="${image.height}" alt="后端生成的完整${title}渲染图">`
        : waiting ? html`<div class="zyb-empty" aria-busy="true"><div class="ui-skeleton"><span class="ui-skeleton__line"></span><span class="ui-skeleton__line"></span><span class="ui-skeleton__block"></span></div><strong>正在生成${title}…</strong></div>`
        : html`<div class="zyb-empty"><strong>${failed ? '预览未完成，可重试渲染' : image?.empty ? '这道题没有答案内容' : unmatched ? '没有匹配结果' : '选择一个结果查看'}</strong><p>${image?.empty ? '加入错题本时答案留空。' : unmatched ? '可以选择「原图」按试卷截图加入。' : `${title}会完整显示在这里。`}</p></div>`}
    </div></section>`;
}
export function confirmView(s) {
  if (!s.render) return html``;
  const extracting = s.busy === 'extract' || s.job?.type === 'extract';
  const started = s.dirty || Object.keys(s.render.extraction || {}).length || extracting;
  const candidates = s.search?.candidates.filter(candidate => Number(candidate.location) === s.region) || [];
  const at = candidates.findIndex(candidate => candidate.index === s.selected);
  const title = s.result ? '已加入错题本' : s.render.source_kind === 'crop' ? '按原图截取' : at >= 0 ? `结果 ${at + 1}` : '当前结果';
  const hint = s.result ? `${s.result.uid} · 可查看保存的内容` : extracting ? 'AI 正在识别，完成后请确认结果' : started ? 'AI 识别结果待你确认，确认后才保存' : '加入后 AI 会识别文字与公式，确认后才保存';
  return html`<div class="zyb-confirm-bar${s.result ? ' is-done' : ''}"><div class="zyb-confirm-text"><strong>${title}</strong><p class="zyb-help">${hint}</p></div>
    <div class="zyb-actions">${s.result && searchRegions(s).length > 1 ? action('继续下一题', 'Next', { iconRight: 'arrow-right' }) : ''}
    ${action(s.result ? '查看已加入的内容' : started ? '确认 AI 识别结果' : '加入错题本', 'Review', { icon: s.result ? 'check' : started ? 'sparkle' : 'plus', variant: s.result ? 'default' : 'primary', size: 'lg', disabled: !!s.busy && !['extract', 'render'].includes(s.busy) })}</div></div>`;
}
export function editorView(s) {
  if (!s.render) return html``;
  const f = s.form, submitted = !!s.result, locked = submitted || s.busy === 'commit';
  return html`<div class="zyb-editor-intro"><h3>AI 识别结果</h3><p class="zyb-help">请对照原图检查文字与公式，可直接修改；含图形的内容建议保留原图。</p></div>
    <div class="zyb-editor-sections">${ROLES.map(role => { const section = s.sections[role]; return html`<div class="zyb-section" data-key="section-${role}"><div class="zyb-head"><strong>${role === 'question' ? '题目' : '答案与解析'}${aiBadge(s, role)}</strong><div class="zyb-actions">${section.mode !== 'none' ? [action('保留图片', 'Mode', { arg: `${role}:image`, pressed: section.mode === 'image', disabled: locked }), action('使用文本', 'Mode', { arg: `${role}:text`, pressed: section.mode === 'text', disabled: locked })] : '无答案'}</div></div><p class="zyb-help">${section.reason}</p>
      ${section.mode === 'text' ? textView(section, role, locked) : s.render.images[role]?.url ? html`<div class="zyb-section-image"><img src="${s.render.images[role].url}" alt="${role === 'question' ? '题目' : '答案'}原图" width="${s.render.images[role].width}" height="${s.render.images[role].height}"></div>` : ''}
      ${s.render.images[role]?.url ? action('对照原图', 'Expand', { arg: role, icon: 'external', variant: 'ghost', size: 'sm' }) : ''}</div>`; })}</div>
    <div class="zyb-editor-intro"><h3>题目信息</h3><p class="zyb-help">科目和分类由 AI 建议，已有填写会保留。</p></div>
    <div class="zyb-fields"><label class="zyb-field">科目 *<input class="ui-input" data-zyb-field="subject" data-combobox="subject" value="${f.subject}" autocomplete="off"${locked ? html` disabled` : ''}></label><label class="zyb-field">分类 *<input class="ui-input" data-zyb-field="category" data-combobox="category" value="${f.category}" autocomplete="off"${locked ? html` disabled` : ''}></label>
      <label class="zyb-field">难度（1–10）<input class="ui-input" type="number" min="1" max="10" data-zyb-field="difficulty" value="${f.difficulty}"${locked ? html` disabled` : ''}></label><label class="zyb-field">相关知识点<input class="ui-input" data-zyb-field="related" data-combobox="tags" value="${f.related}" placeholder="逗号分隔"${locked ? html` disabled` : ''}></label></div>
    <label class="zyb-field">错因 · 可选<textarea class="ui-textarea" rows="2" data-zyb-field="cause"${locked ? html` disabled` : ''}>${f.cause}</textarea></label><div class="zyb-actions">${labelChips(s.labels)}${action('添加标记', 'Labels', { icon: 'plus', disabled: locked })}</div>
    `;
}
function aiBadge(s, role) {
  const part = s.render?.extraction?.[role], section = s.sections[role];
  if (section.mode === 'none') return html` <span class="ui-badge">无答案</span>`;
  if (!part) return html` <span class="ui-badge">未识别</span>`;
  if (part.status === 'failed') return html` <span class="ui-badge ui-badge--danger">AI 识别失败</span>`;
  return html` <span class="ui-badge ui-badge--accent">AI · ${part.mode === 'text' ? '已转文字' : '建议保留原图'}</span>`;
}
export function historyView(s) {
  if (!s.history.length) return html`<p class="zyb-help">暂无渲染记录</p>`;
  return html`<ul class="zyb-history">${s.history.map(row => html`<li>${action(row.kind === 'search' ? `试卷 · ${row.region_count || 0} 个位置 / ${row.candidate_count || 0} 个候选` : row.candidate?.title || '图文题目', 'History', { arg: row.id, disabled: !!s.busy || row.status !== 'ready' })}<small>${timeLabel(row.created_at)} · ${row.status === 'ready' ? '已生成' : row.status === 'failed' ? row.error : '未完成'}</small></li>`)}</ul>`;
}
export function resultView(s) {
  return s.result ? html`<div class="zyb-result" role="status"><strong>${s.result.uid} 已加入错题本</strong><span>${s.result.file_path}</span><div class="zyb-actions">${action('加入展示板', 'Board', { icon: 'plus' })}${action('在题目库查看', 'Open')}</div></div>` : html``;
}
