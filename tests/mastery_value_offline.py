"""只读复制Vault，在双版本临时克隆中验收掌握度升级与选题兼容。"""
import argparse
from contextlib import closing
from datetime import date, datetime
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from urllib.request import urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SQLITE_HEADER = b'SQLite format 3\0'
SKIP_DIRS = {'__pycache__', 'cache', 'caches', 'tmp', 'temp', 'backups', 'backup', 'training', 'train', 'models', '.omrs-test-training'}
DISPLAY_FIELDS = {'mastery', 'decayed_mastery', 'mastery_semantics', 'value_pool', 'value_rank', 'value_score', 'value_reason', 'in_plan'}


def digest_bytes(value):
    return hashlib.sha256(value).hexdigest()


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def file_digest(path):
    sha = hashlib.sha256()
    with open(path, 'rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            sha.update(chunk)
    return sha.hexdigest()


def inventory(vault):
    """源端只用普通文件rb，连只读SQLite连接也不创建。"""
    root = Path(vault).resolve()
    data = root / '错题'
    if not data.is_dir() or data.is_symlink():
        raise ValueError('源Vault缺少普通错题目录')
    result = {}
    for current, dirs, files in os.walk(data, followlinks=False):
        relative = Path(current).relative_to(data)
        inside_private = relative.parts[:1] == ('.omrs',)
        dirs[:] = sorted(name for name in dirs if name != '__pycache__' and not (inside_private and name in SKIP_DIRS))
        for name in dirs:
            if Path(current, name).is_symlink():
                raise ValueError('Vault数据目录含链接，拒绝跟随')
        for name in sorted(files):
            if name.endswith(('.lock', '.tmp')) or name.startswith('.omrs-maintenance'):
                continue
            path = Path(current, name)
            before = path.lstat()
            if not stat.S_ISREG(before.st_mode):
                raise ValueError('Vault数据含链接或特殊文件')
            with path.open('rb') as stream:
                head = stream.read(512)
            checksum = file_digest(path)
            after = path.lstat()
            identity = lambda info: (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
            if identity(before) != identity(after):
                raise RuntimeError('读取源文件期间发生变化')
            if name.endswith('-journal') and any(head[:28]):
                raise RuntimeError('源存在活动或热rollback journal')
            result[str(path.relative_to(root))] = {
                'dev': before.st_dev, 'inode': before.st_ino, 'size': before.st_size,
                'mtime_ns': before.st_mtime_ns, 'sha256': checksum, 'sqlite': head.startswith(SQLITE_HEADER),
            }
    return result


def stable_snapshot(source_vault, destination, *, attempts=3):
    source = Path(source_vault).resolve()
    target = Path(destination).resolve()
    if target == source or target.is_relative_to(source) or source.is_relative_to(target):
        raise ValueError('快照输出不得位于只读源内')
    failures = []
    for attempt in range(1, attempts + 1):
        stage = Path(tempfile.mkdtemp(prefix='omrs-mastery-quarantine-', dir=target.parent))
        quarantine, final = stage / 'quarantine', stage / 'final'
        quarantine.mkdir()
        final.mkdir()
        try:
            before = inventory(source)
            databases = {name for name, info in before.items() if info['sqlite']}
            sidecars = {name + suffix for name in databases for suffix in ('-wal', '-shm', '-journal')}
            for name, info in before.items():
                if name in sidecars and name.endswith('-shm'):
                    continue
                copied = quarantine / name
                copied.parent.mkdir(parents=True, exist_ok=True)
                with (source / name).open('rb') as src, copied.open('xb') as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
                if file_digest(copied) != info['sha256']:
                    raise RuntimeError('中转字节与窗口前源清单不同')
            after = inventory(source)
            if before != after:
                raise RuntimeError('复制窗口源清单、库集合、身份、时间或内容发生变化')
            for name in before:
                if name in databases or name in sidecars:
                    continue
                dst = final / name
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(quarantine / name, dst)
            for name in sorted(databases):
                dst = final / name
                dst.parent.mkdir(parents=True, exist_ok=True)
                # 仅中转库允许恢复WAL/创建SHM，再用SQLite backup生成最终库。
                with closing(sqlite3.connect(quarantine / name)) as original, closing(sqlite3.connect(dst)) as backup:
                    if original.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                        raise RuntimeError('中转SQLite完整性失败')
                    original.backup(backup)
                    if backup.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                        raise RuntimeError('最终SQLite完整性失败')
            if inventory(source) != before:
                raise RuntimeError('快照收束时源发生变化')
            if target.exists():
                raise ValueError('快照目标已存在，拒绝覆盖')
            shutil.move(str(final), target)
            return {'attempts': attempt, 'retries': failures, 'source_files': len(before),
                    'databases': sorted(databases), 'manifest': before, 'source_unchanged': True}
        except (OSError, RuntimeError, sqlite3.Error) as error:
            failures.append({'attempt': attempt, 'reason': str(error)[:300]})
            if attempt == attempts:
                raise RuntimeError('只读快照三次重试后仍失败：' + json.dumps(failures, ensure_ascii=False)) from error
            time.sleep(.2)
        finally:
            shutil.rmtree(stage)


def _cell(value):
    return digest_bytes(encoded({'type': type(value).__name__, 'value': value.hex() if isinstance(value, bytes) else value}))


def raw_commits(db):
    columns = [row[1] for row in db.execute('PRAGMA table_info(commits)')]
    rows = []
    for row in db.execute('SELECT * FROM commits ORDER BY seq'):
        values = dict(zip(columns, row))
        rows.append({'seq': values['seq'], 'columns': {key: _cell(value) for key, value in values.items()}})
    return {'columns': columns, 'rows': rows}


def projection_facts(db):
    result = {}
    for table in ('question_projection', 'mastery_projection', 'history_projection', 'session_projection', 'op_results',
                  'question_labels', 'question_knowledge_points', 'projection_review_corrections', 'projection_session_corrections'):
        columns = [row[1] for row in db.execute(f'PRAGMA table_info({table})')]
        if not columns:
            raise RuntimeError(f'离线比较缺少业务表：{table}')
        ignored = {'mastery', 'updated_seq'} if table == 'mastery_projection' else set()
        rows = []
        for row in db.execute(f'SELECT * FROM {table}'):
            values = dict(zip(columns, row))
            rows.append(digest_bytes(encoded({key: _cell(value) for key, value in values.items() if key not in ignored})))
        result[table] = {'columns': [column for column in columns if column not in ignored], 'rows': sorted(rows), 'count': len(rows)}
    return result


def comparison_value(value, key=''):
    if isinstance(value, dict):
        return {name: comparison_value(item, name) for name, item in value.items() if name not in DISPLAY_FIELDS}
    if isinstance(value, list):
        return [comparison_value(item) for item in value]
    if isinstance(value, str) and key in ('text', 'why'):
        return value.replace('回忆', '记忆预测')
    return value


def _worker(args):
    """所有业务模块仅从指定树导入，并且只连接临时克隆。"""
    sys.path.insert(0, str(Path(args.tree).resolve()))
    vault = str(Path(args.worker_vault).resolve())
    today = date.fromisoformat(args.date)
    if not Path(vault).is_relative_to(Path(args.out).resolve().parent):
        raise ValueError('工作库必须位于本次证据目录内')
    os.environ.pop('OMRS_SYSTEMD_SERVICE', None)
    os.environ.pop('OMRS_BOXDETECT_CONTROL', None)
    allowed = set()
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex
    original_sendto = socket.socket.sendto

    def safe_address(address):
        return isinstance(address, tuple) and address[0] in ('127.0.0.1', '::1', 'localhost') and address[1] in allowed

    def local_connect(sock, address):
        if not safe_address(address):
            raise OSError('离线演练禁止出站连接')
        return original_connect(sock, address)

    def local_connect_ex(sock, address):
        if not safe_address(address):
            raise OSError('离线演练禁止出站连接')
        return original_connect_ex(sock, address)

    def local_sendto(sock, data, *params):
        if not params or not safe_address(params[-1]):
            raise OSError('离线演练禁止UDP和外部连接')
        return original_sendto(sock, data, *params)

    def no_process(*a, **kw):
        raise RuntimeError('离线业务进程禁止启动模型、网关或训练控制子进程')

    socket.socket.connect, socket.socket.connect_ex, socket.socket.sendto = local_connect, local_connect_ex, local_sendto
    subprocess.Popen = no_process
    os.system, os.posix_spawn, os.posix_spawnp = no_process, no_process, no_process
    import omrs.common as common
    common.business_today = lambda *a, **kw: today
    from omrs import config_repository, ledger, planner_repository, projections, scheduling
    from omrs.cli import OMRSTCPServer
    from omrs.server import OMRSHandler
    for module in list(sys.modules.values()):
        if getattr(module, '__name__', '').startswith('omrs.') and hasattr(module, 'business_today'):
            module.business_today = common.business_today
    database = Path(vault, '错题', '.omrs', 'ledger.db')
    with closing(sqlite3.connect(database)) as db:
        original = raw_commits(db)
        source_facts = projection_facts(db)
        source_version = db.execute('SELECT projector_version FROM projection_meta').fetchone()
    source_tuning_hash = digest_bytes(encoded(common.load_tuning(vault)))
    source_config_hash = digest_bytes(encoded(common.load_config(vault)))
    verification = ledger.verify_ledger(vault)
    if not verification['valid']:
        raise RuntimeError('临时快照原链／blob校验失败')
    config_repository.initialize(vault)
    plan = planner_repository.load_plan(vault, today)
    tuning_hash = digest_bytes(encoded(common.load_tuning(vault)))
    with ledger.connect(vault) as db:
        initialized = raw_commits(db)
        facts = projection_facts(db)
        initial_mastery = [list(row) for row in db.execute('SELECT question_id,mastery FROM mastery_projection ORDER BY question_id')]
        meta = dict(db.execute('SELECT * FROM projection_meta').fetchone())
        additions = []
        for row in db.execute('SELECT * FROM commits WHERE seq>? ORDER BY seq', (original['rows'][-1]['seq'] if original['rows'] else 0,)):
            payload = json.loads(row['payload_json'])
            additions.append({'seq': row['seq'], 'type': row['commit_type'], 'prev_hash': row['prev_hash'],
                              'changed_keys': payload.get('changed_keys'), 'projection_version': payload.get('recalculation', {}).get('projection_version')})
        old_head = db.execute('SELECT commit_hash FROM commits WHERE seq=?', (original['rows'][-1]['seq'],)).fetchone()[0] if original['rows'] else None
    if args.worker == 'prepare':
        Path(args.worker_out).write_text(json.dumps({'original': original, 'initialized': initialized,
            'additions': additions, 'source_tuning_hash': source_tuning_hash, 'tuning_hash': tuning_hash,
            'source_config_hash': source_config_hash, 'config_hash': digest_bytes(encoded(common.load_config(vault))),
            'source_facts': source_facts, 'facts': facts, 'source_version': source_version[0] if source_version else None,
            'valid': True}, ensure_ascii=False, indent=2))
        return
    cases = {}

    baseline_values = {item['question_id']: {key: item.get(key) for key in DISPLAY_FIELDS-{'mastery', 'decayed_mastery', 'mastery_semantics', 'in_plan'}} for item in plan.items}

    def recommend(name, **options):
        value = scheduling.generate_recommendations(vault, **{'due_count': 0, 'prof_count': 0, **options})
        if ledger.PROJECTOR_VERSION == 'ledger-v7':
            for item in value['today']['items'] + value['due'] + value['proficiency']:
                current_values = {key: item.get(key) for key in DISPLAY_FIELDS-{'mastery', 'decayed_mastery', 'mastery_semantics', 'in_plan'}}
                if current_values != baseline_values[item['question_id']]:
                    raise RuntimeError('基础价值随筛选／题量／占位重编号')
        normalized = comparison_value(value)
        cases[name] = {'sha256': digest_bytes(encoded(normalized)), 'selection': [
            [item['question_id'], item['_source'], item.get('kind')] for item in value['today']['items']]}

    for count in (0, 5, 10, 20, 25, 30, None):
        recommend('count-' + str(count), count=count)
    recommend('legacy-candidate-lists', due_count=1000, prof_count=1000, count=10)
    for subject in sorted({item['subject'] for item in plan.items})[:4]:
        recommend('subject-' + subject, subject=subject, count=10)
    recommend('exclude', count=10, exclude_uids=[item['uid'] for item in plan.items[:2]])
    occupied = planner_repository._session_capacity

    def occupied_fixture(*params):
        existing, pending = occupied(*params)
        additional = {item['uid'] for item in plan.items[:2]} - existing
        return existing | additional, pending + len(additional)

    from unittest.mock import patch
    with patch.object(planner_repository, '_session_capacity', occupied_fixture):
        recommend('occupied-10', count=10)
        recommend('occupied-suggested', count=None)
    from omrs.planner import plan_batch
    for count in (5, 10, 20):
        value = comparison_value(plan_batch(plan, count=count, eligible_uids={item['uid'] for item in plan.items[::2]}))
        cases['explicit-subset-' + str(count)] = {'sha256': digest_bytes(encoded(value)),
            'selection': [[item['question_id'], item['_source'], item.get('kind')] for item in value['items']]}
    lowest = []
    with ledger.connect(vault) as db:
        for item in sorted((i for i in plan.items if i.get('mastery') is not None), key=lambda i: (i['mastery'], i['question_id']))[:20]:
            review = db.execute('SELECT review_date,sub_score,is_correct FROM history_projection WHERE question_id=? ORDER BY rowid DESC LIMIT 1', (item['question_id'],)).fetchone()
            lowest.append({key: item.get(key) for key in ('uid', 'question_id', 'mastery', 'last_review', 'value_pool', 'value_rank')}
                          | {'last_feedback': dict(review) if review else None})
    versions = []
    for force in (False, True, True, False):
        config_repository.initialize(vault)
        projections.rebuild_projection(vault, force=force)
        with ledger.connect(vault) as db:
            versions.append({'commits': raw_commits(db), 'facts': projection_facts(db),
                             'mastery': [list(row) for row in db.execute('SELECT question_id,mastery FROM mastery_projection ORDER BY question_id')]})
    if any(version['commits'] != initialized or version['facts'] != facts for version in versions):
        raise RuntimeError('重复初始化／两次重放破坏审计或业务幂等')
    if any(version['mastery'] != initial_mastery for version in versions):
        raise RuntimeError('掌握度重放不幂等')
    OMRSHandler.vault_path, OMRSHandler.listen_external = vault, False
    with OMRSTCPServer(('127.0.0.1', 0), OMRSHandler) as server:
        port = server.server_address[1]
        allowed.add(port)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urlopen(f'http://127.0.0.1:{port}/api/stats', timeout=30) as response:
                http_stats = json.load(response)
            if len(http_stats['items']) < len(plan.items):
                raise RuntimeError('隔离HTTP快照缺少活动题')
        finally:
            server.shutdown()
            thread.join(timeout=10)
    with ledger.connect(vault) as db:
        if raw_commits(db) != initialized or projection_facts(db) != facts:
            raise RuntimeError('只读HTTP请求意外改变Ledger或业务投影')
        if [list(row) for row in db.execute('SELECT question_id,mastery FROM mastery_projection ORDER BY question_id')] != initial_mastery:
            raise RuntimeError('只读HTTP请求意外改变掌握度')
    if not ledger.verify_ledger(vault)['valid']:
        raise RuntimeError('重放及HTTP后的链／blob校验失败')
    Path(args.worker_out).write_text(json.dumps({'original': original, 'initialized': initialized, 'additions': additions,
        'old_head': old_head, 'facts': facts, 'projection_version': meta['projector_version'], 'tuning_hash': tuning_hash,
        'mastery_hash': digest_bytes(encoded(initial_mastery)), 'cases': cases, 'lowest': lowest,
        'idempotent_replays': 2, 'http_port': port, 'valid': True}, ensure_ascii=False, indent=2))


def _run_worker(tree, vault, out, today, mode='compare'):
    result = out / (mode + '.json')
    command = [sys.executable, str(Path(__file__).resolve()), '--worker', mode, '--tree', str(tree), '--worker-vault', str(vault),
               '--worker-out', str(result), '--date', today.isoformat(), '--out', str(out)]
    out.mkdir(parents=True, exist_ok=True)
    env = {key: value for key, value in os.environ.items() if key not in ('OMRS_SYSTEMD_SERVICE', 'OMRS_BOXDETECT_CONTROL')}
    with (out / (mode + '.log')).open('w') as log:
        subprocess.run(command, cwd=tree, env=env, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=240)
    return json.loads(result.read_text())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument('--synthetic', action='store_true')
    sources.add_argument('--source-vault')
    parser.add_argument('--reference-ref', default='ab7883e')
    parser.add_argument('--date')
    parser.add_argument('--out', required=True)
    parser.add_argument('--worker', choices=('prepare', 'compare'), help=argparse.SUPPRESS)
    parser.add_argument('--tree', help=argparse.SUPPRESS)
    parser.add_argument('--worker-vault', help=argparse.SUPPRESS)
    parser.add_argument('--worker-out', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        _worker(args)
        return
    if not args.synthetic and not args.source_vault:
        parser.error('必须指定合成库或只读源Vault')
    out = Path(args.out).resolve()
    if args.source_vault:
        source_path = Path(args.source_vault).resolve()
        if out == source_path or out.is_relative_to(source_path) or source_path.is_relative_to(out):
            parser.error('输出和只读源不得重叠；尚未创建任何输出')
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    today = date.fromisoformat(args.date) if args.date else datetime.now(ZoneInfo('Asia/Shanghai')).date()
    tree = out / 'reference-tree'
    tree.mkdir(exist_ok=True)
    archive = subprocess.check_output(['git', 'archive', '--format=tar', args.reference_ref], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(archive)) as source:
        source.extractall(tree, filter='data')
    if args.synthetic:
        sys.path.insert(0, str(ROOT))
        from tests.mastery_value_fixture import seed
        from omrs.creation import create_question
        from omrs.feedback import process_feedback
        from omrs.common import load_config, save_config
        from unittest.mock import patch
        source_vault = out / 'synthetic-source'
        seed(source_vault, today)
        for index in range(42):
            subject = ('数学', '物理', '化学')[index % 3]
            question = create_question(str(source_vault), subject, '离线大批次', 5, question_text=f'离线合成{index}，求$x+1=2$。')
            if index % 3:
                from datetime import timedelta
                with patch('omrs.feedback.business_today', return_value=today-timedelta(days=15+index)):
                    process_feedback(str(source_vault), [{'question_id': question['question_id'], 'sub_score': 2 if index%2 else 8, 'is_correct': not index%2}])
        config = load_config(str(source_vault))
        save_config(str(source_vault), {**config, 'tuning': {**config.get('tuning', {}), 'weekday_capacity': 30, 'weekend_capacity_default': 30}})
        # 周末使用历史均值，只有改默认容量不会改变已有样本的估计。
        from datetime import timedelta
        for offset in range(1, 29):
            observed = today - timedelta(days=offset)
            if observed.weekday() >= 5:
                with patch('omrs.feedback.business_today', return_value=observed):
                    process_feedback(str(source_vault), [{'question_id': question['question_id'], 'sub_score': 2, 'is_correct': False} for _ in range(30)])
    else:
        source_vault = Path(args.source_vault).resolve()
    snapshot = out / 'snapshot'
    capture = stable_snapshot(source_vault, snapshot)
    (out / 'snapshot-manifest.json').write_text(json.dumps(capture, ensure_ascii=False, indent=2))
    prepared = out / 'prepared-vault'
    shutil.copytree(snapshot, prepared)
    preparation = _run_worker(tree, prepared, out / 'preparation', today, 'prepare')
    reference, candidate = out / 'reference-vault', out / 'candidate-vault'
    shutil.copytree(prepared, reference)
    shutil.copytree(prepared, candidate)
    old = _run_worker(tree, reference, out / 'reference', today)
    new = _run_worker(ROOT, candidate, out / 'candidate', today)
    restarted = _run_worker(ROOT, candidate, out / 'candidate-restart', today)
    checks = []

    def check(name, passed, detail=None):
        checks.append({'name': name, 'passed': bool(passed), 'detail': detail})
        (out / 'checks.json').write_text(json.dumps(checks, ensure_ascii=False, indent=2))
        if not passed:
            raise RuntimeError('离线验收失败：' + name)
        print('通过 ' + name, flush=True)

    original = preparation['original']
    check('源端纯rb快照，清单身份mtime完整哈希不变', capture['source_unchanged'])
    check('原始SQL提交前缀全部列逐字段哈希不变',
          preparation['initialized']['rows'][:len(original['rows'])] == original['rows']
          and new['initialized']['rows'][:len(old['initialized']['rows'])] == old['initialized']['rows'])
    check('实际旧版与候选的非掌握度投影和原反馈业务列一致', old['facts'] == new['facts'])
    check('实际旧版和候选算法配置语义一致', preparation['tuning_hash'] == old['tuning_hash'] == new['tuning_hash'])
    check('共同准备阶段保持算法配置与业务投影，审计单列', preparation['source_tuning_hash'] == preparation['tuning_hash']
          and preparation['source_config_hash'] == preparation['config_hash'] and preparation['source_facts'] == preparation['facts']
          and all(item['type'] == 'config.tuning_update' and item['changed_keys'] == [] and item['projection_version'] == 'ledger-v6'
                  for item in preparation['additions']) and len(preparation['additions']) <= 1)
    check('所有题量、科目、排除、占位及显式子集选题一致', old['cases'] == new['cases'], {'cases': len(old['cases'])})
    expected_extra = 1 if old['initialized']['rows'] else 0
    extra = new['additions']
    check('非空v6升级仅追加一条v7重算审计', len(extra) == expected_extra and (not extra or (
        extra[0]['type'] == 'config.tuning_update' and extra[0]['prev_hash'] == new['old_head']
        and extra[0]['changed_keys'] == [] and extra[0]['projection_version'] == 'ledger-v7')), extra)
    check('再次初始化和连续两次强制重放幂等', old['idempotent_replays'] == new['idempotent_replays'] == 2)
    check('全新候选进程再次启动零审计且状态与选题相同', restarted['original'] == restarted['initialized'] == new['initialized']
          and restarted['additions'] == [] and restarted['facts'] == new['facts']
          and restarted['mastery_hash'] == new['mastery_hash'] and restarted['cases'] == new['cases'])
    ordinary = lambda vault: {str(path.relative_to(vault)): file_digest(path) for path in Path(vault, '错题').rglob('*')
                             if path.is_file() and '.omrs' not in path.parts}
    check('原题正文与附件在双版本启动重放后保持', ordinary(snapshot) == ordinary(reference) == ordinary(candidate))
    # 源生产可能在快照完成后正常变更；不把后续业务写入误算成本工具写入。
    (out / 'lowest-mastery-20.json').write_text(json.dumps(new['lowest'], ensure_ascii=False, indent=2))
    (out / 'summary.json').write_text(json.dumps({'date': today.isoformat(), 'source': 'synthetic' if args.synthetic else 'read-only-vault',
        'source_files': capture['source_files'], 'databases': len(capture['databases']), 'snapshot_attempts': capture['attempts'],
        'preparation_additions': preparation['additions'], 'original_commits': len(original['rows']),
        'reference_commits': len(old['initialized']['rows']), 'candidate_commits': len(new['initialized']['rows']),
        'recommendation_cases': len(old['cases']), 'lowest_count': len(new['lowest']), 'http_ports': [old['http_port'], new['http_port']],
        'checks': len(checks), 'restart_http_port': restarted['http_port'], 'passed': True}, ensure_ascii=False, indent=2))
    print(f'{len(checks)}组离线验收通过：{out}', flush=True)


if __name__ == '__main__':
    main()
