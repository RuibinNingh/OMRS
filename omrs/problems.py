"""问题与多次错因；错因写入题目 Markdown，不改变学习状态。"""
import copy
import datetime
import hashlib
import json
import re
import time
import uuid
from . import problem_store as store, problem_graph
from .data_repository import storage_write, resolve_question
from .vault_lifecycle import storage, generation
from . import reflection_markdown as markdown
from . import problem_progress as progress

STATUSES = {'analyzing':'待分析', 'working':'处理中', 'verifying':'待验证', 'resolved':'已解决', 'parked':'搁置'}
ACTIONS = ('create_problem', 'update_problem', 'link_problem_questions', 'unlink_problem_questions', 'add_reflection_entry', 'revise_reflection_entry', 'add_problem_asset')
WEB_ACTIONS = ('manage_problems', 'manage_problem_links')


class ProblemConflict(ValueError):
    code = 'revision_conflict'
    status = 409


def text(value, maximum=20000, required=False):
    if not isinstance(value, str) or len(value) > maximum or required and not value.strip():
        raise ValueError('文本为空或超过长度限制')
    return value.strip()


def ids(value):
    if not isinstance(value, list) or len(value) > 100 or any(not isinstance(v,str) for v in value):
        raise ValueError('关联须为最多100个稳定身份的列表')
    return list(dict.fromkeys(value))


def _question(vault, qid):
    if not isinstance(qid, str) or not re.fullmatch(r'OP-\d+', qid):
        raise ValueError('必须提供稳定 question_id')
    row = resolve_question(vault, question_id=qid, include_archived=True)
    if not row:
        raise ValueError('题目不存在')
    return row


def _link(vault, db, pid, qids):
    count=0
    for qid in ids(qids):
        row = _question(vault, qid)
        count+=db.execute('INSERT OR IGNORE INTO links VALUES(?,?,?)', (pid, qid, row['uid'])).rowcount
    return count


def _reflection_link(vault,db,pid,qid,actor,now,retained=False):
    value=store.load(db,pid,'problem')
    if value.get('deleted_at') and retained:
        return
    _active(value)
    if _link(vault,db,pid,[qid]):
        value.update(revision=value['revision']+1,updated_at=now)
        store.save(db,'problem',value)
        event={'action':'reflection_link','at':now,'actor':actor,'generation':generation(vault),'reason':'错因记录关联题目','value':value}
        db.execute('INSERT INTO events(object_id,data) VALUES(?,?)',(pid,store.dumps(event)))


def _cas(value, data):
    if type(data.get('expected_revision')) is not int or data['expected_revision'] != value['revision']:
        raise ProblemConflict('内容已变化，请重新读取后再保存；草稿已保留')


def _active(value):
    if value.get('deleted_at'):
        raise ProblemConflict('问题已移入回收站，请恢复后再编辑或关联')


def _manage(vault, db, data, actor, now):
    """整批核对版本后再修改，回收站保留材料、错因与审计。"""
    operation = data.get('operation')
    targets = data.get('items')
    if operation not in ('trash', 'restore', 'status') or not isinstance(targets, list) or not 1 <= len(targets) <= 100:
        raise ValueError('批量操作须包含1至100个问题')
    values, seen = [], set()
    reason = text(data.get('reason', ''), 1000, operation == 'status')
    if operation == 'status' and (not isinstance(data.get('status'), str) or data['status'] not in STATUSES):
        raise ValueError('问题状态无效')
    for target in targets:
        if not isinstance(target, dict) or not isinstance(target.get('id'), str) or target['id'] in seen:
            raise ValueError('问题身份无效或重复')
        seen.add(target['id'])
        value = store.load(db, target['id'], 'problem')
        _cas(value, target)
        if operation == 'restore':
            if not value.get('deleted_at'):
                raise ProblemConflict('问题已恢复，请刷新列表')
        else:
            _active(value)
        values.append(value)
    for value in values:
        if operation == 'status':
            value['status'] = data['status']
        else:
            value['deleted_at'] = now if operation == 'trash' else None
        value.update(revision=value['revision'] + 1, updated_at=now)
        store.save(db, 'problem', value)
        event = {'action': {'trash': 'trash_problem', 'restore': 'restore_problem', 'status': 'update_problem'}[operation],
                 'at': now, 'actor': actor, 'generation': generation(vault),
                 'reason': reason or ('移入回收站' if operation == 'trash' else '从回收站恢复'), 'value': value}
        db.execute('INSERT INTO events(object_id,data) VALUES(?,?)', (value['id'], store.dumps(event)))
    return values


