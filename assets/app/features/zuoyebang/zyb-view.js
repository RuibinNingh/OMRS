/** 作业帮工作区视图：取图后左原卷、右识别结果；手机切换「原卷 / 识别结果」，次要操作收进菜单，底部只留录入条。 */
import { html } from '../../core/html.js';
import { button } from '../../ui/button.js';
import { icon } from '../../ui/icon.js';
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
/** 服务状态短语，页头圆点与手机「更多」菜单共用。 */
export const serviceShort = s => s.service?.api_key_configured === false ? '未配置' : s.sessionError ? '连接失败' : s.session?.connected ? '已连接' : '待连接';
const serviceTone = s => s.service?.api_key_configured === false ? 'warn' : s.sessionError ? 'bad' : s.session?.connected ? 'ok' : 'idle';

export function roots() {
  return html`<div class="zyb-workspace" data-stage="empty">
    <header class="zyb-workspace-head">
      <div class="zyb-title"><h2>作业帮搜题</h2><div id="zyb-account"></div></div>
      <div class="zyb-head-tools"><div id="zyb-mobile-view"></div><div id="zyb-toolbar" class="zyb-actions" role="group" aria-label="试卷与记录"></div></div>
      <p class="zyb-help zyb-intro">拍照、上传或粘贴试卷，勾选要录入的题；后台自动生成草稿，在审核中心确认后入库。</p>
    </header>
    <div id="zyb-status" class="zyb-status" role="status" aria-live="polite"></div>
    <section class="zyb-source">
      <div class="zyb-pane zyb-input"><div class="zyb-head zyb-input-head"><h3>试卷原图</h3><div id="zyb-source-modes" class="zyb-actions" role="group" aria-label="图片来源模式"></div></div>
        <div id="zyb-camera-source" class="zyb-camera" data-morph="skip"><video id="zyb-video" autoplay playsinline muted hidden aria-label="实时摄像头画面"></video><span id="zyb-camera-placeholder">摄像头未开启</span></div>
        <div id="zyb-upload"></div><div id="zyb-source-preview"></div>
        <div id="zyb-paper-tools"></div>
        <div class="zyb-paper-wrap"><div id="zyb-paper" class="zyb-paper" data-morph="skip"></div><div id="zyb-badges" class="zyb-badges"></div></div>
        <div id="zyb-queue"></div><div id="zyb-camera-controls"></div><div id="zyb-paste"></div>
      </div>
      <details class="zyb-pane ui-disclosure zyb-history-pane"><summary>搜索与录入记录</summary><div id="zyb-history"></div></details>
    </section>
    <section class="zyb-review zyb-pane" aria-label="识别结果">
      <div id="zyb-candidates"></div><div id="zyb-preview"></div>
      <section id="zyb-confirm"></section><div id="zyb-result"></div>
    </section>
  </div>`;
}
/** 有结果后的页头操作：桌面「记录」「换图」，手机只留一个「更多」。 */
export function toolbarView(s) {
  if (stageOf(s) !== 'result') return html``;
  const off = !!s.busy || !!s.job;
  return html`<span class="zyb-desk-only zyb-actions">${action('记录', 'Tools', { arg: 'history', icon: 'clock', variant: 'ghost' })}${action('换图', 'Tools', { arg: 'source', icon: 'image', iconRight: 'chevron-down', disabled: off })}</span>
    <span class="zyb-phone-only">${action('更多操作', 'Tools', { arg: 'more', icon: 'more-h', iconOnly: true })}</span>`;
}
/** 手机结果页的「原卷 / 识别结果」切换。 */
export function mobileView(s, page) {
  if (stageOf(s) !== 'result') return html``;
  const count = s.search ? searchRegions(s).length + s.drawn.length : 0;
  const tab = (value, label, extra = '') => html`<button type="button" data-action="zuoyebang.zybMobileView" data-arg="${value}" aria-pressed="${String(page === value)}"${value === 'source' && !s.search?.image ? html` disabled` : ''}>${label}${extra}</button>`;
  return html`<div class="zyb-switch" role="group" aria-label="切换原卷与识别结果">${tab('source', '原卷', count ? html`<small>${count}</small>` : '')}${tab('review', '识别结果')}</div>`;
}
export function accountView(s) {
  const observations = s.session?.observations || {}, short = serviceShort(s);
  return html`<button type="button" class="zyb-account-trigger is-${serviceTone(s)}" data-action="zuoyebang.zybMenu" data-arg="toggle" aria-expanded="${String(!!s.accountPanel)}" aria-controls="zyb-account-panel" aria-label="作业帮服务 · ${short}"><span class="zyb-dot" aria-hidden="true"></span><span>服务${short}</span></button>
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
/** 原卷卡片头：题数与已选数、显示题框、调整当前题框、画框。 */
export function paperToolsView(s) {
  if (!s.search?.image) return html``;
  const total = searchRegions(s).length + s.drawn.length, count = pickedCount(s), off = !!s.busy || !!s.job;
  return html`<div class="zyb-head zyb-paper-head"><h3>原卷<small>${total ? `${total} 题` : '未识别出题目'}${count ? ` · 已选 ${count}` : ''}</small></h3>
    <div class="zyb-actions">${action('显示题框', 'Boxes', { icon: s.showBoxes ? 'eye' : 'eye-off', iconOnly: true, variant: 'ghost', size: 'sm', pressed: s.showBoxes, disabled: s.drawing || s.adjusting })}
    ${regionBounds(s) || s.adjusting ? action(s.adjusting ? '完成调整' : '调整题框', 'Adjust', { size: 'sm', variant: s.adjusting ? 'primary' : 'ghost', icon: s.adjusting ? 'check' : 'edit', pressed: s.adjusting, disabled: off || s.drawing }) : ''}
    ${action(s.drawing ? '完成画框' : '画框', 'Draw', { size: 'sm', variant: s.drawing ? 'primary' : 'ghost', icon: s.drawing ? 'check' : 'plus', pressed: s.drawing, disabled: off || s.adjusting })}</div></div>
    ${s.adjusting ? html`<p class="zyb-help">拖动当前题框或控制点调整范围，加入录入时按调整后的范围截取原图。</p>` : ''}
    ${s.drawing ? html`<p class="zyb-help">在原图上拖出漏识别的题目，画好的框会自动勾选；已有题框只作参照，在其上拖动也会画新框。</p>` : ''}`;
}
/** 题框左上角的序号即勾选框：蓝底为已选，✓ 为已加入录入；位置由控制器按 data-x / data-y 写入。 */
export function badgesView(s) {
  const image = s.search?.image;
  if (!image || !s.showBoxes || s.drawing || s.camera.on || s.camera.pending) return html``;
  const off = locked(s) || !!s.submitting;
  return html`${searchRegions(s).map((row, i) => {
    const box = regionBounds(s, row.index);
    if (!box) return '';
    const key = regionKey(row.index), done = !!s.entered[key], on = done || !!s.picked[key];
    return html`<label class="zyb-badge${on ? ' is-on' : ''}${done ? ' is-done' : ''}${row.index === s.region ? ' is-current' : ''}" data-x="${(box.x / image.width * 100).toFixed(3)}" data-y="${(box.y / image.height * 100).toFixed(3)}"><input type="checkbox" data-change="zuoyebang.zybCheck" data-arg="${key}" aria-label="${done ? `第 ${pad(i + 1)} 题已加入录入` : `勾选第 ${pad(i + 1)} 题`}"${on ? html` checked` : ''}${done || !pickable(s, row.index) || off ? html` disabled` : ''}><span aria-hidden="true">${done ? '✓' : i + 1}</span></label>`;
  })}`;
}
/** 原卷下方：手动画框列表与一行提示；自动题框不再重复列出题号。 */
export function queueView(s) {
  if (!s.search) return html``;
  const rows = searchRegions(s), entered = Object.keys(s.entered).length, off = locked(s) || !!s.submitting;
  const boxed = s.showBoxes && !s.drawing && !s.adjusting && rows.some(row => regionBounds(s, row.index));
  const tips = [boxed ? '点序号勾选，点题框查看识别结果' : '', entered ? `已加入录入 ${entered} 道` : ''].filter(Boolean);
  return html`${s.drawn.length ? html`<div class="zyb-question-queue" role="group" aria-label="手动画框">${s.drawn.map((box, i) => {
      const key = drawnKey(box.id), done = !!s.entered[key];
      return html`<span class="zyb-queue-item"><label class="zyb-pick${done ? ' is-done' : ''}"><input type="checkbox" data-change="zuoyebang.zybCheck" data-arg="${key}" aria-label="${done ? `画框 ${i + 1}已加入录入` : `勾选画框 ${i + 1}`}"${s.picked[key] || done ? html` checked` : ''}${done || off ? html` disabled` : ''}><span class="zyb-drawn-label">画框 ${i + 1}</span></label>${done ? '' : action(`删除画框 ${i + 1}`, 'Undraw', { arg: box.id, icon: 'x', iconOnly: true, variant: 'ghost', size: 'sm', disabled: off })}</span>`;
    })}</div>` : ''}
    ${rows.length || s.drawn.length ? (tips.length ? html`<p class="zyb-help">${tips.join(' · ')}</p>` : '') : html`<p class="zyb-help">没有识别出题目位置，请点「画框」在原图上框出要录入的题。</p>`}
    ${rows.some(row => !regionBounds(s, row.index)) ? html`<p class="zyb-help">部分题目没有坐标，可在识别结果里切题查看并勾选。</p>` : ''}`;
}
/** 识别结果头：题号导航、结果切换、状态徽标与「更多」。 */
export function candidatesView(s) {
  if (!s.search) return html``;
  const rows = searchRegions(s), position = rows.findIndex(row => row.index === s.region);
  const candidates = s.search.candidates.filter(candidate => Number(candidate.location) === s.region);
  const crop = s.render?.source_kind === 'crop', saved = s.savedLocations[s.region], entered = s.entered[regionKey(s.region)];
  const step = rows.length < 2 || locked(s);
  const badge = saved ? '已在错题本' : entered ? '已加入录入' : !candidates.length && s.region != null ? (crop ? '原图' : '无匹配结果') : '';
  return html`<div class="zyb-result-head"${Number.isInteger(s.selected) ? html` data-selected="${s.selected}"` : ''}>
      <div class="zyb-qnav">${action('上一题', 'Prev', { icon: 'chevron-left', iconOnly: true, variant: 'ghost', disabled: step })}
        <h3>${position < 0 ? '识别结果' : `第 ${position + 1} 题`}${rows.length ? html`<small>/ ${rows.length}</small>` : ''}</h3>
        ${action('下一题', 'Next', { icon: 'chevron-right', iconOnly: true, variant: 'ghost', disabled: step })}</div>
      ${candidates.length > 1 ? html`<div class="zyb-results" role="group" aria-label="切换识别结果"><span aria-hidden="true">结果</span>${candidates.map((candidate, i) => html`<button type="button" data-action="zuoyebang.zybSelect" data-arg="${candidate.index}" aria-pressed="${String(candidate.index === s.selected)}" aria-label="结果 ${i + 1}"${locked(s) ? html` disabled` : ''}>${i + 1}</button>`)}</div>
        <span class="zyb-first-hint">录入默认用结果 1</span>` : ''}
      ${badge ? html`<span class="ui-badge${saved || entered ? ' ui-badge--success' : ''}">${badge}</span>` : ''}
      <span class="zyb-result-more">${action('识别结果更多操作', 'More', { icon: 'more-h', iconOnly: true, variant: 'ghost', disabled: !s.render })}</span>
    </div>
    ${!candidates.length && s.region != null ? html`<p class="zyb-help">${crop ? '按试卷截图保存的旧记录。' : '没有匹配结果；勾选后按原图截取录入，答案需在审核中心补充。'}</p>` : ''}
    ${Number.isInteger(s.selected) && !s.render && !s.busy && !s.job ? html`<div class="zyb-actions">${action('重试渲染', 'Render')}</div>` : ''}`;
}
export function previewView(s) {
  if (!s.search && !s.render) return html``;
  const record = s.render, failed = s.error && Number.isInteger(s.selected) && !record && !s.busy;
  return html`<div class="zyb-preview-tabs zyb-actions" role="group" aria-label="显示内容">${action('题目', 'Role', { arg: 'question', pressed: s.role === 'question', disabled: !record, size: 'sm' })}${action('答案与解析', 'Role', { arg: 'answer', pressed: s.role === 'answer', disabled: !record, size: 'sm' })}</div>
    ${canRegenerate(s) ? html`<div class="zyb-actions">${action('重新生成手机版', 'Regenerate', { disabled: !!s.busy || !!s.job })}<span class="zyb-help">保留人工编辑，无需重新搜题。</span></div>` : ''}
    <div class="zyb-preview-pair">${ROLES.map(role => previewSection(s, role, failed))}</div>`;
}
function previewSection(s, role, failed) {
  const image = s.render?.images?.[role], current = s.role === role, title = role === 'question' ? '题目' : '答案与解析';
  const waiting = ['render', 'source'].includes(s.busy) || ['render', 'source'].includes(s.job?.type);
  const unmatched = s.search && !(s.search.candidates || []).some(candidate => Number(candidate.location) === s.region);
  const nothing = s.search && !searchRegions(s).length, code = s.showHtml && current && image;
  return html`<section class="zyb-preview-card${current ? ' is-current' : ''}" data-preview-role="${role}" aria-label="${title}预览">
    <h4>${title}${code ? html`<small>HTML 源码</small>` : ''}</h4>
    <div class="zyb-viewport${s.zoom === 'actual' ? ' is-actual' : ''}" tabindex="0" aria-label="${title}长图">
      ${code ? html`<pre class="zyb-code">${image.html || '无答案正文'}</pre>` : image?.url ? html`<button type="button" class="zyb-image-open" data-action="zuoyebang.zybExpand" data-arg="${role}" aria-label="放大查看${title}"><img id="${current ? 'zyb-rendered-image' : `zyb-rendered-${role}`}" src="${image.url}" width="${image.width}" height="${image.height}" alt="后端生成的完整${title}渲染图"></button>`
        : waiting ? html`<div class="zyb-empty" aria-busy="true"><div class="ui-skeleton"><span class="ui-skeleton__line"></span><span class="ui-skeleton__line"></span><span class="ui-skeleton__block"></span></div><strong>正在生成${title}…</strong></div>`
        : html`<div class="zyb-empty"><strong>${failed ? '预览未完成，可重试渲染' : image?.empty ? '这道题没有答案内容' : nothing ? '没有识别出题目' : unmatched ? '没有匹配结果' : '选择一个结果查看'}</strong><p>${image?.empty ? '录入后答案留空，可在审核中心补充。' : nothing ? '点「画框」在原图上框出要录入的题。' : unmatched ? '勾选这道题，会按原图截取录入。' : `${title}会完整显示在这里。`}</p></div>`}
    </div></section>`;
}
/** 「渲染记录与来源」抽屉正文。 */
export function renderLogView(s) {
  const record = s.render;
  if (!record) return html`<p class="zyb-help">当前没有渲染记录。</p>`;
  const prints = ROLES.map(role => record.images?.[role]?.sha256).filter(Boolean);
  return html`<dl class="zyb-log"><dt>来源</dt><dd>${s.search?.service ? (s.search.service.official_url ? '作业帮官方服务' : '历史搜题记录') : '历史记录'}</dd>
    <dt>排版</dt><dd>${record.source_kind === 'crop' ? '按试卷原图像素截取' : record.layout ? '手机宽度排版 · 完整高清长图' : '完整题干、公式与附图'}</dd>
    <dt>生成时间</dt><dd>${timeLabel(record.completed_at)}</dd><dt>渲染器</dt><dd>Chromium ${record.browser || ''} · ${record.engine || '既有记录'}</dd>
    <dt>原始附图</dt><dd>${record.source_images} 张，已本地化</dd><dt>图片指纹</dt><dd>${prints.length ? prints.join(' / ') : '无图片'}</dd></dl>`;
}
/** 底部录入条：当前题开关、已选数量与全选、加入录入。 */
export function confirmView(s) {
  if (!s.search) return html``;
  const count = pickedCount(s), total = Object.keys(s.entered).length, key = regionKey(s.region);
  const position = searchRegions(s).findIndex(row => row.index === s.region), done = s.region != null && !!s.entered[key];
  const current = s.region != null && pickable(s, s.region) && !done;
  const all = searchRegions(s).filter(row => pickable(s, row.index) && !s.entered[regionKey(row.index)]);
  const everything = all.length > 0 && all.every(row => s.picked[regionKey(row.index)]);
  const off = !!s.busy || !!s.job || !!s.submitting;
  return html`<div class="zyb-confirm-bar">
    ${s.region != null ? html`<button type="button" class="zyb-toggle" data-action="zuoyebang.zybPickCurrent" aria-pressed="${String(!!s.picked[key] || done)}"${!current || off ? html` disabled` : ''}><span class="zyb-toggle-box" aria-hidden="true">${icon('check')}</span>${done ? '本题已加入录入' : html`<span class="zyb-desk-only">录入本题</span><span class="zyb-phone-only">录入第 ${position + 1} 题</span>`}</button>` : ''}
    <span class="zyb-confirm-sum">${s.submitting ? '正在加入录入…' : count ? `已选 ${count} 题` : total ? `已加入录入 ${total} 道` : '尚未选题'}
      ${all.length > 1 ? action(everything ? '全不选' : '全选', 'PickAll', { variant: 'ghost', size: 'sm', disabled: off }) : ''}${total ? action('去审核中心', 'Review', { variant: 'ghost', size: 'sm', iconRight: 'arrow-right' }) : ''}</span>
    ${action(`加入录入（${count}）`, 'Submit', { variant: 'primary', size: 'lg', loading: !!s.submitting, disabled: off || !count })}</div>`;
}
export function historyView(s) {
  if (!s.history.length) return html`<p class="zyb-help">暂无渲染记录</p>`;
  return html`<ul class="zyb-history">${s.history.map(row => html`<li>${action(row.kind === 'search' ? `试卷 · ${row.region_count || 0} 个位置 / ${row.candidate_count || 0} 个候选` : row.candidate?.title || '图文题目', 'History', { arg: row.id, disabled: !!s.busy || row.status !== 'ready' })}<small>${timeLabel(row.created_at)} · ${row.status === 'ready' ? '已生成' : row.status === 'failed' ? row.error : '未完成'}</small></li>`)}</ul>`;
}
