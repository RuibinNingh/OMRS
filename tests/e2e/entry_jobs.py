"""自动录入端到端：单题自动提交、零定位画框、审核中心原图对照、换候选和失败重试；临时 Vault + 真实页面。"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from browser_runtime import launch_chromium, open_app
from tests.zuoyebang_fixtures import png
from zuoyebang_paper import wait_entry

# 作业帮响应按模式文件切换：single 一个定位两个候选；none 无定位无候选，multi 三个位置。
SERVER = r'''
import http.server,json,sys,time
from pathlib import Path
from unittest.mock import patch
from omrs import ai_assist
from omrs.server import OMRSHandler
from omrs.zuoyebang import service_config,jobs,store
from omrs.zuoyebang.html import candidate_html
from tests.zuoyebang_gateway import SyntheticGateway, KEY
from tests.zuoyebang_fixtures import candidates,data_url,png
vault,port,mode_file=sys.argv[1:]
gateway = SyntheticGateway().__enter__()
def respond(path):
    mode = Path(mode_file).read_text().strip()
    if mode in ('single', 'multi'):
        source, locs = candidates()[:2], ['5@5@5@75@410@75@410@5']
        if mode == 'multi':
            source.append(candidates()[2])
            locs.extend(['5@85@5@155@410@155@410@85', '5@165@5@235@410@235@410@165'])
    else:
        source, locs = [], []
    gateway.responses['/api/v1/search'] = (200, {'status':'ok','result':{'data':{'answers':{'mainPageInfo':[json.dumps(source)],'locs':locs}}}}, {})
gateway.before = respond
jobs.candidate_html=lambda candidate:candidate_html(candidate,fetcher=lambda url:png())
fail_render = Path(mode_file).with_suffix('.render-fail')
original_render = jobs.render
def render(vault, payload):
    if payload['candidate']['index'] == 1 and fail_render.exists():
        fail_render.unlink()
        raise store.ZybError('模拟渲染失败，保留原候选')
    return original_render(vault, payload)
jobs.render = render
service_config.save(vault, {'api_key':KEY})
original=ai_assist.extract_region
def extract(vault,image,role='question',judge=True,**kwargs):
    reply={'convertible':role=='answer','reason':'纯文字与公式' if role=='answer' else '含图形，保留整图',
           'text':'答案：$AD=4$。' if role=='answer' else ''}
    with patch.object(ai_assist,'_call_model',return_value=json.dumps(reply,ensure_ascii=False)):
        return original(vault,image,role=role,judge=judge)
ai_assist.extract_region=extract
ai_assist.recognize_question=lambda *args,**kwargs: {'subject':'数学','category':'平面几何','difficulty':5,'knowledge_tags':['勾股定理']}
class Handler(OMRSHandler):
    vault_path=vault
    def log_message(self,*args): pass
http.server.ThreadingHTTPServer(('127.0.0.1',int(port)),Handler).serve_forever()
'''

SAVED = "() => JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace'))"


def main():
    from playwright.sync_api import sync_playwright
    output = Path(os.environ.get('OMRS_E2E_SHOTS') or tempfile.mkdtemp(prefix='omrs-entry-e2e-shots-'))
    output.mkdir(parents=True, exist_ok=True)
    results = []
    width = int(os.environ.get('OMRS_ENTRY_VIEWPORT', '1440'))
    viewport = {'width': width, 'height': 1000}

    def check(name, condition):
        results.append({'name': name, 'ok': bool(condition)})
        print(('PASS ' if condition else 'FAIL ') + name, flush=True)
        if not condition:
            raise AssertionError(name)

    with tempfile.TemporaryDirectory(prefix='omrs-entry-e2e-') as temporary:
        vault = Path(temporary) / 'vault'; vault.mkdir()
        mode = Path(temporary) / 'mode.txt'; mode.write_text('single')
        photos = []
        for name, shade in (('one.png', 'triangle'), ('two.png', 'formula')):
            path = Path(temporary) / name
            path.write_bytes(png(shade)); photos.append(path)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        base = f'http://127.0.0.1:{port}'
        env = dict(os.environ); env.pop('OMRS_SYSTEMD_SERVICE', None); env.pop('OMRS_BOXDETECT_CONTROL', None)
        log = open(output / 'server.log', 'w')
        server = subprocess.Popen([sys.executable, '-u', '-c', SERVER, str(vault), str(port), str(mode)], cwd=ROOT, env=env,
                                  stdout=log, stderr=log, stdin=subprocess.DEVNULL)
        try:
            for _ in range(100):
                try:
                    urllib.request.urlopen(base + '/api/auth/session', timeout=1).close(); break
                except OSError:
                    time.sleep(.1)
            with sync_playwright() as playwright:
                browser = launch_chromium(playwright)
                context = browser.new_context(viewport=viewport)
                page = context.new_page(); errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                open_app(page, base, 'zuoyebang')
                page.get_by_role('button', name='作业帮服务 · 已连接', exact=True).wait_for()

                # 1. 只有一道题：搜完直接加入录入，不需要选择。
                page.locator('#zyb-image').set_input_files(str(photos[0]))
                page.wait_for_function("() => JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace') || '{}').entered?.['loc:0']", timeout=60000)
                items = wait_entry(context, base, 1)
                check('单题自动提交并完成', len(items) == 1 and items[0]['status'] == 'done' and items[0]['candidate_index'] == 0)
                draft = context.request.get(base + '/api/drafts/item?id=' + items[0]['draft_id']).json()['draft']
                check('单题草稿附原图截图与首个候选的题目、答案', draft['source_channel'] == 'entry' and len(draft['source_images']) == 3
                      and [b['section'] for b in draft['blocks']] == ['题目', '答案'] and draft['blocks'][1]['kind'] == 'text')
                check('科目分类来自识别结果', (draft['subject'], draft['category']) == ('数学', '平面几何'))
                check('已加入的题勾选框锁定', page.locator('[data-change="zuoyebang.zybCheck"][data-arg="loc:0"]').is_disabled())
                page.screenshot(path=str(output / 'single-submitted.png'), full_page=True)
                single_draft = draft

                # 2. 没有定位也没有候选：自动进入画框模式，画框后提交。
                page.wait_for_function("() => { const s = JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace')); return s.render_id && !s.job; }", timeout=60000)
                mode.write_text('none')
                page.locator('#zyb-image').set_input_files(str(photos[1]))
                page.wait_for_function("() => document.querySelector('#zyb-status').textContent.includes('请在原图上画框')", timeout=60000)
                check('零定位自动进入画框模式（手机直接显示原卷）', page.get_by_role('button', name='完成画框', exact=True).get_attribute('aria-pressed') == 'true'
                      and page.locator('#zyb-paper').is_visible())
                check('零定位不自动提交', len(wait_entry(context, base, 1)) == 1)
                paper_view = page.locator('#zyb-paper')
                paper_view.scroll_into_view_if_needed()
                paper = paper_view.bounding_box()
                x, y = paper['x'] + paper['width'] * .2, paper['y'] + paper['height'] * .2
                page.mouse.move(x, y); page.mouse.down(); page.mouse.move(x + paper['width'] * .5, y + paper['height'] * .4, steps=5); page.mouse.up()
                check('画出的框出现在题号区并自动勾选', page.locator('.zyb-drawn-label').count() == 1
                      and page.get_by_role('button', name='加入录入（1）', exact=True).is_enabled())
                page.get_by_role('button', name='加入录入（1）', exact=True).click()
                items = wait_entry(context, base, 2)
                crop = next(item for item in items if item['kind'] == 'crop')
                draft = context.request.get(base + '/api/drafts/item?id=' + crop['draft_id']).json()['draft']
                check('画框题只裁原图并标待补答案', crop['status'] == 'done' and draft['note'].startswith('待补答案')
                      and len(draft['source_images']) == 1 and [b['section'] for b in draft['blocks']] == ['题目'])
                for shot_width in (1440, 390):
                    page.set_viewport_size({'width': shot_width, 'height': 900})
                    check(f'{shot_width}px作业帮页无横向溢出', not page.evaluate('document.documentElement.scrollWidth > innerWidth + 1'))
                    page.screenshot(path=str(output / f'drawn-submitted-{shot_width}.png'), full_page=True)
                page.set_viewport_size(viewport)
                check('作业帮页不创建正式题目', not [p for p in (vault / '错题').rglob('*.md') if '.omrs' not in p.parts])

                # 3. 审核中心：原图对照与换候选（A3）。
                if os.environ.get('OMRS_ENTRY_E2E_REVIEW', '1') == '1':
                    from entry_review import verify_review
                    verify_review(page, context, base, single_draft, output, check, mode.with_suffix('.render-fail'))
                if width == 390:
                    page.set_viewport_size(viewport)
                    page.evaluate("window.__omrs.router.go('zuoyebang')")
                    page.wait_for_selector('#panel-zuoyebang.active')
                    mode.write_text('multi')
                    previous = page.evaluate(SAVED)['search_id']
                    page.locator('#zyb-image').set_input_files(str(photos[0]))
                    page.wait_for_function("old => { const s = JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace')); return s.search_id && s.search_id !== old; }", arg=previous, timeout=60000)
                    check('手机多题搜完先显示识别结果', page.locator('.zyb-workspace.is-mobile-review').count() == 1)
                    page.locator('[data-action="zuoyebang.zybMobileView"][data-arg="source"]').click()
                    boxes = page.locator('[data-change="zuoyebang.zybCheck"][data-arg^="loc:"]')
                    boxes.nth(2).wait_for(timeout=60000)
                    search_id = page.evaluate(SAVED)['search_id']
                    existing = wait_entry(context, base, 2)
                    check('手机三题保留用户选题', boxes.count() == 3
                          and all(item['search_id'] != search_id for item in existing))
                    page.wait_for_function("id => { const s = JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace')); return s.search_id === id && s.render_id && !s.job; }",
                                           arg=search_id, timeout=60000)
                    for location in (0, 1):
                        boxes.nth(location).check()
                        page.wait_for_function("loc => JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace')).picked['loc:' + loc]",
                                               arg=location, timeout=5000)
                    page.get_by_role('button', name='加入录入（2）', exact=True).click()
                    latest = wait_entry(context, base, len(existing) + 2)
                    added = [item for item in latest if item['search_id'] == search_id]
                    check('手机仅为勾选的两题生成草稿', {item['location'] for item in added} == {0, 1}
                          and all(item['status'] == 'done' and item['draft_id'] for item in added))
                    page.screenshot(path=str(output / 'mobile-two-selected.png'), full_page=True)
                check('浏览器没有脚本错误', not errors)
                context.close()
                if not os.environ.get('OMRS_TEST_CDP_URL'):
                    browser.close()
            (output / 'checks.json').write_text(json.dumps(results, ensure_ascii=False, indent=2))
            print(f'{len(results)}/{len(results)} 项通过；产物 {output}', flush=True)
        finally:
            server.terminate(); server.wait(timeout=10); log.close()


if __name__ == '__main__':
    main()
