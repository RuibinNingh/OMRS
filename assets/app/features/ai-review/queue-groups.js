/** 待审核队列按真实工作流分组：新题录入、题库修改、其他写入；组内保持服务端顺序。 */
const GROUPS = [
  ['entry', '新题录入'],
  ['question', '题库修改'],
  ['other', '其他写入'],
];

export function groupOf(item) {
  if (item?.kind === 'draft' || item?.tool === 'commit_draft' || item?.type === 'draft') return 'entry';
  if (item?.type === 'question') return 'question';
  return 'other';
}

export function queueGroups(items) {
  return GROUPS.map(([key, label]) => ({ key, label, items: items.filter(item => groupOf(item) === key) }))
    .filter(group => group.items.length);
}

/** 键盘与「处理后下一项」使用的可视顺序：与分组展示一致。 */
export function visualOrder(items, view) {
  return view === 'pending' ? queueGroups(items).flatMap(group => group.items) : items;
}
