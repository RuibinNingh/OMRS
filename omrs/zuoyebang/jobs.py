"""可轮询的搜题、渲染与保真提取作业；网络和浏览器期间不持业务写锁或磁盘租约。"""
import base64
import html as html_lib
import json
import os
import re
import tempfile
import threading
import time
import uuid
from pathlib import Path
from .. import uploads, vault_lifecycle as lifecycle
from ..locking import write_lock
from . import store, service_config, source as source_image
from .gateway import GatewayClient
from .normalize import UpstreamError, normalize_questions
from .geometry import regions, crop_bounds
from .html import candidate_html
from .render import render_documents
from .validation import validate_image, MAX_BYTES

INSTANCE = uuid.uuid4().hex
_LOCK = threading.Lock()
_ACTIVE = {}


def summary(candidate, index):
    text = html_lib.unescape(re.sub(r'<[^>]*>', '', str(candidate['question'].get('content') or ''))).strip()
    return {'index': index, 'location': candidate.get('location_index'), 'result_index': candidate.get('result_index'),
            'match_type': candidate.get('match_type'), 'title': text[:160] or '图文题目'}


def public_record(record):
    if record['kind'] == 'search':
        return {key: record[key] for key in ('id', 'kind', 'created_at', 'candidates', 'service', 'image', 'regions', 'rotation') if key in record}
    return {key: value for key, value in record.items() if key not in ('source',)}


def get_record(vault, identity):
    return public_record(store.read(vault, identity))


def get_job(vault, identity):
    row = store.read(vault, identity)
    if row['kind'] != 'job':
        raise store.ZybError('记录不是后台任务')
    if row['status'] == 'running' and (row['instance'] != INSTANCE or row.get('generation') != lifecycle.generation(vault)):
        row.update(status='failed', error='服务已重启或题库已恢复，原内容已保留，请重新提交任务', code='job_interrupted')
    return {key: value for key, value in row.items() if key not in ('instance', 'generation')}


def history(vault):
    with lifecycle.lease(vault):
        rows = []
        paths = list(store.root(vault).glob('search-*/record.json')) + list(store.root(vault).glob('render-*/record.json'))
        for path in paths:
            if path.parent.is_symlink():
                continue
            row = store.read_json(path)
            item = {key: row.get(key) for key in ('id', 'kind', 'status', 'created_at', 'candidate', 'images', 'error', 'search_id')}
            if row['kind'] == 'search':
                item.update(status='ready', region_count=len(row.get('regions', [])), candidate_count=len(row.get('candidates', [])))
            rows.append(item)
        return sorted(rows, key=lambda row: row['created_at'], reverse=True)[:30]


def image(vault, identity, role):
    if role not in ('question', 'answer'):
        raise store.ZybError('图片角色不合法')
    with lifecycle.lease(vault):
        record = store.read(vault, identity)
        if record.get('status') != 'ready' or record.get('images', {}).get(role, {}).get('empty'):
            raise store.ZybError('完整渲染图片尚未就绪', status=404)
        path = store.location(vault, identity) / (role + '.png')
        if path.is_symlink():
            raise store.ZybError('渲染图片不允许符号链接')
        raw = path.read_bytes()
        if store.fingerprint(raw) != record['images'][role]['sha256']:
            raise store.ZybError('渲染图片已变化，请重新渲染', 'render_changed', 409)
        return raw


def search(vault, payload):
    config = payload.get('service_snapshot') or service_config.snapshot(vault)
    try:
        response = GatewayClient(config).search(payload['image'], payload['grade'])
        candidates = normalize_questions(response, allow_empty=True)
    except UpstreamError as exc:
        raise store.ZybError('服务返回的题目无法读取，请在网关面板核对账号或签名状态', exc.kind, 502) from None
    info = source_image.metadata(payload['image'])
    display = None
    if info['orientation'] != 1:
        display, _metadata = source_image.crop(payload['image'], {'x': 0, 'y': 0, 'width': info['width'], 'height': info['height']})
        info['preview'] = {'mime': 'image/png', 'sha256': store.fingerprint(display)}
    boxes, rotation = regions(response, candidates, info['width'], info['height'])
    record = {'id': 'search-' + uuid.uuid4().hex, 'kind': 'search', 'created_at': time.time(),
              'source': candidates, 'candidates': [summary(candidate, i) for i, candidate in enumerate(candidates)],
              'service': service_config.project(config), 'image': info, 'regions': boxes, 'rotation': rotation}
    info['url'] = f'/api/zuoyebang/image?id={record["id"]}&role=source'
    with lifecycle.lease(vault, config.generation), write_lock():
        service_config.assert_current(vault, config)
        source_image.write_asset(vault, record['id'], 'source.bin', payload['image'])
        if display is not None:
            source_image.write_asset(vault, record['id'], 'source-preview.png', display)
        store.save(vault, record['id'], record)
    return public_record(record)


