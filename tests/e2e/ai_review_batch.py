"""批量审核真实浏览器：混选、裁图入库、丢响应、旧版本、同目标与跨页冻结。"""
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
if sys.path and Path(sys.path[0]).resolve() == Path(__file__).resolve().parent:
    sys.path.pop(0)
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from browser_runtime import launch_chromium, open_app
from omrs import ai_review, creation, drafts
from omrs.mcp.keys import create_key
from omrs.mcp.question_write import propose

spec = importlib.util.spec_from_file_location('batch_support', ROOT / 'tests/e2e/drafts.py')
support = importlib.util.module_from_spec(spec)
spec.loader.exec_module(support)
SHOTS = Path(os.environ.get('OMRS_REVIEW_BATCH_SHOTS') or tempfile.mkdtemp(prefix='omrs-review-batch-'))


def seed(vault):
    key = create_key(vault, '批量浏览器', ['omrs:read', 'question:propose'])
    questions = [creation.create_question(vault, '数学', '批量审核', 5, question_text=f'原题 {i}') for i in range(2)]
    def proposal(index, request, text):
        q = questions[index]
        path = Path(vault) / q['file_path']
        return propose(vault, key['key_id'], request, q['uid'], q['question_id'], hashlib.sha256(path.read_bytes()).hexdigest(),
                       {'note': text}, reason='批量审核真实浏览器')
    first, same, stale = proposal(0, 'first', '第一项修订'), proposal(0, 'same', '同题第二项'), proposal(1, 'stale', '尚未修订')
    conv = 'batch-browser'
    image = drafts.add_image(vault, 'data:image/png;base64,' + base64.b64encode(support.png(180)).decode(), conv, 'batch')
    body = {'subject': '数学', 'category': '批量草稿', 'source_images': [image['sha256']],
            'blocks': [{'section': '题目', 'kind': 'image', 'image_sha': image['sha256']},
                       {'section': '答案', 'kind': 'text', 'text': '答案为 4。'}]}
    origin = lambda name: {'conversation_id': conv, 'run_id': 'batch', 'tool_call_id': name}
    ready = drafts.create_draft(vault, body, origin('ready'))
    blocks = ready['blocks']
    blocks[0].update(box={'x': .05, 'y': .1, 'w': .8, 'h': .7}, box_origin='manual')
    ready = drafts.update_draft(vault, ready['id'], ready['revision'], {}, blocks, [image['sha256']])
    crop = drafts.create_draft(vault, body, origin('crop'))
    danger = ai_review.create(vault, 'mcp', 'delete_board', 'batch-board', {}, pending=True,
                             preview={'impact': {'boards': [{'name': '待删示例板', 'deleted': True, 'paper_reset': True}]}}, actor={'key_id': key['key_id']})
    return first, same, stale, ready, crop, danger, questions