def _manage_links(vault, db, data, actor, now):
    """网页双向关联统一按问题分组。全量核对后才写边、版本和审计。"""
    items = data.get('items')
    if not isinstance(items, list) or not 1 <= len(items) <= 100:
        raise ValueError('每次须修改 1 至 100 条关联')
    targets, seen, additions = [], set(), {}
    count = 0
    for item in items:
        pid = item.get('id') if isinstance(item, dict) else None
        if not isinstance(pid, str) or pid in seen:
            raise ValueError('问题身份无效或重复')
        seen.add(pid)
        add, remove = item.get('add', []), item.get('remove', [])
        if ids(add) != add or ids(remove) != remove or set(add).intersection(remove):
            raise ValueError('同一关联不能重复提交或同时增删')
        if not add and not remove:
            raise ValueError('每个问题至少提供一条变更')
        count += len(add) + len(remove)
        if count > 100:
            raise ValueError('每次最多修改 100 条关联')
        if any(not re.fullmatch(r'OP-\d+', qid) for qid in add + remove):
            raise ValueError('请使用稳定的 question_id')
        value = store.load(db, pid, 'problem')
        _active(value)
        _cas(value, item)
        existing = {r[0] for r in db.execute('SELECT question_id FROM links WHERE problem_id=?', (pid,))}
        targets.append((value, [q for q in add if q not in existing], [q for q in remove if q in existing]))
        for qid in add:
            if qid not in additions:
                row = _question(vault, qid)
                if row['archived']:
                    raise ValueError('已归档题目不能新增关联')
                if not problem_graph.readable(vault, row):
                    raise ValueError('题目无法读取，不能新增关联')
                additions[qid] = row['uid']

    changed = []
    for value, add, remove in targets:
        if not add and not remove:
            continue
        pid = value['id']
        db.executemany('INSERT INTO links VALUES(?,?,?)', [(pid, q, additions[q]) for q in add])
        db.executemany('DELETE FROM links WHERE problem_id=? AND question_id=?', [(pid, q) for q in remove])
        value.update(revision=value['revision'] + 1, updated_at=now)
        store.save(db, 'problem', value)
        event = {'action': 'manage_problem_links', 'at': now, 'actor': actor, 'generation': generation(vault),
                 'reason': f'关联题目新增 {len(add)} 道，移除 {len(remove)} 道',
                 'add': add, 'remove': remove, 'value': value}
        db.execute('INSERT INTO events(object_id,data) VALUES(?,?)', (pid, store.dumps(event)))
        changed.append(value)
    return changed


def _occurred(value):
    if value in (None,''):
        return None
    if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):
        raise ValueError('发生日期必须为YYYY-MM-DD或留空')
    return datetime.date.fromisoformat(value).isoformat()


def _page(values, limit=50, cursor=0):
    limit, offset = min(100, max(1,int(limit))), max(0,int(cursor or 0))
    return {'items':values[offset:offset+limit], 'total':len(values), 'next_cursor':str(offset+limit) if offset+limit < len(values) else None}


