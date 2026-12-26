// 数据复盘的题目分区：互斥三态、可交叉的筛选、反复答错口径、完整分页及安全渲染。
import test from 'node:test';
import assert from 'node:assert/strict';
import { activeItems, composition, countOf, nextReview, questionRows, recordOf, statusOf, trouble } from '../../assets/app/features/data/progress.js';
import { questionsView } from '../../assets/app/features/data/questions-view.js';

const M = { mastery_semantics: 'answer-v1' };
const TODAY = '2026-11-20';
const items = [
  { uid: 'A', subject: '数学', category: '代数', labels: ['重点'], recall: 0.9, mastery: 1, is_killed: true, attempts: 5, fail_count: 2, last_review: '2026-11-01', due_date: '2027-01-02', ...M },
  { uid: 'B', subject: '物理', category: '力学', recall: 0.6, mastery: 1, is_killed: true, is_revived: true, attempts: 1, last_review: '2026-10-01', due_date: '2026-11-20', ...M },
  { uid: 'C', subject: '数学', category: '几何', recall: 0.4, mastery: 0, attempts: 7, fail_count: 7, wrong_streak: 4, is_leech: true, due_date: '2026-11-02', ...M },
  { uid: 'D', subject: '数学', category: '代数', recall: null, mastery: null, attempts: 0 },
  { uid: 'E', subject: '数学', suspended: true, is_killed: true, is_revived: true, recall: 0.1, due_date: '2026-01-01' },
  { uid: 'F', subject: '数学', category: '几何', recall: 0.9, mastery: 0.39, attempts: 3, fail_count: 1, due_date: '2026-12-01', ...M },
  { uid: 'G', subject: '数学', category: '几何', recall: 0.9, mastery: 0.1, attempts: 2, fail_count: 2, due_date: '2026-12-01', ...M },
];
const list = (options, today = TODAY) => questionRows(items, options, today);

test('三态互斥且合计等于在用题数，停用题排除', () => {
  assert.deepEqual(composition(activeItems(items)), [2, 3, 1]);
  assert.deepEqual(composition([{ tag: '#状态/已击杀', recall: 0.1 }]), [1, 0, 0], '兼容只有标签的旧快照');
  assert.deepEqual(composition([]), [0, 0, 0]);
});

test('反复答错 = 顽固题，或练过 3 次以上且掌握度低于 40%；已击杀不算', () => {
  assert.deepEqual(items.filter(trouble).map(i => i.uid), ['C', 'F']);
  assert.equal(trouble({ ...items[2], attempts: 2, is_leech: true }), true, '阈值调低时以后端判定为准');
  assert.equal(trouble({ ...items[5], mastery: 0.4 }), false);
  assert.equal(trouble({ ...items[2], is_killed: true }), false);
});

test('筛选、计数与下钻数字同一口径，可交叉科目与搜索', () => {
  assert.deepEqual(list({ filter: 'all' }).counts.map(row => [row.key, row.count]),
    [['all', 6], ['due', 2], ['trouble', 2], ['weak', 3], ['idle', 1], ['killed', 2], ['revived', 1]]);
  assert.equal(countOf(activeItems(items), 'due', TODAY), 2);
  assert.deepEqual(list({}).uids, ['C', 'F'], '默认反复答错，连错多的在前');
  assert.deepEqual(list({ filter: 'due' }).uids, ['C', 'B'], '逾期久的在前，今天到期也算');
  assert.deepEqual(list({ filter: 'killed' }).uids, ['B', 'A'], '复燃待复核优先');
  assert.deepEqual(list({ filter: 'weak' }).uids, ['C', 'G', 'F']);
  assert.deepEqual(list({ filter: 'all', subject: '数学', query: '重点' }).uids, ['A']);
  assert.equal(list({ filter: 'revived', subject: '数学' }).total, 0);
  assert.deepEqual(list({}).subjects, ['数学', '物理']);
});

test('先过滤再分页，页码越界夹紧', () => {
  const many = Array.from({ length: 45 }, (_, i) => ({ ...items[0], uid: `Q${String(i).padStart(2, '0')}` }));
  const p = questionRows(many, { filter: 'killed', page: 3 }, TODAY);
  assert.deepEqual([p.rows.length, p.uids.length, p.total, p.page, p.pages, p.rows[0].uid], [5, 45, 45, 3, 3, 'Q40']);
  assert.equal(questionRows(many, { filter: 'killed', page: 99 }).page, 3);
  assert.equal(questionRows([], { page: -1 }).pages, 1);
});

test('状态、战绩与下次复习文案', () => {
  assert.deepEqual(['A', 'B', 'C', 'D', 'F'].map(uid => statusOf(items.find(i => i.uid === uid))), ['已击杀', '复燃待复核', '连错 4 次', '没练过', '练过未掌握']);
  assert.deepEqual(recordOf(items[0]), { attempts: 5, wrong: 2, pips: [3, 2] });
  assert.deepEqual(recordOf({ attempts: 40, fail_count: 1 }).pips, [9, 1], '超过 10 次按比例缩，错过就至少留一格');
  assert.deepEqual(recordOf({ attempts: 40, fail_count: 39 }).pips, [1, 9]);
  assert.deepEqual(recordOf({}).pips, [0, 0]);
  assert.deepEqual([items[2], items[1], items[0], items[3]].map(i => nextReview(i, TODAY)), ['已到期', '已到期', '2027-01-02', '—']);
});

test('明细转义用户文字，整行是可读的按钮，无结果有说明', () => {
  const s = { filter: 'all', subject: '', query: '' };
  const text = questionsView(s, questionRows([{ ...items[2], category: '<script>x</script>' }], s, TODAY), TODAY).text;
  assert.ok(!text.includes('<script>'));
  assert.match(text, /data-action="data.detail" data-arg="C"/);
  assert.match(text, /连错 4 次，练 7 次错 7 次，掌握度 0%，记忆预测 40%，下次复习 已到期/);
  const query = '"><img src=x onerror=alert(1)>';
  const none = questionsView({ ...s, query }, questionRows(items, { ...s, query }, TODAY), TODAY).text;
  assert.ok(!none.includes('<img src=x'));
  assert.match(none, /没有符合条件的题目/);
});