def main():
    from playwright.sync_api import sync_playwright
    SHOTS.mkdir(parents=True, exist_ok=True)
    checks = []
    def check(label, passed, detail=''):
        checks.append({'name': label, 'passed': bool(passed), 'detail': detail})
        print(('PASS ' if passed else 'FAIL ') + label, flush=True)
        if not passed:
            raise AssertionError(f'{label}: {detail}')
    with tempfile.TemporaryDirectory(prefix='omrs-review-batch-') as vault:
        subprocess.run([sys.executable, str(ROOT / 'tests/fixtures/make_vault.py'), '--out', vault, '--profile', 'empty'], check=True, stdout=subprocess.DEVNULL)
        first, same, stale, ready, crop, danger, questions = seed(vault)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        env = {k: v for k, v in os.environ.items() if k not in ('OMRS_SYSTEMD_SERVICE', 'OMRS_BOXDETECT_CONTROL')}
        proc = subprocess.Popen([sys.executable, '-c', support.SERVER, vault, str(port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = f'http://127.0.0.1:{port}'
        try:
            for _ in range(100):
                try:
                    support.api(base, '/api/ai-review/counts'); break
                except OSError:
                    time.sleep(.1)
            with sync_playwright() as p:
                browser = launch_chromium(p)
                ctx = browser.new_context(viewport={'width': 1440, 'height': 1000})
                page = ctx.new_page(); errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                open_app(page, base, 'ai-review?operation=' + first['id'])
                page.locator('[data-change="ai-review.batchLoaded"]').wait_for()
                check('单项按钮按正式改题动作命名', page.locator('[data-action="ai-review.approve"]').inner_text() == '同意修改')
                check('队列摘要包含真实题号', questions[0]['uid'] in page.locator(f'.arv-row[data-arg="{first["id"]}"]').inner_text())
                page.locator('[data-change="ai-review.batchLoaded"]').check()
                check('全选不包含破坏性操作和待框选草稿', not page.locator(f'[data-change="ai-review.batchToggle"][data-arg="{danger["operation_id"]}"]').is_checked()
                      and page.locator(f'[data-change="ai-review.batchToggle"][data-arg="{crop["id"]}"]').is_disabled())
                page.locator('[data-action="ai-review.batchClear"]').click()
                page.locator(f'[data-change="ai-review.batchToggle"][data-arg="{danger["operation_id"]}"]').check()
                page.locator('[data-action="ai-review.batchPrepare"]').click()
                page.locator('[data-action="ai-review.batchRun"]').wait_for()
                check('破坏性操作必须另行确认后果', page.locator('[data-action="ai-review.batchRun"]').is_disabled())
                page.locator('.arv-batch-entry summary').click()
                check('批量确认展示具体删除板与纸面后果', '待删示例板' in page.locator('.arv-batch-entry').inner_text() and '清除纸面记录' in page.locator('.arv-batch-entry').inner_text())
                page.locator('[data-change="ai-review.batchAcknowledge"]').check()
                check('核对后果后才开放批量同意', page.locator('[data-action="ai-review.batchRun"]').is_enabled())
                page.locator('[data-action="ai-review.batchCancel"]').click()
                page.locator('[data-action="ai-review.batchClear"]').click()
                for item in (first, ready, same, stale):
                    page.locator(f'[data-change="ai-review.batchToggle"][data-arg="{item["id"]}"]').check()
                page.locator('[data-action="ai-review.batchPrepare"]').click()
                page.locator('[data-action="ai-review.batchRun"]').wait_for()
                check('混合提交确认显示四项与完整版本预览', page.locator('.arv-batch-entry').count() == 4 and '确认同意 4 项' in page.locator('[data-action="ai-review.batchRun"]').inner_text())
                page.locator('.arv-batch-entry summary').first.click()
                page.wait_for_timeout(2700)
                check('后台刷新保持已展开的批量预览', page.locator('.arv-batch-entry').first.get_attribute('open') is not None)
                for theme in ('light', 'dark'):
                    page.evaluate('(theme) => document.documentElement.dataset.theme = theme', theme)
                    for width in (1440, 1024, 390, 320):
                        page.set_viewport_size({'width': width, 'height': 1000})
                        page.wait_for_timeout(80)
                        overflow = page.evaluate('document.documentElement.scrollWidth > innerWidth + 1')
                        check(f'批量预览 {theme}/{width} 无横向溢出', not overflow)
                        page.screenshot(path=str(SHOTS / f'confirm-{theme}-{width}.png'), full_page=True)
                page.set_viewport_size({'width': 1440, 'height': 1000})
                ai_review.update(vault, stale['id'], 1, {'note': '另一个页面已修订'})
                decisions = []
                def lost_response(route):
                    body = route.request.post_data_json
                    decisions.append(body['id'])
                    response = route.fetch()
                    if body['id'] == first['id']:
                        route.abort()
                    else:
                        route.fulfill(response=response)
                page.route('**/api/ai-review/decide', lost_response)
                page.locator('[data-action="ai-review.batchRun"]').click()
                page.wait_for_function("document.querySelector('[aria-label=\"批量执行结果\"]')?.textContent.includes('已完成 2 项')")
                results = page.locator('[aria-label="批量执行结果"]').inner_text()
                check('混合批次显示真实部分结果', '2 项需处理' in results and '同一对象' in results and '未同意新版本' in results)
                check('丢响应不重复批准且同目标与旧版本均未送出写入', decisions == [first['id']], decisions)
                check('实际文件只出现第一项修订', '第一项修订' in (Path(vault) / questions[0]['file_path']).read_text() and '同题第二项' not in (Path(vault) / questions[0]['file_path']).read_text())
                saved = support.api(base, '/api/drafts/item?id=' + ready['id'])['draft']
                check('真实局部裁图草稿批量入库并保留来源', saved['status'] == 'done' and saved['question_id'] and saved['source_images'])
                check('未完成项保留选择，已成功项移除选择', '批量同意（2）' in page.locator('[data-action="ai-review.batchPrepare"]').inner_text())
                check('旧版本目标仍待审且未写第二题', support.api(base, '/api/ai-review/detail?id=' + stale['id'])['item']['status'] == 'pending_confirmation' and '另一个页面已修订' not in (Path(vault) / questions[1]['file_path']).read_text())
                page.locator('[data-action="ai-review.batchClear"]').click()
                for n in range(32):
                    drafts.create_draft(vault, {'subject': '数学', 'category': '跨页', 'blocks': [{'section': '题目', 'kind': 'text', 'text': f'跨页草稿 {n}'}]},
                                        {'conversation_id': 'batch-pages', 'run_id': 'pages', 'tool_call_id': f'page-{n}'})
                page.locator('[data-change="ai-review.type"]').select_option('draft')
                page.locator('[data-action="ai-review.batchShow"]').click()
                page.locator('[data-action="ai-review.batchAll"]').wait_for()
                captured = []
                def new_after_selection(route):
                    if 'snapshot=1' in route.request.url and not captured:
                        response = route.fetch()
                        captured.append(drafts.create_draft(vault, {'subject': '数学', 'category': '新到提交', 'blocks': [{'section': '题目', 'kind': 'text', 'text': '不得加入已选择范围'}]},
                            {'conversation_id': 'batch-pages', 'run_id': 'pages', 'tool_call_id': 'late'}))
                        route.fulfill(response=response)
                    else:
                        route.continue_()
                page.route('**/api/ai-review/items?**', new_after_selection)
                page.locator('[data-action="ai-review.batchAll"]').click()
                page.wait_for_function("document.querySelector('[data-action=\"ai-review.batchPrepare\"]')?.textContent.includes('32')")
                check('跨页全选冻结范围，不自动包含选择后的新提交', bool(captured) and '批量同意（32）' in page.locator('[data-action="ai-review.batchPrepare"]').inner_text())
                page.locator('[data-action="ai-review.batchClear"]').click()
                page.locator('[data-action="ai-review.view"][data-arg="records"]').click()
                check('操作记录不开放批量审核', page.locator('[data-action="ai-review.batchPrepare"]').count() == 0)
                check('全程无页面脚本错误', not errors, errors)
                ctx.close()
                browser.close()
        finally:
            proc.terminate(); proc.wait(timeout=15)
            (SHOTS / 'checks.json').write_text(json.dumps(checks, ensure_ascii=False, indent=2))
    print(f'{len(checks)} 项通过；证据 {SHOTS}', flush=True)


if __name__ == '__main__':
    main()
