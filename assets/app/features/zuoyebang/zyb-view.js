/** 作业帮工作区：取图后自动显示首题结果，勾选或画框后加入录入；后台生成草稿，在审核中心确认。 */
import { html, each } from '../../core/html.js';
import { button } from '../../ui/button.js';
import { filedrop } from '../../ui/filedrop.js';
import { ROLES, searchRegions, regionBounds, canRegenerate, regionKey, drawnKey, pickedCount, pickable } from './zyb-state.js';
import { serviceStatus } from '../../domain/zuoyebang-service.js';
import { candidateTitleHtml } from '../../domain/zuoyebang-title.js';
const action = (label, name, options = {}) => button({ label, action: `zuoyebang.zyb${name}`, ...options });
const pad = n => String(n).padStart(2, '0');
export const titleHtml = candidateTitleHtml;
const locked = s => !!s.busy && !['render', 'source'].includes(s.busy);
export const stageOf = s => (s.search || s.render ? 'result' : 'empty');
export const timeLabel = value => value ? new Date(value * 1000).toLocaleString('zh-CN', { hour12: false }) : '暂无记录';

export function roots() {
  return html`<div class="zyb-workspace" data-stage="empty">
    <header class="zyb-workspace-head"><div><h2>作业帮搜题</h2><p class="zyb-help">拍照、上传或粘贴试卷，勾选要录入的题；后台自动生成草稿，在审核中心确认后入库。</p></div>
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
  const short = s.service?.api_key_configured === false ? '未配置' : s.sessionError ? '连接失败' : s.session?.connected ? '已连接' : '待连接';
  return html`<button type="button" class="ui-btn zyb-account-trigger" data-action="zuoyebang.zybMenu" data-arg="toggle" aria-expanded="${String(!!s.accountPanel)}" aria-controls="zyb-account-panel" aria-label="作业帮服务 · ${short}"><span>服务 · ${short}</span><span aria-hidden="true">⌄</span></button>
    ${s.accountPanel ? html`<section id="zyb-account-panel" class="zyb-account-panel zyb-pane" aria-label="作业帮服务菜单">
      ${s.accountPanel === 'records' ? html`<div class="zyb-head">${action('返回服务菜单', 'Menu', { arg: 'main', variant: 'ghost' })}<h3>会话有效期记录</h3></div>${observationsView(observations)}` : html`
      <h3>作业帮官方服务</h3>
      ${s.service?.api_key_configured === false ? html`<p class="zyb-help">请打开服务设置，填写作业帮调用 Key 后再搜题。</p>` : s.sessionError ? html`<p class="zyb-error" role="alert">${s.sessionError}；连接失败不代表账号过期。${s.session ? '下面保留当前配置最近一次观察。' : '尚未取得当前配置的账号观察。'}</p>` : ''}
      <p class="zyb-help">${serviceStatus(s.session)}</p>
      <div class="zyb-account-actions">${action('打开服务设置', 'Settings')}${action('会话有效期记录', 'Menu', { arg: 'records' })}</div>`}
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
    <div class="zyb-actions">${action(s.drawing ? '完成画框' : '画框', 'Draw', { size: 'sm', icon: s.drawing ? 'check' : 'plus', pressed: s.drawing, disabled: !!s.busy || !!s.job || s.adjusting })}
    ${action(s.adjusting ? '完成调整' : '调整题框', 'Adjust', { size: 'sm', pressed: s.adjusting, disabled: !!s.busy || !!s.job || s.drawing || !regionBounds(s) })}</div></div>
    ${s.adjusting ? html`<p class="zyb-help">拖动当前题框或控制点调整范围，加入录入时按调整后的范围截取原图。</p>` : ''}
    ${s.drawing ? html`<p class="zyb-help">在原图上拖出漏识别的题目，画好的框会自动勾选；已有题框只作参照，在其上拖动也会画新框。</p>` : ''}`;
}
export function queueView(s) {
  if (!s.search) return html``;
  const rows = searchRegions(s), entered = Object.keys(s.entered).length, off = locked(s) || !!s.submitting;
  const pick = (key, label, enabled) => {
    const done = !!s.entered[key];
    return html`<label class="zyb-pick${done ? ' is-done' : ''}"><input type="checkbox" data-change="zuoyebang.zybCheck" data-arg="${key}" aria-label="${done ? `${label}已加入录入` : `勾选${label}`}"${s.picked[key] || done ? html` checked` : ''}${done || !enabled || off ? html` disabled` : ''}></label>`;
  };
  return html`<div class="zyb-question-queue" role="group" aria-label="试卷题目">${rows.map((row, i) => html`<span class="zyb-queue-item">${pick(regionKey(row.index), `第 ${pad(i + 1)} 题`, pickable(s, row.index))}${action(`${s.savedLocations[row.index] ? '✓ ' : ''}${pad(i + 1)}`, 'Region', { arg: row.index, pressed: row.index === s.region, disabled: locked(s) })}</span>`)}
    ${s.drawn.map((box, i) => html`<span class="zyb-queue-item">${pick(drawnKey(box.id), `画框 ${i + 1}`, true)}<span class="zyb-drawn-label">画框 ${i + 1}</span>${s.entered[drawnKey(box.id)] ? '' : action(`删除画框 ${i + 1}`, 'Undraw', { arg: box.id, icon: 'x', iconOnly: true, variant: 'ghost', size: 'sm', disabled: off })}</span>`)}</div>
    <p class="zyb-help">${rows.length || s.drawn.length ? `${[rows.length ? `共 ${rows.length} 道题` : '', s.drawn.length ? `画框 ${s.drawn.length} 个` : ''].filter(Boolean).join(' · ')}${entered ? ` · 已加入录入 ${entered} 道` : ''} · 勾选后加入录入，点题号查看结果` : '没有识别出题目位置，请点「画框」在原图上框出要录入的题。'}</p>
    ${rows.some(row => !regionBounds(s, row.index)) ? html`<p class="zyb-help">部分题目没有坐标，可通过题号查看结果。</p>` : ''}`;
}
export function candidatesView(s) {
  if (!s.search) return html``;
  const rows = searchRegions(s), position = rows.findIndex(row => row.index === s.region);
  const candidates = s.search.candidates.filter(candidate => Number(candidate.location) === s.region);
  const crop = s.render?.source_kind === 'crop', saved = s.savedLocations[s.region], entered = s.entered[regionKey(s.region)];
  const step = rows.length < 2 || locked(s);
  return html`<div class="zyb-qnav">${action('上一题', 'Prev', { icon: 'chevron-left', iconOnly: true, variant: 'ghost', disabled: step })}
      <h3>${position < 0 ? '搜索结果' : `第 ${pad(position + 1)} 题`}${rows.length ? html`<small>共 ${rows.length} 题</small>` : ''}</h3>
      ${action('下一题', 'Next', { icon: 'chevron-right', iconOnly: true, variant: 'ghost', disabled: step })}
      <span class="ui-badge${saved || entered ? ' ui-badge--success' : ''}">${saved ? '已在错题本' : entered ? '已加入录入' : candidates.length ? `${candidates.length} 个结果` : '无匹配结果'}</span></div>
    <div class="zyb-candidates" role="group" aria-label="选择搜索结果">${each(candidates, candidate => candidate.index, candidate => html`<button class="zyb-candidate${candidate.index === s.selected ? ' on' : ''}" type="button" data-action="zuoyebang.zybSelect" data-arg="${candidate.index}" aria-pressed="${candidate.index === s.selected}"${locked(s) ? html` disabled` : ''}>
      <strong>结果 ${candidates.indexOf(candidate) + 1}</strong><span class="zyb-candidate-title">${titleHtml(candidate.title)}</span></button>`)}
      ${!candidates.length && crop ? html`<span class="zyb-candidate zyb-candidate--source on"><strong>原图</strong><span class="zyb-candidate-title">按试卷截图保存的旧记录</span></span>` : ''}</div>
    ${candidates.length > 1 ? html`<p class="zyb-help">加入录入时使用当前选中的结果，审核中心也可以再换。</p>` : !candidates.length && s.region != null ? html`<p class="zyb-help">没有匹配结果；勾选后按原图截取录入，答案需在审核中心补充。</p>` : ''}
    ${Number.isInteger(s.selected) && !s.render && !s.busy && !s.job ? html`<div class="zyb-actions">${action('重试渲染', 'Render')}</div>` : ''}
    ${s.search.service ? html`<details class="zyb-origin"><summary>来源信息</summary><p class="zyb-help">${s.search.service.official_url ? '官方服务' : '历史搜题记录'}</p></details>` : ''}`;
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
  const nothing = s.search && !searchRegions(s).length;
  return html`<section class="zyb-preview-card${current ? ' is-current' : ''}" data-preview-role="${role}" aria-label="${title}预览">
    <div class="zyb-head"><h4>${title}</h4><div class="zyb-actions">${action('HTML', 'Html', { arg: role, pressed: s.showHtml && current, disabled: !s.render, size: 'sm', variant: 'ghost' })}${action('展开', 'Expand', { arg: role, icon: 'external', disabled: !image?.url, size: 'sm', variant: 'ghost' })}</div></div>
    <div class="zyb-viewport${s.zoom === 'actual' ? ' is-actual' : ''}" tabindex="0" aria-label="${title}长图">
      ${s.showHtml && current && image ? html`<pre class="zyb-code">${image.html || '无答案正文'}</pre>` : image?.url ? html`<img id="${current ? 'zyb-rendered-image' : `zyb-rendered-${role}`}" src="${image.url}" width="${image.width}" height="${image.height}" alt="后端生成的完整${title}渲染图">`
        : waiting ? html`<div class="zyb-empty" aria-busy="true"><div class="ui-skeleton"><span class="ui-skeleton__line"></span><span class="ui-skeleton__line"></span><span class="ui-skeleton__block"></span></div><strong>正在生成${title}…</strong></div>`
        : html`<div class="zyb-empty"><strong>${failed ? '预览未完成，可重试渲染' : image?.empty ? '这道题没有答案内容' : nothing ? '没有识别出题目' : unmatched ? '没有匹配结果' : '选择一个结果查看'}</strong><p>${image?.empty ? '录入后答案留空，可在审核中心补充。' : nothing ? '点「画框」在原图上框出要录入的题。' : unmatched ? '勾选这道题，会按原图截取录入。' : `${title}会完整显示在这里。`}</p></div>`}
    </div></section>`;
}
export function confirmView(s) {
  if (!s.search) return html``;
  const count = pickedCount(s), total = Object.keys(s.entered).length, key = regionKey(s.region);
  const current = s.region != null && pickable(s, s.region) && !s.entered[key];
  const all = searchRegions(s).filter(row => pickable(s, row.index) && !s.entered[regionKey(row.index)]);
  const everything = all.length > 0 && all.every(row => s.picked[regionKey(row.index)]);
  const off = !!s.busy || !!s.job || !!s.submitting;
  const hint = s.submitting ? '正在加入录入…' : count ? `已勾选 ${count} 道，后台会逐题生成草稿` : total ? `已加入录入 ${total} 道，可在审核中心确认` : '勾选题目后加入录入，后台生成草稿后在审核中心确认';
  return html`<div class="zyb-confirm-bar"><div class="zyb-confirm-text"><strong>${count ? `已勾选 ${count} 道` : total ? '已加入录入' : '选择要录入的题'}</strong><p class="zyb-help">${hint}</p></div>
    <div class="zyb-actions">${current ? action(s.picked[key] ? '取消勾选本题' : '勾选本题', 'PickCurrent', { icon: s.picked[key] ? 'x' : 'check', disabled: off }) : ''}
    ${all.length > 1 ? action(everything ? '全不选' : '全选', 'PickAll', { disabled: off }) : ''}
    ${total ? action('去审核中心', 'Review', { icon: 'arrow-right', variant: 'ghost' }) : ''}
    ${action(`加入录入（${count}）`, 'Submit', { icon: 'plus', variant: 'primary', size: 'lg', loading: !!s.submitting, disabled: off || !count })}</div></div>`;
}
export function historyView(s) {
  if (!s.history.length) return html`<p class="zyb-help">暂无渲染记录</p>`;
  return html`<ul class="zyb-history">${s.history.map(row => html`<li>${action(row.kind === 'search' ? `试卷 · ${row.region_count || 0} 个位置 / ${row.candidate_count || 0} 个候选` : row.candidate?.title || '图文题目', 'History', { arg: row.id, disabled: !!s.busy || row.status !== 'ready' })}<small>${timeLabel(row.created_at)} · ${row.status === 'ready' ? '已生成' : row.status === 'failed' ? row.error : '未完成'}</small></li>`)}</ul>`;
}
