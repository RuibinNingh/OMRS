/** 审核中心快捷键与队列侧栏偏好；输入框、对话框内由 core/keys 统一屏蔽。 */
import { registerKeys } from '../../core/keys.js';
import { isPending } from './state.js';

const RAIL_KEY = 'omrs.review.rail';
export function savedRail() { try { return localStorage.getItem(RAIL_KEY) === 'closed' ? 'closed' : 'open'; } catch (_) { return 'open'; } }
export function saveRail(value) { try { localStorage.setItem(RAIL_KEY, value); } catch (_) { /* 隐私模式下只在本页生效 */ } }

/**
 * J/K 切换队列项（方向键留给滚动）；A 同意或入库，R 拒绝或丢弃（各自仍走原确认与版本校验）；
 * 框选时 Delete 删除当前框，Esc 取消选中，下一次拖动新增配图。
 */
export function bindReviewKeys({ step, decide, editor, item, busy }) {
  const draft = () => (item()?.kind === 'draft' ? editor() : null);
  const primary = () => {
    if (busy()) return true;
    const current = draft();
    if (current) { void current.commit(); return true; }
    if (!isPending(item())) return false;
    void decide('approve'); return true;
  };
  const reject = () => {
    if (busy()) return true;
    const current = draft();
    if (current) { void current.discard(); return true; }
    if (!isPending(item())) return false;
    void decide('reject'); return true;
  };
  const clearBox = () => {
    const current = draft(), key = current?.state.selectedBlock;
    if (!current || !key || current.state.canvasMode === 'training') return false;
    current.clearBox(key); return true;
  };
  return registerKeys('ai-review', {
    j: () => { void step(1); }, k: () => { void step(-1); },
    a: primary, r: reject,
    delete: clearBox, backspace: clearBox,
    escape: () => draft()?.canvas?.deselect() || false,
  });
}
