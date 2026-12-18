import { post } from '../../core/api.js';
import { imageValue } from '../../core/uploads.js';
import { cropDataUrl } from '../../domain/image-crop/crop.js';
import { imageUrl } from './drafts-state.js';


export function createDraftImageActions(state, { isAlive, save, showError, paint, jobs }) {
  async function extract(key) {
    if (!state.draft || state.busy || state.job || !['cropping', 'review'].includes(state.draft.status)) return false;
    if (state.dirty && !await save()) return false;
    const row = state.draft.blocks.find(block => block.id === key && block.kind === 'image');
    if (!row?.box) { state.message = '请先为图片区块画框并保存。'; paint(); return false; }
    state.busy = true; paint();
    try {
      const crops = {};
      const { x, y, w, h } = row.box;
      if (!(x === 0 && y === 0 && w === 1 && h === 1)) {
        crops[key] = await imageValue(await cropDataUrl({ id: row.image_sha }, row.box, 'image/png', .92, imageUrl(row.image_sha)), 'draft');
      }
      const result = await post('/api/drafts/extract', { id: state.draft.id, revision: state.draft.revision,
        block_ids: [key], crops });
      if (!isAlive()) return false;
      if (!result.ok || !result.data?.job) return showError(result, '转文字');
      state.message = '转文字任务已提交；结果会自动同步。';
      jobs.start(result.data.job); paint();
      return true;
    } catch (error) { state.message = `准备裁图失败：${error.message || error}`; paint(); return false; }
    finally { state.busy = false; paint(); }
  }
  return { extract };
}
