/**
 * 二次验证对话框：长期会话距上次输入 PIN 超过 12 小时后，敏感接口返回 403 reauth_required，
 * core/api 调到这里弹 PIN 框；验证通过后由 core/api 重放原请求。PIN 输错计入服务端失败次数。
 */
import { post, setReauthHandler } from '../core/api.js';
import { html } from '../core/html.js';
import { dialog } from '../ui/dialog.js';
import { field, input } from '../ui/field.js';

const ID = 'reauth-pin';

async function askPin() {
  const result = await dialog({
    title: '请重新输入 PIN',
    hint: '距上次输入 PIN 已超过 12 小时。备份、源码下载、访问设置和 MCP Key 这类敏感操作需要先确认是你本人。',
    okText: '验证并继续',
    focus: `#${ID}`,
    body: html`<div class="reauth-form">${field({ label: 'PIN', id: ID, hint: '验证通过后会自动继续刚才的操作。',
      control: input({ id: ID, type: 'password', describedBy: `${ID}-msg` }) })}</div>`,
    onOpen(el) {
      const box = el.querySelector(`#${ID}`);
      box.setAttribute('inputmode', 'numeric');
      box.setAttribute('autocomplete', 'current-password');
      box.setAttribute('maxlength', '12');
    },
    async onOk(values, el) {
      const pin = String(values[ID] || '');
      const message = el.querySelector(`#${ID}-msg`);
      const fail = text => {
        message.textContent = text;
        message.className = 'ui-field__error';
        message.setAttribute('role', 'alert');
        el.querySelector(`#${ID}`)?.select();
        return false;
      };
      if (!/^\d{4,12}$/.test(pin)) return fail('PIN 是 4 到 12 位数字。');
      const res = await post('/api/auth/reauth', { pin }, { reauth: false });
      return res.ok ? true : fail(res.error?.message || 'PIN 错误');
    },
  });
  return result.ok;
}

export function installReauth() {
  setReauthHandler(askPin);
}
