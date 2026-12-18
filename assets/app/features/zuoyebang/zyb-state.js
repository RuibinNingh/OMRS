/** 作业帮题卡状态、选题与画框，以及迟到渲染结果的合并规则；不保存账号凭据。 */
export const ROLES = ['question', 'answer'];
export const MOBILE_LAYOUT_VERSION = 'mobile-360-v2';
export function newZybState() {
  return { session: null, sessionError: '', accountPanel: '', camera: { on: false, pending: false, message: '摄像头未开启' },
    sourceMode: 'upload', file: null, fileUrl: '', search: null, selected: null, region: null, render: null, role: 'question', zoom: 'fit', showHtml: false,
    boxes: {}, showBoxes: true, adjusting: false, drawing: false, drafts: {}, renderIds: {}, savedLocations: {},
    picked: {}, drawn: [], choices: {}, entered: {}, submitting: false,
    sections: { question: { mode: 'image', text: '', reason: '尚未识别，按完整图片保存' }, answer: { mode: 'image', text: '', reason: '尚未识别，按完整图片保存' } },
    versions: { question: 0, answer: 0 }, form: { subject: '', category: '', difficulty: '5', related: '', cause: '' },
    labels: [], busy: '', job: null, message: '', error: false, history: [], result: null, qr: null, dirty: false };
}
export function searchRegions(state) {
  if (state.search?.regions?.length) return state.search.regions;
  const groups = new Map();
  for (const candidate of state.search?.candidates || []) {
    const index = Number(candidate.location) || 0;
    if (!groups.has(index)) groups.set(index, { index, candidate_indices: [] });
    groups.get(index).candidate_indices.push(candidate.index);
  }
  return [...groups.values()];
}
export const regionBounds = (state, index = state.region) => state.boxes[index] || searchRegions(state).find(row => row.index === index)?.bounds;
export const candidateKey = (state, index = state.selected) => `${state.search?.id}:${index == null ? `source-${state.region}` : index}`;
export function stashCard(state) {
  if (!state.render) return;
  state.drafts[state.render.id] = structuredClone({ form: state.form, labels: state.labels, sections: state.sections, versions: state.versions, dirty: state.dirty });
}
export function bindCard(state, record) {
  bindRender(state, record);
  const saved = state.drafts[record.id];
  if (saved && !state.result) Object.assign(state, structuredClone(saved));
  else if (saved) ROLES.forEach(role => { state.sections[role].view = saved.sections?.[role]?.view === 'source' ? 'source' : 'preview'; });
  if (state.search?.id === record.search_id) {
    state.renderIds[candidateKey(state, record.candidate?.index)] = record.id;
    if (state.result && Number.isInteger(record.candidate?.location)) state.savedLocations[record.candidate.location] = state.result.uid;
  }
}
export function canRegenerate(state) {
  const record = state.render;
  return record?.status === 'ready' && record.source_kind !== 'crop' && !record.commit &&
    record.layout?.version !== MOBILE_LAYOUT_VERSION && state.search?.id === record.search_id &&
    Number.isInteger(state.selected) && record.candidate?.index === state.selected;
}
export function bindRegeneratedCard(state, record, previousId) {
  if (state.render?.id !== previousId || state.render.commit || record.search_id !== state.search?.id ||
      record.candidate?.index !== state.selected) return false;
  // 完成时取最新人工内容，连重新生成期间的编辑一起保留；旧题卡仍可从历史恢复。
  stashCard(state);
  const draft = state.drafts[previousId];
  bindCard(state, record);
  Object.assign(state, structuredClone(draft));
  stashCard(state);
  return true;
}
export function bindSearch(state, record) {
  const same = record && state.search?.id === record.id;
  state.search = record; state.region = searchRegions(state)[0]?.index ?? null;
  state.selected = null; state.render = null; state.result = null; state.dirty = false;
  if (!same) { state.boxes = {}; state.renderIds = {}; state.savedLocations = {}; state.drafts = {}; state.picked = {}; state.drawn = []; state.choices = {}; state.entered = {}; }
  state.adjusting = false; state.drawing = false;
}
export function bindRender(state, record) {
  state.render = record;
  state.result = record.commit?.result || null;
  state.sections = Object.fromEntries(ROLES.map(role => [role, {
    mode: record.images[role]?.empty ? 'none' : 'image', text: '', reason: record.images[role]?.empty ? '上游未返回答案' : '尚未识别，按完整图片保存',
  }]));
  state.versions = { question: state.versions.question + 1, answer: state.versions.answer + 1 };
  mergeExtraction(state, record, extractionSnapshot(state));
  if (record.commit?.payload) {
    const saved = record.commit.payload;
    Object.assign(state.form, { subject: saved.subject, category: saved.category, difficulty: String(saved.difficulty),
      related: saved.related_tags.join(', '), cause: saved.cause });
    state.labels = saved.labels;
    ROLES.forEach(role => Object.assign(state.sections[role], saved.sections[role]));
  }
  state.dirty = false;
}
export const extractionSnapshot = state => ({ id: state.render?.id, versions: { ...state.versions } });
export function mergeExtraction(state, record, snapshot) {
  if (state.render?.id !== record.id || snapshot.id !== record.id) return false;
  state.render = record;
  for (const role of ROLES) {
    if (state.versions[role] !== snapshot.versions[role]) continue;
    const result = record.extraction?.[role];
    if (!result) continue;
    Object.assign(state.sections[role], { mode: result.mode, text: result.text || '', reason: result.reason || '' });
  }
  return true;
}
/** 选题键：自动定位为 loc:<位置>，用户画框为 box:<编号>。 */
export const regionKey = index => `loc:${index}`;
export const drawnKey = id => `box:${id}`;
export const pickedCount = state => Object.keys(state.picked).filter(key => state.picked[key]).length;
/** 可勾选的位置：有候选，或有题框可按原图截取。 */
export const pickable = (state, index) => {
  const row = searchRegions(state).find(item => item.index === index);
  return !!row && (row.candidate_indices?.length > 0 || !!regionBounds(state, index));
};
/** 生成 /api/entry/submit 的 items；人工调整过的题框与预览时选中的候选一并提交。 */
export function entryItems(state) {
  const items = [];
  for (const row of searchRegions(state)) {
    if (!state.picked[regionKey(row.index)]) continue;
    const item = { location: row.index };
    if (state.boxes[row.index]) item.bounds = roundBounds(state.boxes[row.index]);
    const choice = state.choices[row.index];
    if (Number.isInteger(choice) && row.candidate_indices?.includes(choice)) item.candidate_index = choice;
    items.push({ key: regionKey(row.index), item });
  }
  for (const box of state.drawn) {
    if (state.picked[drawnKey(box.id)]) items.push({ key: drawnKey(box.id), item: { drawn: true, bounds: roundBounds(box) } });
  }
  return items;
}
function roundBounds(box) {
  const value = Object.fromEntries(['x', 'y', 'width', 'height'].map(key => [key, Math.round(Number(box[key]) * 100) / 100]));
  return value;
}