def _entries(vault, question_id, db, content=None, *, timeline=False):
    from .question_update import _read
    row = resolve_question(vault, question_id=question_id, include_archived=True) if timeline else _question(vault, question_id)
    # 旧关联的题目缺失时，时间线仍可读已有历史，但不能把快照当作可编辑的当前正文。
    historical = timeline and not problem_graph.readable(vault, row)
    if content is None and not historical:
        try:
            content, _ = _read(vault, row)
        except FileNotFoundError:
            if not row.get('archived') and not timeline:
                raise
            historical = True
    if historical:
        from .ledger import get_blob
        content = (get_blob(vault, row.get('content_hash', '')) if row else None) or ''
    values = markdown.parse(content, question_id)
    seen = {v['id'] for v in values}
    if db:
        for raw in db.execute("SELECT data FROM objects WHERE kind='entry' AND question_id=?", (question_id,)):
            value = json.loads(raw[0])
            if value['id'] not in seen:
                value['revisions'] = [json.loads(r[0]) for r in db.execute(
                    'SELECT data FROM events WHERE object_id=? ORDER BY seq DESC', (value['id'],))]
                values.append(value)
    if not historical and not row.get('archived'):
        from .ledger import blob_hash
        current_hash = blob_hash(content)
        for value in values:
            value['content_hash'] = current_hash
    return values


def load_entry(vault, identity, db=None):
    if db is None:
        with store.connect(vault) as own:
            return load_entry(vault, identity, own) if own else _find_entry(vault, identity)
    row = db.execute("SELECT question_id FROM objects WHERE id=? AND kind IN ('entry','entry_ref')", (identity,)).fetchone()
    if row:
        return next((e for e in _entries(vault, row[0], db) if e['id'] == identity), None) or _missing_entry()
    return _find_entry(vault, identity, db)


def _missing_entry():
    raise ValueError('错因记录不存在，可能已在 Markdown 中移除')


def _find_entry(vault, identity, db=None):
    from .data_repository import mastery_rows
    for row in mastery_rows(vault, include_archived=True):
        found = next((e for e in _entries(vault, row['question_id'], db) if e['id'] == identity), None)
        if found:
            return found
    return _missing_entry()


@storage
def search(vault, query='', status='', question_id='', limit=50, cursor=0, sort='updated_desc', deleted='', related=False):
    if sort not in ('updated_desc', 'updated_asc', 'title', 'questions_desc') or deleted not in ('', 'only'):
        raise ValueError('排序或回收站筛选无效')
    with store.connect(vault) as db:
        values = [json.loads(r[0]) for r in db.execute("SELECT data FROM objects WHERE kind='problem'")] if db else []
        if question_id and db:
            linked = {r[0] for r in db.execute('SELECT problem_id FROM links WHERE question_id=?',(question_id,))}
            values = [v for v in values if v['id'] in linked]
        matched = set()
        if query.strip() and related and db:
            from .problem_search import linked_problems
            matched = linked_problems(vault, db, query)
        values = [v for v in values if v['id'] in matched or query.casefold() in (v['title']+' '+v['description_md']).casefold()]
        counts = {key: sum(not v.get('deleted_at') and v['status'] == key for v in values) for key in STATUSES}
        counts['all'] = sum(counts.values())
        counts['trash'] = sum(bool(v.get('deleted_at')) for v in values)
        values = [v for v in values if bool(v.get('deleted_at')) == (deleted == 'only') and (not status or v['status'] == status)]
        linked_counts = dict(db.execute('SELECT problem_id, COUNT(*) FROM links GROUP BY problem_id')) if db else {}
        for value in values:
            value['question_count'] = linked_counts.get(value['id'], 0)
        key = {'updated_desc': lambda v: (-v['updated_at'], v['id']), 'updated_asc': lambda v: (v['updated_at'], v['id']),
               'title': lambda v: (v['title'].casefold(), v['id']), 'questions_desc': lambda v: (-v['question_count'], -v['updated_at'], v['id'])}[sort]
        page = _page(sorted(values, key=key), limit, cursor)
        if not related:
            page_links = _links_of(db, [v['id'] for v in page['items']])
    if not related:
        progress.attach(vault, page['items'], page_links)
    return {**page, 'counts': counts}


def _links_of(db, problem_ids):
    links = {pid: [] for pid in problem_ids}
    for offset in range(0, len(problem_ids), 500):
        chunk = problem_ids[offset:offset+500]
        for pid, qid in db.execute(f"SELECT problem_id, question_id FROM links WHERE problem_id IN ({','.join('?'*len(chunk))}) ORDER BY rowid", chunk):
            links[pid].append(qid)
    return links