def _publish(vault, identity, record, config):
    with lifecycle.lease(vault, config.generation), write_lock():
        service_config.assert_current(vault, config)
        store.save(vault, identity, record)


def render_source(vault, payload):
    """把人工核对过的原图范围转为既有渲染记录，复用审核与幂等创建。"""
    config = payload['service_snapshot']
    with lifecycle.lease(vault, config.generation):
        record = store.read(vault, payload['search_id'])
        raw, _mime = source_image.read(vault, record)
    cropped, metadata = source_image.crop(raw, payload['bounds'])
    identity = 'render-' + uuid.uuid4().hex
    metadata['url'] = f'/api/zuoyebang/image?id={identity}&role=question'
    result = {'id': identity, 'kind': 'render', 'status': 'ready', 'created_at': time.time(), 'completed_at': time.time(),
              'search_id': record['id'], 'candidate': {'index': None, 'location': payload.get('region_index'), 'title': '原题图片'},
              'source_kind': 'crop', 'bounds': payload['bounds'], 'service': record.get('service'), 'extraction': {},
              'images': {'question': metadata, 'answer': {'empty': True}}, 'source_images': 1, 'engine': '原图裁切', 'browser': ''}
    with lifecycle.lease(vault, config.generation), write_lock():
        service_config.assert_current(vault, config)
        source_image.write_asset(vault, identity, 'question.png', cropped)
        store.save(vault, identity, result)
    return public_record(result)


def render(vault, payload):
    config = payload.get('service_snapshot') or service_config.snapshot(vault)
    record = {'id': 'render-' + uuid.uuid4().hex, 'kind': 'render', 'status': 'rendering',
              'created_at': time.time(), 'search_id': payload['search_id'], 'candidate': payload['candidate'],
              'source': payload['source'], 'extraction': {}, 'images': {},
              'service': payload.get('source_service') or service_config.project(config)}
    _publish(vault, record['id'], record, config)
    try:
        bodies, count = candidate_html(payload['source'])
        with tempfile.TemporaryDirectory(prefix='omrs-zyb-render-') as temp:
            output = render_documents(bodies, temp)
            with lifecycle.lease(vault, config.generation), write_lock():
                service_config.assert_current(vault, config)
                directory = store.location(vault, record['id'])
                for role in ('question', 'answer'):
                    if not output[role].get('empty'):
                        source = Path(temp) / (role + '.png')
                        target = directory / source.name
                        # 先完整写临时文件并同步，再发布；不跨文件系统 rename。
                        staging = directory / (source.name + '.tmp')
                        with open(staging, 'xb') as file:
                            file.write(source.read_bytes())
                            file.flush()
                            os.fsync(file.fileno())
                        os.chmod(staging, 0o600)
                        os.replace(staging, target)
                    metadata = output[role]
                    if not metadata.get('empty'):
                        metadata['url'] = f'/api/zuoyebang/image?id={record["id"]}&role={role}'
                record.update(status='ready', images={role: output[role] for role in ('question', 'answer')},
                              browser=output['browser'], engine=output['engine'], layout=output['layout'],
                              source_images=count, completed_at=time.time())
                store.save(vault, record['id'], record)
    except Exception as exc:
        record.update(status='failed', error=str(exc) if isinstance(exc, store.ZybError) else '渲染失败，原内容已保留')
        try:
            # 配置切换仍保留原来源的失败状态；整库恢复后不能覆盖新世代记录。
            with lifecycle.lease(vault, config.generation), write_lock():
                store.save(vault, record['id'], record)
        except (lifecycle.VaultChanged, lifecycle.VaultBusy):
            pass
        raise
    return public_record(record)


def extract(vault, payload):
    from ..ai_assist import extract_region, recognize_question
    config = payload.get('service_snapshot') or service_config.snapshot(vault)
    record = store.read(vault, payload['render_id'])
    if record.get('status') != 'ready':
        raise store.ZybError('请先完成后端渲染')
    for role in ('question', 'answer'):
        if record['images'][role].get('empty'):
            record['extraction'][role] = {'status': 'empty', 'mode': 'none', 'text': '', 'reason': '上游未返回答案'}
            continue
        if record['extraction'].get(role, {}).get('status') == 'done' and not payload.get('force'):
            continue
        try:
            encoded = 'data:image/png;base64,' + base64.b64encode(image(vault, record['id'], role)).decode('ascii')
            result = extract_region(vault, encoded, role=role, judge=True)
            record['extraction'][role] = {'status': 'done', 'mode': 'text' if result['convertible'] else 'image',
                                          'text': result['text'] if result['convertible'] else '', 'reason': result['reason']}
        except Exception as exc:
            record['extraction'][role] = {'status': 'failed', 'mode': 'image', 'text': '',
                                          'reason': str(exc), 'error': '提取失败，完整图片已保留，可重试'}
        _publish(vault, record['id'], record, config)
    if not record.get('classification'):
        try:
            encoded = 'data:image/png;base64,' + base64.b64encode(image(vault, record['id'], 'question')).decode('ascii')
            record['classification'] = recognize_question(vault, encoded, mode='classify', allow_labels=False)
        except Exception:
            record['classification_error'] = '分类识别失败，请手动填写科目和分类'
        _publish(vault, record['id'], record, config)
    return public_record(record)


