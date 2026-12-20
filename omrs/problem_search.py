"""工作台全库搜索。按需从题目当前投影读取题干，排除答案、备注和历史错因。"""
import os
from contextlib import closing
from itertools import zip_longest

from . import ledger, problem_store
from .content_history import read_question_file
from .problem_graph import _network, readable


def _stem(content):
    from .agent.tools.common import norm, sections_of, text_only
    text = text_only(sections_of(content)['题目'])
    return ' '.join(text.split()), norm(text)


def _text(vault, row):
    content = row['content']
    key = row['content_hash'] or ''
    if content is None:
        try:
            content = read_question_file(vault, dict(row))
        except (OSError, ValueError):
            return '', ''
        if key and ledger.blob_hash(content) != key:
            return '', ''
    return _stem(content)


def _question_matches(vault, query, snapshots=None):
    """snapshots 非空时仅取有关联的题，包含归档和缺失身份的历史快照。"""
    from .agent.tools.common import norm
    keyword, wanted = norm(query), query.casefold()
    pending = dict(snapshots) if snapshots is not None else None
    if os.path.isfile(ledger.ledger_path(vault)):
        columns = 'q.question_id, q.uid, q.subject, q.category, q.archived, q.file_path'
        sql = (f'SELECT {columns}, q.content_hash, b.content FROM question_projection q '
               'LEFT JOIN blobs b ON b.hash=q.content_hash') if query else f'SELECT {columns} FROM question_projection q'
        with closing(ledger.connect(vault)) as db:
            identities = list(pending) if pending is not None else None
            for start in range(0, len(identities) if identities is not None else 1, 500):
                chunk = identities[start:start + 500] if identities is not None else []
                condition = "q.question_id IN (" + ','.join('?' * len(chunk)) + ")" if chunk else 'q.archived=0'
                for row in db.execute(f'{sql} WHERE {condition} ORDER BY q.updated_seq DESC, q.question_id', chunk):
                    qid = row['question_id']
                    if pending is not None:
                        pending.pop(qid, None)
                    meta = [row['uid'], qid]
                    if snapshots is None:
                        meta.extend((row['subject'], row['category']))
                    text, normalized = _text(vault, row) if query and not row['archived'] else ('', '')
                    if query and wanted not in ' '.join(meta).casefold() and not (keyword and keyword in normalized):
                        continue
                    pos = max(0, text.casefold().find(wanted) - 18)
                    yield {'kind': 'question', 'question_id': qid, 'uid': row['uid'],
                           'category': row['category'], 'subject': row['subject'], 'excerpt': text[pos:pos + 100]}, {
                               'archived': row['archived'], 'file_path': row['file_path']}
    for qid, uid in (pending or {}).items():
        if wanted in (uid + ' ' + qid).casefold():
            yield {'kind': 'question', 'question_id': qid, 'uid': uid, 'excerpt': ''}, None


def linked_problems(vault, db, query):
    rows = db.execute('SELECT question_id, uid, problem_id FROM links').fetchall()
    snapshots = {qid: uid for qid, uid, _ in rows}
    matches = {v['question_id'] for v, _ in _question_matches(vault, query.strip(), snapshots)}
    return {pid for qid, _, pid in rows if qid in matches}


def candidates(vault, find, query, limit, cursor, linked, identities):
    from .problems import _page
    if find not in ('all', 'questions', 'problems'):
        raise ValueError('未知的图谱搜索范围')
    query = query.strip()
    problems, questions, files = [], [], {}
    wanted = set(identities.split(',')) if identities else set()
    if len(wanted) > 100:
        raise ValueError('一次最多核对 100 个问题')
    if find != 'questions':
        with problem_store.connect(vault) as db:
            values, by_problem, snapshots, degree = _network(db, query)
        for value in values:
            if (linked and linked not in by_problem[value['id']]) or (wanted and value['id'] not in wanted):
                continue
            text = value.pop('description_md') or ''
            if query.casefold() in (value['title'] + ' ' + text).casefold():
                problems.append({**value, 'kind': 'problem', 'excerpt': text[:100],
                                 'question_count': len(by_problem[value['id']])})
    if find == 'all':
        for q, row in _question_matches(vault, query, snapshots):
            files[q['question_id']] = row
            questions.append({**q, 'problem_count': degree[q['question_id']]})
    if find == 'questions':
        matches = None
        if linked:
            with problem_store.connect(vault) as db:
                problem = problem_store.load(db, linked, 'problem')
                if problem.get('deleted_at'):
                    raise ValueError('该问题已移入回收站')
                matches = dict(db.execute('SELECT question_id,uid FROM links WHERE problem_id=?', (linked,)))
        for q, row in _question_matches(vault, query, matches):
            files[q['question_id']] = row
            questions.append(q)
    # 混合搜索两种命中交错，避免许多同名问题把题号命中挤到末页。
    items = [item for pair in zip_longest(problems, questions) for item in pair if item]
    page = _page(items, limit, cursor)
    # 只为当前页核对可读性，不向前端返回工作文件路径。
    for item in page['items']:
        if item['kind'] == 'question':
            item['available'] = readable(vault, files[item['question_id']])
    return page