GRAPH_LIMIT = 500


@storage
def graph(vault, query='', status='', *, light=False, center='', depth=2, preview='', find='', limit=30, cursor=0, linked='', identities=''):
    """图谱读模型：未删除问题（最多500个，最近更新优先）、关联题与问题—题目边；不分页、不建库。"""
    if light:
        if find:
            from .problem_search import candidates
            return candidates(vault, find, query, limit, cursor, linked, identities)
        if preview:
            return problem_graph.preview(vault, preview)
        return problem_graph.read(vault, GRAPH_LIMIT, query, center, depth)
    if status and status not in STATUSES:
        raise ValueError('状态筛选无效')
    with store.connect(vault) as db:
        if not db:
            return {'problems': [], 'questions': [], 'links': [], 'total': 0, 'truncated': False}
        values = [json.loads(r[0]) for r in db.execute("SELECT data FROM objects WHERE kind='problem'")]
        values = [v for v in values if not v.get('deleted_at') and (not status or v['status'] == status)
                  and query.casefold() in (v['title']+' '+v['description_md']).casefold()]
        values.sort(key=lambda v: (-v['updated_at'], v['id']))
        total = len(values)
        values = values[:GRAPH_LIMIT]
        links = _links_of(db, [v['id'] for v in values])
        snapshots = {qid: uid for qid, uid in db.execute('SELECT question_id, uid FROM links')}
    states = progress.attach(vault, values, links)
    qids = list(dict.fromkeys(q for v in values for q in links[v['id']]))
    questions = [{'question_id': q, 'uid': states[q]['uid'] if q in states else snapshots.get(q, ''),
                  'killed': bool(states.get(q, {}).get('killed')), 'available': bool(states.get(q, {}).get('available'))} for q in qids]
    return {'problems': [{'id': v['id'], 'title': v['title'], 'status': v['status'], 'updated_at': v['updated_at'], 'progress': v['progress']} for v in values],
            'questions': questions, 'links': [[v['id'], q] for v in values for q in links[v['id']]],
            'total': total, 'truncated': total > len(values)}


@storage
def get(vault, identity):
    with store.connect(vault) as db:
        value = store.load(db, identity, 'problem')
        value['questions'] = []
        for link in db.execute('SELECT * FROM links WHERE problem_id=?',(identity,)):
            row = resolve_question(vault, question_id=link['question_id'], include_archived=True)
            value['questions'].append({'question_id':link['question_id'], 'uid':row['uid'] if row else link['uid'], 'available':problem_graph.readable(vault, row)})
        states = progress.attach(vault, [value], {identity: [q['question_id'] for q in value['questions']]})
        for question in value['questions']:
            question['killed'] = bool(states.get(question['question_id'], {}).get('killed'))
        value['events'] = [json.loads(r[0]) for r in db.execute('SELECT data FROM events WHERE object_id=? ORDER BY seq DESC LIMIT 100',(identity,))]
        qids = {q['question_id'] for q in value['questions']}
        qids.update(r[0] for r in db.execute("SELECT DISTINCT question_id FROM objects WHERE kind IN ('entry','entry_ref')"))
        value['entries'] = [e for qid in qids for e in _entries(vault, qid, db, timeline=True) if identity in e.get('problem_ids', [])]
        return value


@storage
def reflections(vault, question_id, limit=50, cursor=0):
    with store.connect(vault) as db:
        values = _entries(vault, question_id, db)
        return _page(sorted(values,key=lambda v:(v.get('created_at') or 0, v['id']),reverse=True),limit,cursor)


