/** 画布独立更新。控件、图例和错误可以单独刷新，不触发布局。 */
import { html, raw } from '../../core/html.js';
import { icon } from '../../ui/icon.js';
import { previewView } from './preview-view.js';
import { visibleGraph } from './graph-model.js';

function counts(data) {
  return html`<div class="prb-counts">
    <span>问题 ${data.problems.length}</span><span>题目 ${data.questions.length}</span><span>共享题 ${data.questions.filter(q => q.problem_count > 1).length}</span>
    ${data.truncated ? html`<small>当前展示最近 ${data.problems.length} 个问题，共 ${data.total} 个</small>` : ''}</div>`;
}
export function tool(action, glyph, label, text = '') {
  return html`<button class="ui-btn ui-btn--ghost ${text ? '' : 'ui-btn--icon'}" data-prb="${action}" aria-label="${label}" title="${label}">${icon(glyph)}${text}</button>`;
}
function menu(s) {
  const check = (key, label) => html`<label>${label}<input type="checkbox" data-graph-pref="${key}" ${raw(s.prefs[key] ? 'checked' : '')}></label>`;
  const range = (key, label) => html`<label>${label}<input type="range" min="0.6" max="1.8" step="0.1" value="${s.prefs[key]}" data-graph-pref="${key}"></label>`;
  if (s.menu === 'settings') return html`<section class="prb-graph-menu" data-key="settings" aria-label="图谱设置">
    <header><strong>图谱设置</strong>${tool('settings', 'x', '关闭设置')}</header>
    <label class="prb-presentation">单击预览<select class="ui-select" data-graph-pref="preview">
      <option value="side" ${raw(s.prefs.preview === 'side' ? 'selected' : '')}>右侧栏</option>
      <option value="float" ${raw(s.prefs.preview === 'float' ? 'selected' : '')}>随点浮窗</option>
    </select></label>
    ${check('numbers', '显示题号')}${check('shared', '仅看共享题')}${check('pin', '拖后固定')}
    ${range('size', '节点大小')}${range('line', '连线粗细')}
    <footer>${tool('refresh', 'refresh', '刷新图谱', '刷新图谱')}</footer>
  </section>`;
  if (s.menu === 'help') return html`<section class="prb-graph-menu is-help" data-key="help" aria-label="操作说明">
    <header><strong>操作说明</strong>${tool('help', 'x', '关闭说明')}</header>
    <p>拖动空白处平移，滚轮或双指缩放。按住节点拖动，邻居会跟随。</p>
    <p>空心圆表示共享题，虚线圆表示题目已归档或无法读取。</p>
    <p>按 / 搜索，方向键切换节点，回车打开，Esc 关闭。</p>
  </section>`;
  return '';
}
function stage(s, data) {
  return html`<div class="prb-graph-stage" data-key="stage" data-prb-stage>
    <div class="prb-surface" data-key="surface" data-morph="skip" role="group" aria-label="问题与题目关联图">
      <canvas aria-hidden="true"></canvas>
      <div class="prb-labels" role="group" aria-label="图谱节点，使用方向键切换，回车打开"></div>
      <span class="prb-placing" role="status">正在排列节点…</span>
    </div>
    ${counts(data)}
    <div class="prb-graph-settings">
      <button class="ui-btn" data-prb="local" aria-pressed="${data.center || s.choosing ? 'true' : 'false'}" title="${data.center || s.choosing ? '返回全图' : '查看局部图'}">${icon(data.center ? 'graph' : 'target')}${data.center || s.choosing ? '全图' : '局部'}</button>
      <button class="ui-btn ui-btn--icon" data-prb="settings" aria-expanded="${s.menu === 'settings' ? 'true' : 'false'}" title="图谱设置" aria-label="图谱设置">${icon('sliders')}</button>
    </div>
    ${s.choosing ? html`<div class="prb-hint">选择一个节点查看局部图</div>` : ''}
    <div data-key="zoom" class="prb-zoom" role="group" aria-label="缩放图谱">
      ${tool('zoomOut', 'minus', '缩小')}<output data-key="scale" data-morph="skip" aria-label="缩放比例">100%</output>${tool('zoomIn', 'plus', '放大')}
      ${tool('zoomFit', 'target', '适应画布')}
    </div>
    <div class="prb-bottom-tools">${tool('resetLayout', 'undo', '恢复自动布局')}${tool('help', 'help-circle', '操作说明')}</div>
    ${previewView(s, s.peek || (s.preview?.mode === 'float' && s.preview))}
    ${menu(s)}
  </div>`;
}
export function graphView(s, empty) {
  const data = s.graph;
  return html`<section class="prb-list prb-graph" data-key="graph" aria-label="问题图谱" aria-busy="${s.graphLoading || s.previewPending ? 'true' : 'false'}">
    ${s.previewError ? html`<div class="prb-error" role="alert">读取预览失败，${s.previewError}<button class="ui-btn" data-preview="retry">重试</button></div>` : ''}
    ${s.graphError ? html`<div class="prb-error" role="alert">${icon('alert-circle')}<span>图谱读取失败${data ? '，保留上次结果' : ''}：${s.graphError}</span><button class="ui-btn ui-btn--sm" data-prb="retryGraph">重试</button></div>` : ''}
    ${!data ? s.graphError ? '' : html`<div class="prb-empty" role="status">正在读取图谱…</div>` : data.problems.length ? stage(s, visibleGraph(data, s.prefs.shared)) : empty(s)}
  </section>`;
}
