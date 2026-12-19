"""问题击杀进度：读时由关联题的击杀状态与近30天答错派生，不写任何存储、不改问题状态。"""
import datetime

from .common import business_today
from .ledger import connect
from .scheduling import is_killed_state

WINDOW_DAYS = 30
HIGH_WRONG, HIGH_UNKILLED = 3, 5
MEDIUM_WRONG, MEDIUM_UNKILLED = 1, 2
QUIET = ('resolved', 'parked')
_CHUNK = 500


def question_states(vault, question_ids, today=None):
    """按稳定身份读取题目状态：{question_id: {uid, available, killed, wrong_30d}}；投影中不存在的题不返回。"""
    qids = sorted({q for q in question_ids if q})
    if not qids:
        return {}
    today = today or business_today()
    start = (today - datetime.timedelta(days=WINDOW_DAYS - 1)).isoformat()
    states = {}
    db = connect(vault)
    try:
        for offset in range(0, len(qids), _CHUNK):
            chunk = qids[offset:offset + _CHUNK]
            marks = ','.join('?' * len(chunk))
            for row in db.execute(f'SELECT question_id,uid,archived,suspended,current_tag FROM question_projection WHERE question_id IN ({marks})', chunk):
                states[row['question_id']] = {
                    'uid': row['uid'], 'available': not row['archived'] and not row['suspended'],
                    'killed': is_killed_state(0, row['current_tag'] or ''), 'wrong_30d': 0,
                }
            for qid, count in db.execute(f'''SELECT question_id, COUNT(*) FROM history_projection
                    WHERE is_correct=0 AND review_date BETWEEN ? AND ? AND question_id IN ({marks})
                    GROUP BY question_id''', (start, today.isoformat(), *chunk)):
                if qid in states:
                    states[qid]['wrong_30d'] = count
    finally:
        db.close()
    return states


def importance(wrong_30d, unkilled):
    if wrong_30d >= HIGH_WRONG or unkilled >= HIGH_UNKILLED:
        return 'high'
    if wrong_30d >= MEDIUM_WRONG or unkilled >= MEDIUM_UNKILLED:
        return 'medium'
    return 'low'


def summarize(status, question_ids, states):
    """计入题为当前可用（未归档、未停用）的关联题；全部击杀即疑似解决，只是显示标记。"""
    counted = [states[q] for q in dict.fromkeys(question_ids) if q in states and states[q]['available']]
    total = len(counted)
    killed = sum(1 for s in counted if s['killed'])
    wrong = sum(s['wrong_30d'] for s in counted)
    suspected = total > 0 and killed == total
    level = None if suspected or status in QUIET else importance(wrong, total - killed)
    return {'killed': killed, 'total': total, 'suspected_resolved': suspected, 'wrong_30d': wrong, 'importance': level}


def attach(vault, problems, links, today=None):
    """为一组问题就地补 progress；links 为 {problem_id: [question_id]}，只查一次投影。"""
    states = question_states(vault, [q for qids in links.values() for q in qids], today)
    for problem in problems:
        problem['progress'] = summarize(problem['status'], links.get(problem['id'], []), states)
    return states
