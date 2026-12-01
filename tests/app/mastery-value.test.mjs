import test from 'node:test';
import assert from 'node:assert/strict';
import { formatMastery } from '../../assets/app/core/format.js';
import { masteryOf, masteryLevel, isLowMastery, compareValue, filterItems } from '../../assets/app/domain/items.js';
import { dueLabel } from '../../assets/app/domain/question/review-cycle.js';
import { masteryChangeText } from '../../assets/app/domain/question/next-review.js';

const item = (mastery, over = {}) => ({ mastery_semantics: 'answer-v1', mastery, recall: 1, difficulty: 5, ...over });

test('掌握度整数和原值分档一致，旧缓存不冒充掌握度', () => {
  assert.deepEqual([0, .3999, .4, .7999, .8, .9999, 1].map(value => formatMastery(value)),
    ['0%', '39%', '40%', '79%', '80%', '99%', '100%']);
  assert.equal(formatMastery(null, { newLabel: '新题' }), '新题');
  assert.deepEqual([null, 0, .3999, .4, .8, 1].map(value => masteryLevel(item(value))), ['new', 'low', 'low', 'mid', 'high', 'high']);
  assert.equal(masteryOf({ mastery: .9, recall: .9 }), null);
  assert.equal(masteryOf(item(0)), 0);
});

test('低掌握严格小于40%，显式零和满分闭区间不混入新题', () => {
  const rows = [item(null, { uid: 'new', recall: null }), item(0, { uid: 'zero' }),
    item(.3999, { uid: 'weak' }), item(.4, { uid: 'boundary' }), item(1, { uid: 'full' }),
    item(.1, { uid: 'off', suspended: true })];
  assert.deepEqual(rows.filter(isLowMastery).map(row => row.uid), ['zero', 'weak']);
  const run = filters => filterItems(rows, filters).map(row => row.uid);
  assert.deepEqual(run({ sort: 'mastery-asc' }), ['new', 'zero', 'weak', 'boundary', 'full']);
  assert.deepEqual(run({ masteryMin: 0, masteryMax: 0 }), ['zero']);
  assert.deepEqual(run({ masteryMin: 1, masteryMax: 1 }), ['full']);
  assert.deepEqual(run({ lowMastery: true }), ['zero', 'weak']);
});

test('价值跨池按池序和rank，排序副本不修改计划写入顺序', () => {
  const rows = [item(0, { uid: 'new', value_pool: 'new', value_rank: 1, value_score: 100 }),
    item(.8, { uid: 'early', value_pool: 'early', value_rank: 80, value_score: 0 }),
    item(.2, { uid: 'review', value_pool: 'review', value_rank: 9, value_score: 20 })];
  assert.deepEqual([...rows].sort(compareValue).map(row => row.uid), ['review', 'new', 'early']);
  assert.deepEqual(rows.map(row => row.uid), ['new', 'early', 'review']);
  assert.equal(rows[1].value_score, 0);
});

test('复核和逾期日期明确，旧反馈无标记显示空掌握度', () => {
  const today = new Date(2026, 11, 5);
  assert.equal(dueLabel(item(.2, { due_date: '2026-12-02' }), today), '逾期 3 天');
  assert.equal(dueLabel(item(1, { tag: '#状态/已击杀', due_date: '2026-12-09' }), today), '12/9 复核');
  assert.equal(dueLabel(item(null, { recall: null }), today), '新题');
  assert.equal(masteryChangeText({ old_mastery: .8, new_mastery: 1 }), '掌握度 — → —');
  assert.equal(masteryChangeText({ mastery_semantics: 'answer-v1', old_mastery: null, new_mastery: 0 }), '掌握度 新题 → 0%');
});
