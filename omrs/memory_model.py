"""双层调度的记忆曲线、反馈转换与校准。"""
from bisect import bisect_right
from datetime import date, timedelta
import math

DECAY = -0.5
FACTOR = 19 / 81
MIN_STABILITY = 0.1
MAX_STABILITY = 36_500
DEFAULT_WEIGHTS = (
    1.0347, 4.2619, 20.5610, 60.0, 7.1949, 0.5345, 1.4604, 0.0046, 2.2259, 0.1192,
    1.0193, 5.0272, 0.11, 0.2961, 1.1122, 0.2315, 2.9898, 0.5166, 0.6621,
)
STAGE_THRESHOLDS = (14, 45, 90, 150)


def clamp_stability(value):
    return max(MIN_STABILITY, min(MAX_STABILITY, value))


def recall(days, stability):
    """stability 可含读取时校准系数。"""
    return (1 + FACTOR * max(0, days) / stability) ** DECAY


def interval(stability, target_recall):
    return stability if target_recall == 0.9 else stability / FACTOR * (target_recall ** (1 / DECAY) - 1)


def grade_review(score, correct, high_score_threshold=7, easy_score_threshold=10):
    if not correct:
        return 1
    if score < high_score_threshold:
        return 2
    return 3 if score < easy_score_threshold else 4


def _exp(value):
    return math.exp(value) if value < 709.78 else math.inf


def _log_expm1(value):
    if value <= 0:
        return -math.inf
    return math.log(math.expm1(value)) if value < 40 else value


def initial_difficulty(grade, weights=DEFAULT_WEIGHTS):
    return max(1, min(10, weights[4] - _exp(weights[5] * (grade - 1)) + 1))


def initial_memory(grade, weights=DEFAULT_WEIGHTS):
    return clamp_stability(weights[grade - 1]), initial_difficulty(grade, weights)


def update_memory(stability, difficulty, days, grade, weights=DEFAULT_WEIGHTS):
    w = weights
    pre_recall = recall(days, stability)
    log_stability = math.log(stability)
    if days == 0:
        log_updated = log_stability + w[17] * (grade - 3 + w[18])
    elif grade == 1:
        log_lapse = (math.log(w[11]) - w[12] * math.log(difficulty)
                     + _log_expm1(w[13] * math.log1p(stability)) + w[14] * (1 - pre_recall))
        log_updated = min(log_stability, log_lapse)
    else:
        log_gain = w[8] - w[9] * log_stability + math.log(11 - difficulty)
        log_gain += _log_expm1(w[10] * (1 - pre_recall))
        if grade == 2:
            log_gain += math.log(w[15])
        elif grade == 4:
            log_gain += math.log(w[16])
        log_updated = log_stability + math.log1p(_exp(log_gain))
    updated_stability = clamp_stability(_exp(log_updated))
    difficulty_delta = (1 - w[7]) * (3 - grade) * (10 - difficulty) / 9 * w[6]
    updated_difficulty = w[7] * initial_difficulty(4, w) + (1 - w[7]) * difficulty + difficulty_delta
    return pre_recall, updated_stability, max(1, min(10, updated_difficulty))


def kill_stage(stability, thresholds=STAGE_THRESHOLDS):
    return bisect_right(thresholds, stability) + 1


def calibrate(samples, kappa_min=0.4, kappa_max=2.5):
    """调用方传入已截取的有效反馈，按练前回忆概率校准。"""
    samples = [(value, correct) for value, correct in samples if value is not None and 0 < value <= 1]
    if len(samples) < 30:
        return 1.0
    transformed = [value ** -2 - 1 for value, _ in samples]
    correct_rate = sum(correct for _, correct in samples) / len(samples)
    candidates = [round(kappa_min + index * 0.05, 12)
                  for index in range(math.floor((kappa_max - kappa_min) / 0.05 + 1e-9) + 1)]
    if candidates[-1] < kappa_max:
        candidates.append(kappa_max)

    def error(kappa):
        mean_recall = sum((1 + value / kappa) ** DECAY for value in transformed) / len(samples)
        return round(abs(mean_recall - correct_rate), 14), abs(kappa - 1), kappa

    return min(candidates, key=error)


def next_review_date(review_date, days):
    from .common import parse_date

    day = review_date if isinstance(review_date, date) else parse_date(review_date)
    if not day:
        return ""
    bounded = max(0, min((date.max - day).days, days))
    return (day + timedelta(days=bounded)).isoformat()


def legacy_memory(previous_interval):
    """把旧导入的间隔用作记忆状态初值。"""
    try:
        stability = max(1, min(365, int(previous_interval)))
    except (TypeError, ValueError, OverflowError):
        stability = 1
    return stability, 5.0