@storage_write
def migrate_legacy(vault):
    """启动将旧数据库记录归入原题；只转换仍有工作文件的题目，重复执行无副作用。"""
    with store.connect(vault) as db:
        values = [json.loads(r[0]) for r in db.execute("SELECT data FROM objects WHERE kind='entry'")] if db else []
    done = set()
    for value in values:
        qid = value['question_id']
        if qid in done or _question(vault, qid).get('archived'):
            continue
        execute(vault, 'revise_reflection_entry', {'id':value['id'], 'expected_revision':value['revision'],
                'reason':'将旧错因记录归入题目 Markdown', 'request_id':'reflection-migration:' + qid}, actor={'kind':'migration'})
        done.add(qid)
    return len(done)


@storage_write
def execute(vault, action, data, actor=None, review=None):
    from .reflection_journal import recover_pending
    recover_pending(vault)
    try:
        return _execute(vault, action, data, actor, review)
    except Exception:
        recover_pending(vault)
        raise


def _execute(vault, action, data, actor=None, review=None):
    if action not in ACTIONS + WEB_ACTIONS or not isinstance(data,dict):
        raise ValueError('不支持的问题操作')
    actor = dict(actor or {'kind':'web'})
    if action in WEB_ACTIONS and actor.get('kind') != 'web':
        raise ValueError('批量管理与回收站操作仅支持用户在网页执行')
    request_id = text(data.get('request_id',''),120,True)
    digest = hashlib.sha256(store.dumps([action,data,actor]).encode()).hexdigest()
    with store.connect(vault,True) as db:
        previous = db.execute('SELECT digest,result FROM receipts WHERE request_id=?',(request_id,)).fetchone()
        if previous:
            if previous['digest'] != digest:
                raise ProblemConflict('同一请求编号对应不同内容')
            return {**json.loads(previous['result']), 'reused':True}
        now = time.time()
        ai = actor.get('kind') in ('agent','mcp')
        if action in WEB_ACTIONS:
            handler = _manage_links if action == 'manage_problem_links' else _manage
            value = handler(vault, db, data, actor, now)
            kind = 'problems'
        elif action == 'create_problem':
            value = {'id':'PRB-'+uuid.uuid4().hex, 'title':text(data.get('title',''),160,True),
                     'description_md':text(data.get('description_md','')), 'status':'analyzing',
                     'subject':text(data.get('subject',''),80), 'basis':'ai_hypothesis' if ai else 'user_confirmed',
                     'revision':1, 'created_at':now, 'updated_at':now, 'source':actor}
            if data.get('status','analyzing') not in STATUSES:
                raise ValueError('问题状态无效')
            value['status'] = data.get('status','analyzing')
            _link(vault, db, value['id'], data.get('question_ids',[]))
            kind = 'problem'
        elif action in ('update_problem','link_problem_questions','unlink_problem_questions'):
            value = store.load(db,data.get('id'),'problem')
            _cas(value,data)
            _active(value)
            if action == 'update_problem':
                for key,cap in [('title',160),('description_md',20000),('subject',80)]:
                    if key in data:
                        value[key] = text(data[key],cap,key=='title')
                if 'status' in data and data['status'] != value['status']:
                    if data['status'] not in STATUSES:
                        raise ValueError('问题状态无效')
                    text(data.get('reason',''),1000,True)
                    value['status'] = data['status']
                if 'basis' in data and not ai:
                    if data['basis'] not in ('user_confirmed','ai_hypothesis'):
                        raise ValueError('依据类型无效')
                    text(data.get('reason',''),1000,True)
                    value['basis'] = data['basis']
                if ai and any(k in data for k in ('title','description_md','subject')):
                    value['basis']='ai_hypothesis'
            else:
                qids = ids(data.get('question_ids',[]))
                if action.startswith('unlink'):
                    for qid in qids:
                        db.execute('DELETE FROM links WHERE problem_id=? AND question_id=?',(value['id'],qid))
                else:
                    _link(vault,db,value['id'],qids)
            value['revision'] += 1
            value['updated_at'] = now
            kind = 'problem'
        elif action == 'add_reflection_entry':
            qid = data.get('question_id')
            _question(vault,qid)
            pids = ids(data.get('problem_ids',[]))
            recurrence = data.get('recurrence_of','')
            previous_entry = load_entry(vault,recurrence,db) if recurrence else {}
            if recurrence and previous_entry['question_id'] != qid:
                raise ValueError('再次发生必须引用同一道题的记录')
            for pid in pids:
                _reflection_link(vault,db,pid,qid,actor,now,retained=pid in previous_entry.get('problem_ids',[]))
            occurred = _occurred(data.get('occurred_at'))
            value = {'id':'REF-'+uuid.uuid4().hex,'question_id':qid, 'content_md':text(data.get('content_md',''),20000,True),
                     'problem_ids':pids,'recurrence_of':recurrence, 'occurred_at':occurred,
                     'created_at':now,'updated_at':now,'revision':1,'withdrawn':False,'source':actor,
                     'basis':'ai_hypothesis' if ai else 'user_confirmed'}
            kind = 'entry'
        elif action == 'revise_reflection_entry':
            value = copy.deepcopy(load_entry(vault,data.get('id'),db))
            _cas(value,data)
            text(data.get('reason',''),1000,True)
            if 'content_md' in data:
                value['content_md'] = text(data['content_md'],20000,True)
            if 'problem_ids' in data:
                pids=ids(data['problem_ids'])
                for pid in pids:
                    _reflection_link(vault,db,pid,value['question_id'],actor,now,retained=pid in value.get('problem_ids',[]))
                value['problem_ids']=pids
            if 'withdrawn' in data:
                if type(data['withdrawn']) is not bool:
                    raise ValueError('撤回标志无效')
                value['withdrawn'] = data['withdrawn']
            if 'occurred_at' in data:
                value['occurred_at']=_occurred(data['occurred_at'])
            if 'basis' in data and not ai:
                if data['basis'] not in ('user_confirmed','ai_hypothesis'):
                    raise ValueError('依据类型无效')
                value['basis']=data['basis']
            if ai and value['basis']=='user_confirmed':
                value['basis']='ai_hypothesis'
            value.update(revision=value['revision']+1,updated_at=now)
            kind = 'entry'
        else:
            from .problem_assets import save
            value = save(vault,data)
            kind = 'asset'
        pending = None
        if action not in WEB_ACTIONS:
            event = {'action':action,'at':now,'actor':actor,'generation':generation(vault), 'reason':data.get('reason',''),
                     'value':{k:v for k,v in value.items() if k not in ('revisions', 'content_hash')}}
            if kind == 'entry':
                from .question_update import _read
                from .reflection_journal import stage
                row = _question(vault, value['question_id'])
                if row.get('archived'):
                    raise ValueError('题目已归档，不能修改其 Markdown 错因')
                before, _ = _read(vault, row)
                from .ledger import blob_hash
                current_hash = blob_hash(before)
                if any(expected and expected != current_hash for expected in
                       (data.get('expected_content_hash'), value.get('content_hash'))):
                    raise ProblemConflict('题目 Markdown 已变化，请重新读取错因记录；草稿已保留')
                entries = _entries(vault, value['question_id'], db, content=before)
                value['revisions'] = [event] + value.get('revisions', [])
                entries = [e for e in entries if e['id'] != value['id']] + [value]
                after = markdown.replace(before, entries)
                pending = stage(vault, row, before, after, request_id, digest, actor)
                value['content_hash'] = blob_hash(after)
                for entry in entries:
                    store.save(db, 'entry_ref', {'id':entry['id'], 'question_id':entry['question_id']})
            else:
                store.save(db,kind,value)
            db.execute('INSERT INTO events(object_id,data) VALUES(?,?)',(value['id'],store.dumps(event)))
        result = {kind:value,'wrote':True,'request_id':request_id}
        db.execute('INSERT INTO receipts VALUES(?,?,?)',(request_id,digest,store.dumps(result)))
        if review:
            db.execute('INSERT INTO ai_review_receipts VALUES(?,?,?)',(review['operation_id'],review['effective_digest'],store.dumps(result)))
    if pending:
        from .reflection_journal import finish
        finish(vault, *pending)
    return result
