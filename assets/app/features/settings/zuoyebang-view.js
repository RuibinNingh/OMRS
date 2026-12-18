/** 独立作业帮服务；账户只在独立面板管理。 */
import { html } from '../../core/html.js';

export const zuoyebangView = () => html`<section class="st-section" id="st-sec-zuoyebang" role="tabpanel" aria-labelledby="st-tab-zuoyebang">
  <header class="st-head"><h2>作业帮服务</h2><p>搜题时将图片发送到官方服务，候选核对和入库在本机完成。</p></header>
  <div class="card st-card"><div class="card-title">官方服务</div><div class="st-fields">
    <p id="st-zyb-official" class="hint"></p>
    <div class="form-group"><label for="st-zyb-key">调用 Key</label><div class="st-inline"><input id="st-zyb-key" class="ui-input" type="password" autocomplete="off" placeholder="留空保留已保存的 Key" data-input="settings.zybChanged"><button class="ui-btn ui-btn--sm" type="button" data-action="settings.zybClearKey">清除 Key</button></div><div class="hint" id="st-zyb-key-state"></div><div class="hint">保存在本机私有配置文件，服务端转发时使用；不会回显到页面。</div></div>
  </div></div>
  <div class="st-actions"><button class="ui-btn ui-btn--primary" type="button" data-action="settings.zybSave">保存 Key</button><button class="ui-btn" type="button" data-action="settings.zybLoad">重新读取</button><button class="ui-btn" type="button" data-action="settings.zybTest">测试已保存连接</button></div>
  <div id="st-zyb-status" class="st-status" role="status" aria-live="polite"></div><div id="st-zyb-account" class="st-status" role="status">账号与签名尚未查询；连接失败不代表账号过期。</div>
</section>`;
