"""工作台的关联读模型。只查问题事实和题目身份，不依赖作答或记忆投影。"""
import os
from collections import Counter, defaultdict
from contextlib import closing

from . import ledger, problem_store


def _questions(vault, ids, snapshots, degree):
    rows = {}
    if ids and os.path.isfile(ledger.ledger_path(vault)):
        with closing(ledger.connect(vault)) as db:
            for start in range(0, len(ids), 500):
                chunk = ids[start:start + 500]
                marks = ','.join('?' * len(chunk))
                for row in db.execute(f'''SELECT question_id,uid,subject,category,archived
                        FROM question_projection WHERE question_id IN ({marks})''', chunk):
                    rows[row['question_id']] = row
    result = []
    for qid in ids:
        row = rows.get(qid)
        result.append({'question_id': qid, 'uid': row['uid'] if row else snapshots.get(qid) or qid,
                       'subject': row['subject'] if row else '', 'category': row['category'] if row else '',
                       'available': bool(row and not row['archived']), 'problem_count': degree[qid]})
    return result


def _network(db, query):
    """有效边包括最近范围之外的问题，不包含回收站。"""
    values, by_problem, snapshots, degree = [], defaultdict(list), {}, Counter()
    if db:
        db.execute('BEGIN')
        for row in db.execute("""SELECT id, json_extract(data,'$.title') AS title,
                json_extract(data,'$.revision') AS revision, json_extract(data,'$.updated_at') AS updated_at,
                CASE WHEN ? THEN json_extract(data,'$.description_md') END AS description_md
                FROM objects WHERE kind='problem' AND NOT coalesce(json_extract(data,'$.deleted_at'), 0)
                ORDER BY updated_at DESC, id""", (bool(query),)):
            values.append(dict(row))
        active = {v['id'] for v in values}
        for pid, qid, uid in db.execute('SELECT problem_id,question_id,uid FROM links ORDER BY rowid'):
            if pid in active:
                by_problem[pid].append(qid)
                degree[qid] += 1
                snapshots[qid] = uid
    return values, by_problem, snapshots, degree


def _local(values, by_problem, center, depth):
    if depth not in (1, 2):
        raise ValueError('局部层数须为 1 或 2')
    if any(v['id'] == center for v in values):
        qids = set(by_problem[center])
        problem_ids = {center}
        if depth == 2:
            problem_ids.update(pid for pid, links in by_problem.items() if qids.intersection(links))
    else:
        qids = {center}
        problem_ids = {pid for pid, links in by_problem.items() if center in links}
        if not problem_ids:
            raise ValueError('该节点已不在图谱中，请刷新全图')
        if depth == 2:
            qids.update(q for pid in problem_ids for q in by_problem[pid])
    return [v for v in values if v['id'] in problem_ids], qids


def read(vault, limit, query='', center='', depth=2):
    with problem_store.connect(vault) as db:
        values, by_problem, snapshots, degree = _network(db, '' if center else query)
    if query and not center:
        values = [v for v in values if query.casefold() in (v['title'] + ' ' + v['description_md']).casefold()]
    total, selected = len(values), None
    if center:
        values, selected = _local(values, by_problem, center, depth)
    else:
        values = values[:limit]
    links = []
    for v in values:
        v.pop('description_md')
        v['question_count'] = len(by_problem[v['id']])
        links.extend([v['id'], q] for q in by_problem[v['id']] if selected is None or q in selected)
    ids = list(dict.fromkeys(q for _, q in links))
    return {'problems': values, 'questions': _questions(vault, ids, snapshots, degree),
            'links': links, 'total': total, 'truncated': not center and total > len(values), 'center': center, 'depth': depth if center else 0}
