/** 学习参数表单的范围与重算回执。数值由服务端有效配置提供。 */
const integer = (key, label, min, max) => ({ key, label, min, max, step: 1 });
const decimal = (key, label, min, max, exclusiveMin = false) => ({ key, label, min, max, exclusiveMin, step: 'any' });
export const BASIC_COUNT = 6;
export const TUNING_FIELDS = [
  integer('weekday_capacity', '工作日题量', 0, 100),
  integer('weekend_capacity_default', '周末默认题量', 0, 100),
  decimal('target_recall_min', '目标记忆预测下限', 0.5, 0.97),
  decimal('target_recall_max', '目标记忆预测上限', 0.5, 0.97),
  decimal('new_share_min', '新题占比下限', 0, 1),
  decimal('new_share_max', '新题占比上限', 0, 1),
  { key: 'memory_weights', label: '记忆参数', kind: 'weights', hint: '用逗号分隔 19 个数，可恢复默认。保存后重算历史。' },
  integer('high_score_threshold', '高分阈值', 1, 10),
  integer('easy_score_threshold', '很熟阈值', 2, 11),
  integer('capacity_window_days', '练习量统计天数', 14, 84),
  integer('new_backlog_clear_days', '新题消化目标天数', 7, 180),
  integer('fresh_days', '新错题天数', 1, 30),
  decimal('relearn_cap', '重练题占比上限', 0, 1),
  decimal('subject_decay', '同科题优先度递减系数', 0, 1, true),
  integer('leech_fail_threshold', '顽固题连错次数', 1),
  decimal('leech_value_factor', '顽固题优先度折扣', 0, 1),
  decimal('label_bonus_cap', '标记优先度加成上限', 0),
  integer('calibration_window', '记忆校准反馈样本数', 30, 1000),
  decimal('kappa_min', '校准系数下限', 0.1, 1),
  decimal('kappa_max', '校准系数上限', 1, 5, true),
  { key: 'kill_stage_thresholds_days', label: '击杀档位稳定度阈值（天）', kind: 'intervals', hint: '用逗号分隔四个严格递增的正整数。' },
];

export const validIntervals = values => Array.isArray(values) && values.length === 4 && values.every((value, index) =>
  Number.isSafeInteger(value) && value > 0 && (!index || value > values[index - 1]));

export const validWeights = values => Array.isArray(values) && values.length === 19 && values.every((value, index) =>
  Number.isFinite(value) && (index === 7 ? value >= 0 && value <= 1 : value > 0));

export const validField = (field, value) => {
  if (field.kind === 'intervals') return validIntervals(value);
  if (field.kind === 'weights') return validWeights(value);
  return Number.isFinite(value) && (field.step !== 1 || Number.isInteger(value))
    && (field.exclusiveMin ? value > field.min : value >= field.min) && (field.max == null || value <= field.max);
};

export function readTuning(valueOf) {
  const tuning = {};
  for (const field of TUNING_FIELDS) {
    const raw = String(valueOf(field.key) ?? '').trim();
    const value = field.kind ? raw.split(/[,，]/).map(part => part.trim() ? Number(part) : NaN) : raw ? Number(raw) : NaN;
    if (!validField(field, value)) throw new Error(`请检查「${field.label}」的格式和范围`);
    tuning[field.key] = value;
  }
  if (tuning.high_score_threshold >= tuning.easy_score_threshold) throw new Error('高分阈值必须小于很熟阈值');
  if (tuning.target_recall_min >= tuning.target_recall_max) throw new Error('目标记忆预测下限必须小于上限');
  if (tuning.new_share_min > tuning.new_share_max) throw new Error('新题占比下限不能超过上限');
  if (tuning.kappa_min >= 1) throw new Error('校准系数下限必须小于 1');
  return tuning;
}

export function tuningMatches(effective, requested) {
  return TUNING_FIELDS.every(field => {
    const current = effective?.[field.key], intended = requested?.[field.key];
    return validField(field, current) && (field.kind
      ? validField(field, intended) && current.every((value, i) => value === intended[i])
      : current === intended);
  });
}

export function recalculationText(data) {
  const result = data?.recalculation;
  const revision = result?.revision ?? data?.revision;
  if (result?.status === 'unchanged') return `学习参数已生效，无需重算${revision == null ? '' : `；配置版本 ${revision}`}`;
  if (!result || !['completed', 'complete', 'done'].includes(result.status)) return '学习参数已生效；重算结果待确认';
  const seconds = Number(result.seconds);
  return `历史重算完成：${result.questions ?? 0} 题、${result.feedbacks ?? 0} 条反馈，耗时 ${Number.isFinite(seconds) ? seconds.toFixed(2) : '—'} 秒；配置版本 ${revision ?? '—'}`;
}