def start_job(vault, kind, data, *, conversation_image=None):
    with lifecycle.lease(vault) as generation:
        config = service_config.snapshot(vault)
        if kind == 'search':
            if not config.api_key:
                raise store.ZybError('请先在设置中配置作业帮官方服务调用密钥', 'gateway_unconfigured', 503)
            reference = data.get('image')
            if conversation_image is not None:
                raw = conversation_image
            elif isinstance(reference, dict):
                uploaded = uploads.resolve(vault, reference, purpose='zuoyebang')
                if uploaded['bytes'] > MAX_BYTES:
                    raise store.ZybError('搜题图片不能超过8MB')
                raw = uploads.read(vault, reference)
            else:
                raw = None
            if raw is None or len(raw) > MAX_BYTES:
                raise store.ZybError('请选择不超过8MB的 JPG、PNG 或 WebP 图片')
            validate_image(raw)
            grade = data.get('grade', 0)
            if type(grade) is not int or not 0 <= grade <= 12:
                raise store.ZybError('年级参数不合法')
            payload = {'image': raw, 'grade': grade, 'service_snapshot': config}
            key = ('search', config.revision)
        elif kind == 'render':
            source = store.read(vault, data.get('search_id'))
            index = data.get('candidate_index')
            if source['kind'] != 'search' or type(index) is not int or not 0 <= index < len(source['source']):
                raise store.ZybError('请选择有效的搜题候选')
            payload = {'search_id': source['id'], 'source': source['source'][index], 'candidate': source['candidates'][index],
                       'source_service': source.get('service')}
            key = ('render', source['id'], index)
        elif kind == 'source':
            record = store.read(vault, data.get('search_id'))
            if record.get('kind') != 'search' or not record.get('image'):
                raise store.ZybError('这份记录没有保存原图，请重新上传')
            index = data.get('region_index')
            region = next((r for r in record.get('regions', []) if type(index) is int and r['index'] == index), None)
            if index is not None and region is None:
                raise store.ZybError('请选择有效的题目范围')
            bounds = data.get('bounds') or (region or {}).get('bounds')
            crop_bounds(bounds, record['image']['width'], record['image']['height'])
            payload = {'search_id': record['id'], 'region_index': index, 'bounds': bounds}
            key = ('source', record['id'], index, json.dumps(bounds, sort_keys=True))
        elif kind == 'extract':
            record = store.read(vault, data.get('render_id'))
            if record.get('status') != 'ready':
                raise store.ZybError('请先完成后端渲染')
            payload = {'render_id': record['id'], 'force': data.get('force') is True}
            key = ('extract', record['id'])
        else:
            raise store.ZybError('后台任务类型不合法')
        payload['service_snapshot'] = config
        key = (*key, config.revision)
    vault_key = os.path.realpath(vault)
    with _LOCK:
        active = _ACTIVE.setdefault(vault_key, {})
        if key in active:
            return get_job(vault, active[key])
        if len(active) >= 2:
            raise store.ZybError('已有两个作业帮任务运行，请稍后重试', 'job_busy', 429)
        identity = 'job-' + uuid.uuid4().hex
        active[key] = identity
    job = {'id': identity, 'kind': 'job', 'type': kind, 'status': 'running', 'created_at': time.time(), 'instance': INSTANCE,
           'generation': generation, 'service': service_config.project(config)}
    try:
        with lifecycle.lease(vault, generation), write_lock():
            service_config.assert_current(vault, config)
            store.save(vault, identity, job)
    except BaseException:
        with _LOCK:
            active.pop(key, None)
        raise
    def worker():
        try:
            with lifecycle.task(vault, generation):
                result = {'search': search, 'render': render, 'source': render_source, 'extract': extract}[kind](vault, payload)
                job.update(status='done', result=result, completed_at=time.time())
                _publish(vault, identity, job, config)
        except Exception as exc:
            job.pop('result', None)
            job.update(status='failed', error=str(exc) if isinstance(exc, (ValueError, lifecycle.VaultBusy, lifecycle.VaultChanged)) else '作业帮任务失败，请重试',
                       code=getattr(exc, 'code', 'zuoyebang'), completed_at=time.time())
            try:
                with lifecycle.lease(vault, generation):
                    store.save(vault, identity, job)
            except (lifecycle.VaultChanged, lifecycle.VaultBusy):
                pass
        finally:
            with _LOCK:
                active.pop(key, None)
    threading.Thread(target=worker, daemon=True, name='omrs-zuoyebang').start()
    return {key: value for key, value in job.items() if key not in ('instance', 'generation')}
