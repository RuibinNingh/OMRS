"""问题击杀进度与重要程度：读时由关联题的击杀状态与作答记录派生，不写任何存储、不改问题状态。"""
import datetime
import math

from .common import business_today, load_tuning
from .ledger import connect
from .scheduling import is_killed_state

WINDOW_DAYS = 30          # wrong_30d 兼容字段的窗口
HISTORY_DAYS = 90         # 重要度只看近 90 天作答
HALF_LIFE_DAYS = 14       # 作答权重半衰期：14 天前的一次作答只算一半
SOFT_BADNESS = 0.4        # 答对但低于高分阈值（磨合中）算 0.4 次错
PRIOR_ERRORS, PRIOR_ANSWERS = 1.0, 4.0   # 错误率平滑先验 Beta(1,3)，无作答时视为 25%
BURST_SCALE = 1.5         # 近期错误量饱和速度
WEIGHT_RATE, WEIGHT_BURST, WEIGHT_UNKILLED = 0.4, 0.4, 0.2
HIGH_SCORE, MEDIUM_SCORE = 60, 35
QUIET = ('resolved', 'parked')
_CHUNK = 500


def answer_weight(age_days):
    return 0.5 ** (max(0, age_days) / HALF_LIFE_DAYS)


def badness(sub_score, is_correct, high_score_threshold):
    if not is_correct:
        return 1.0
    return 0.0 if sub_score >= high_score_threshold else SOFT_BADNESS


def question_states(vault, question_ids, today=None, tuning=None):
    """按稳定身份读取题目状态：{question_id: {uid, available, killed, leech, wrong_30d, error, weight}}；投影中不存在的题不返回。"""
    qids = sorted({q for q in question_ids if q})
    if not qids:
        return {}
    today = today or business_today()
    tuning = tuning or load_tuning(vault)
    high, leech_at = tuning['high_score_threshold'], tuning['leech_fail_threshold']
    start = (today - datetime.timedelta(days=HISTORY_DAYS - 1)).isoformat()
    recent = (today - datetime.timedelta(days=WINDOW_DAYS - 1)).isoformat()
    states = {}
    db = connect(vault)
    try:
        for offset in range(0, len(qids), _CHUNK):
            chunk = qids[offset:offset + _CHUNK]
            marks = ','.join('?' * len(chunk))
            for row in db.execute(f'''SELECT q.question_id,q.uid,q.archived,q.suspended,q.current_tag,m.wrong_streak
                    FROM question_projection q LEFT JOIN mastery_projection m ON m.question_id=q.question_id
                    WHERE q.question_id IN ({marks})''', chunk):
                killed = is_killed_state(0, row['current_tag'] or '')
                states[row['question_id']] = {
                    'uid': row['uid'], 'available': not row['archived'] and not row['suspended'], 'killed': killed,
                    'leech': not killed and (row['wrong_streak'] or 0) >= leech_at,
                    'wrong_30d': 0, 'error': 0.0, 'weight': 0.0,
                }
            for qid, day, score, correct in db.execute(f'''SELECT question_id,review_date,sub_score,is_correct FROM history_projection
                    WHERE review_date BETWEEN ? AND ? AND question_id IN ({marks})''', (start, today.isoformat(), *chunk)):
                state = states.get(qid)
                try:
                    age = (today - datetime.date.fromisoformat(day)).days
                except (TypeError, ValueError):
                    continue
                if state is None:
                    continue
                w = answer_weight(age)
                state['weight'] += w
                state['error'] += w * badness(score or 0, correct, high)
                if not correct and day >= recent:
                    state['wrong_30d'] += 1
    finally:
        db.close()
    return states


def importance_score(error, weight, unkilled, total, leech=False):
    """0–100：平滑近期错误率 + 近期错误量 + 未击杀占比；有顽固题（连错达阈值）时至少到「重要」线。"""
    rate = (error + PRIOR_ERRORS) / (weight + PRIOR_ANSWERS)
    burst = 1 - math.exp(-error / BURST_SCALE)
    share = unkilled / total if total else 0.0
    score = round(100 * (WEIGHT_RATE * rate + WEIGHT_BURST * burst + WEIGHT_UNKILLED * share))
    return max(score, HIGH_SCORE) if leech else score


def importance(score):
    if score >= HIGH_SCORE:
        return 'high'
    return 'medium' if score >= MEDIUM_SCORE else 'low'


def summarize(status, question_ids, states):
    """计入题为当前可用（未归档、未停用）的关联题；全部击杀即疑似解决，只是显示标记。"""
    counted = [states[q] for q in dict.fromkeys(question_ids) if q in states and states[q]['available']]
    total = len(counted)
    killed = sum(1 for s in counted if s['killed'])
    wrong = sum(s['wrong_30d'] for s in counted)
    suspected = total > 0 and killed == total
    score = None
    if not suspected and status not in QUIET:
        score = importance_score(sum(s['error'] for s in counted), sum(s['weight'] for s in counted),
                                 total - killed, total, any(s['leech'] for s in counted))
    return {'killed': killed, 'total': total, 'suspected_resolved': suspected, 'wrong_30d': wrong,
            'score': score, 'importance': None if score is None else importance(score)}


def attach(vault, problems, links, today=None):
    """为一组问题就地补 progress；links 为 {problem_id: [question_id]}，只查一次投影。"""
    states = question_states(vault, [q for qids in links.values() for q in qids], today)
    for problem in problems:
        problem['progress'] = summarize(problem['status'], links.get(problem['id'], []), states)
    return states
