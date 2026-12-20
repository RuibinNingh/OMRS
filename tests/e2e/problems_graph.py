"""真实图谱、共享题、列表、反馈隔离、节点操作和响应式布局。"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from browser_runtime import launch_chromium, open_app
from omrs import problems
from omrs.creation import create_question
from omrs.data_repository import mastery_rows
from omrs.feedback import process_feedback

spec = importlib.util.spec_from_file_location('visual_run', ROOT / 'tests/visual/run.py')
visual = importlib.util.module_from_spec(spec)
spec.loader.exec_module(visual)

FEEDBACK_JS = """async items => {
  const res = await fetch('/api/feedback', {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({feedbacks: items})});
  return res.status;
}"""


def seed(vault):
    for n in range(5):
        create_question(vault, '数学', '图谱合成题', 5, question_text=f'图谱合成题{n}：解不等式 -{n + 1}x > 2。', answer_text='两边同除负数时改变不等号方向。')
    q = [r['question_id'] for r in mastery_rows(vault)]
    run = lambda action, **data: problems.execute(vault, action, {**data, 'request_id': f'graph-{action}-{data.get("title", data.get("id", ""))}'})['problem']
    a = run('create_problem', title='除负数漏改不等号方向', question_ids=q[:3])
    b = run('create_problem', title='端点条件没检查', question_ids=q[2:4])
    c = run('create_problem', title='已经解决的老问题', question_ids=[q[4]])
    run('update_problem', id=c['id'], expected_revision=c['revision'], status='resolved', reason='合成：隔时验证通过')
    d = run('create_problem', title='还没有关联题目')
    process_feedback(vault, [{'question_id': q[0], 'sub_score': 9, 'is_correct': True}])
    return q, a, b, c, d


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', default=os.environ.get('OMRS_E2E_SHOTS'), help='截图与结果目录')
    args = ap.parse_args()
    out = Path(args.out or tempfile.mkdtemp(prefix='omrs-problem-graph-shots-'))
    out.mkdir(parents=True, exist_ok=True)
    checks, errors = [], []

    def check(name, condition, detail=None):
        checks.append({'name': name, 'ok': bool(condition), 'detail': detail})
        print(name, bool(condition), flush=True)
        assert condition, (name, detail)

    with tempfile.TemporaryDirectory(prefix='omrs-problem-graph-') as vault:
        q, a, b, c, d = seed(vault)
        proc, port = visual.start_server(str(ROOT), vault, str(out / 'server.log'))
        base = f'http://127.0.0.1:{port}'
        try:
            with sync_playwright() as pw:
                browser = launch_chromium(pw)
                context = browser.new_context(viewport={'width': 1440, 'height': 960})
                page = context.new_page(); page.on('pageerror', lambda e: errors.append(str(e)))
                page.set_default_timeout(6500)
                page.on('console', lambda e: errors.append(e.text) if e.type == 'error' and e.text.startswith('[shell]') else None)
                open_app(page, base, 'problems')

                def ready():
                    page.wait_for_function("document.querySelector('.prb-graph')?.getAttribute('aria-busy') === 'false'")
                    page.wait_for_function("document.querySelector('.prb-surface')?.dataset.sim === 'idle'")
                    page.evaluate("new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")

                def pos(nid):
                    box = page.locator(f'[data-node="{nid}"]').bounding_box()
                    return box['x'] + box['width'] / 2, box['y'] + box['height'] / 2

                center = pos

                def far(p0, p1):
                    return ((p0[0] - p1[0]) ** 2 + (p0[1] - p1[1]) ** 2) ** 0.5

                def node(pid):
                    return page.locator(f'.prb-pn[data-node="{pid}"]')

                def refresh():
                    page.locator('.prb-graph-settings [data-prb="settings"]').click()
                    page.locator('[data-prb="refresh"]').click()
                    page.locator('.prb-graph-settings [data-prb="settings"]').click()
                    ready()

                ready()
                check('绽放结束后模拟停在空闲', page.locator('.prb-surface').get_attribute('data-sim') == 'idle')
                check('默认进入图谱', page.locator('.prb-surface').is_visible() and page.locator('input[name="prb-mode"][value="graph"]').is_checked())
                check('四个问题都是节点', page.locator('.prb-pn').count() == 4)
                check('使用 Worker 和独立画布', page.locator('.prb-surface').get_attribute('data-layout') == 'worker' and page.locator('.prb-surface canvas').is_visible())
                lines = page.request.get(base + '/api/problems/graph?light=1').json()['links']
                check('只有问题—题目边，共6条', len(lines) == 6 and all(y.startswith('OP-') and not x.startswith('OP-') for x, y in lines), lines)
                check('共享题同时连到两个问题', sum(1 for _, y in lines if y == q[2]) == 2)
                check('不按学习或问题状态着色', page.locator('.prb-graph [data-tone]').count() == 0)
                check('默认无选中且保留独立问题', page.locator('.prb-detail').count() == 0 and node(d['id']).count() == 1)
                check('共享题按全库计数', '共享题 1' in page.locator('.prb-counts').inner_text())
                page.screenshot(path=str(out / 'graph-initial.png'))

                before = problems.get(vault, a['id'])
                status = page.evaluate(FEEDBACK_JS, [{'question_id': q[1], 'sub_score': 9, 'is_correct': True}, {'question_id': q[2], 'sub_score': 9, 'is_correct': True}])
                check('真实反馈接口击杀两题', status == 200, status)
                refresh()
                check('反馈不改变问题展示', '击杀' not in node(a['id']).get_attribute('aria-label'))
                after = problems.get(vault, a['id'])
                check('疑似解决不改问题状态与版本', (after['status'], after['revision'], len(after['events'])) == (before['status'], before['revision'], len(before['events'])))
                page.screenshot(path=str(out / 'graph-suspect.png'))

                page.locator('input[name="prb-mode"][value="list"]').check(force=True)
                page.wait_for_function("document.querySelector('.prb-items')?.getAttribute('aria-busy') === 'false'")
                row = page.locator(f'.prb-row[data-key="{a["id"]}"]')
                check('列表只显示关联题数', '3 道' in row.inner_text() and '击杀' not in row.inner_text(), row.inner_text())
                check('列表模式地址去掉图谱参数', 'view=graph' not in page.evaluate('location.hash'))
                page.screenshot(path=str(out / 'list-progress.png'))
                page.locator('input[name="prb-mode"][value="graph"]').check(force=True); ready()

                requests = []
                page.on('request', lambda r: requests.append(r.url) if 'preview=' in r.url or '/api/question?' in r.url else None)
                page.mouse.move(*center(b['id']))
                page.wait_for_selector(f'.prb-qn[data-emphasis="near"][data-node="{q[3]}"]')
                check('悬停高亮相邻节点', page.locator(f'.prb-qn[data-emphasis="dim"][data-node="{q[0]}"]').count() == 1)
                page.mouse.move(400, 90); page.wait_for_timeout(340)
                check('快速划过不拉详情', not requests, requests)
                page.mouse.move(*center(b['id']))
                page.locator('.is-transient .qv-q').wait_for()
                check('悬停预览完整标题', page.locator('.is-transient h2').inner_text() == b['title'])
                page.mouse.click(*center(b['id']))
                page.locator('.is-side .qv-q').wait_for()
                check('从悬停转入侧栏不重复取节点和题面',
                      sum('preview=' in url for url in requests) == 1 and sum('/api/question?' in url for url in requests) == 1, requests)
                check('点问题默认开侧栏预览首题', page.locator('.is-side h2').inner_text() == b['title'] and page.locator('.is-side [data-prb-paper]').get_attribute('data-prb-paper') == q[2])
                check('预览不显示答案和学习统计', not page.locator('.prb-preview .qv-a,.prb-preview .qv-rec,.prb-preview .qv-head').count())
                page.locator('[data-preview="next"]').click()
                page.locator(f'[data-prb-paper="{q[3]}"] .qv-q').wait_for()
                page.locator('[data-preview="directory"]').click()
                check('翻题和题目目录', page.locator('.prb-directory button').count() == 2)
                page.locator('[data-preview="jump"]').first.click()
                page.locator('[data-preview="reveal"]').click()
                page.locator('.q-answer-md').wait_for()
                ready()
                bounds = page.locator('.prb-surface').bounding_box()
                check('侧栏改变画布宽度时全图节点仍在可见区',
                      all(bounds['x'] <= x <= bounds['x'] + bounds['width'] and bounds['y'] <= y <= bounds['y'] + bounds['height']
                          for x, y in (pos(i) for i in [a['id'], b['id'], c['id'], d['id'], *q])))
                page.mouse.move(*pos(a['id']))
                page.locator('.is-transient').wait_for()
                check('悬停不会替换侧栏', page.locator('.is-side h2').inner_text() == b['title'] and page.locator('.is-side .q-answer-md').is_visible())
                page.mouse.move(400, 90); page.wait_for_selector('.is-transient', state='detached')
                page.locator('.prb-paper-meta [data-preview="follow"]').click()
                page.locator('.prb-related').wait_for()
                check('共享题列出两个问题', page.locator('.prb-related button').count() == 2)
                page.locator(f'.prb-related [data-id="{a["id"]}"]').click()
                page.locator('.prb-issue').wait_for()
                check('从共享题进入问题保留这道题', page.locator('[data-prb-paper]').get_attribute('data-prb-paper') == q[2])
                page.locator('[data-preview="back"]').click(); page.locator('.prb-related').wait_for()
                page.locator('[data-preview="back"]').click(); page.locator('.prb-issue').wait_for()
                check('多级返回恢复答案', page.locator('.q-answer-md').is_visible() and page.locator('.prb-issue h2').inner_text() == b['title'])
                page.locator('[data-preview="details"]').click()
                page.locator('.prb-detail h1').wait_for()
                check('从问题预览可编辑', page.locator('.prb-detail h1').inner_text() == b['title'])
                meta = page.locator('.prb-detail-meta').inner_text()
                check('详情不显示进度', '击杀' not in meta and '已击杀' not in page.locator('.prb-linked').inner_text(), meta)
                page.screenshot(path=str(out / 'graph-detail.png'))
                page.locator('[data-prb="back"]:visible').first.click(); ready()
                page.mouse.click(*center(q[3]))
                page.locator('[data-preview="full"]').click()
                page.locator('dialog#modal[open]').wait_for()
                check('完整题目弹窗', page.locator('dialog#modal[open]').is_visible())
                page.keyboard.press('Escape')
                page.wait_for_function("!document.querySelector('dialog#modal[open],dialog.is-closing')")
                page.locator('[data-preview="close"]').click(); ready()
                node(a['id']).focus(); page.keyboard.press('Enter')
                page.locator('.prb-issue h2').wait_for()
                check('键盘回车激活问题节点', page.locator('.prb-issue h2').inner_text() == a['title'])
                check('关联题无学习标签', '击杀' not in page.locator('.prb-preview').inner_text())
                page.keyboard.press('Escape')
                page.wait_for_selector('.prb-preview', state='detached')

                ready()
                # 挂起响应而非让测试线程 sleep，确保 Esc、第二次点击都先于网络结果。
                def defer(identity):
                    held = []
                    page.route('**/api/problems/graph?*preview=*', lambda r: held.append(r), times=1)
                    with page.expect_request(lambda r: f'preview={identity}' in r.url):
                        page.mouse.click(*pos(identity))
                    page.wait_for_selector('.prb-graph[aria-busy="true"]')
                    assert len(held) == 1
                    return held[0]

                def release(route):
                    with page.expect_response(route.request.url):
                        route.continue_()
                    page.evaluate('new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))')

                slow = defer(c['id'])
                page.keyboard.press('Escape')
                release(slow)
                check('首次预览等待时可按 Escape，迟到结果不重开',
                      page.locator('.prb-preview').count() == 0 and page.locator('.prb-graph').get_attribute('aria-busy') == 'false')
                slow = defer(d['id'])
                page.mouse.click(*pos(b['id']))
                page.locator('.prb-issue h2').wait_for()
                release(slow)
                check('连续点选保留最后一项，迟到结果不覆盖', page.locator('.prb-issue h2').inner_text() == b['title'])
                page.keyboard.press('Escape')
                ready()
                page.locator('.prb-graph-settings [data-prb="settings"]').click()
                page.locator('[data-graph-pref="pin"]').check()
                page.locator('.prb-graph-settings [data-prb="settings"]').click()
                p_a, p_q0, p_d = pos(a['id']), pos(q[0]), pos(d['id'])
                x, y = center(a['id'])
                page.mouse.move(x, y); page.mouse.down()
                page.mouse.move(x + 60, y + 10, steps=4)
                running = page.evaluate("document.querySelector('.prb-surface').dataset.sim")
                held = page.locator('.prb-surface.is-moving .prb-pn[data-emphasis="selected"]').count()
                page.mouse.move(x + 140, y + 30, steps=8)
                page.wait_for_timeout(400)
                page.mouse.up(); ready()
                want = far((140, 30), (0, 0))
                moved_a, moved_q0, moved_d = far(pos(a['id']), p_a), far(pos(q[0]), p_q0), far(pos(d['id']), p_d)
                check('拖动问题节点：模拟运行且节点被抓住', running == 'running' and held == 1, (running, held))
                check('松手后节点钉在放下处、独占关联题跟随', abs(moved_a - want) < 2 and moved_q0 > want * 0.4, (moved_a, want, moved_q0, moved_d))
                check('拖拽结束不打开详情', page.locator('.prb-detail').count() == 0)
                dragged = pos(a['id'])
                refresh()
                check('刷新数据后保留拖拽后的位置', far(pos(a['id']), dragged) < 0.2, (pos(a['id']), dragged))
                page.screenshot(path=str(out / 'graph-dragged.png'))

                zoom = lambda: page.locator('.prb-zoom output').inner_text()
                page.locator('[data-prb="zoomIn"]').click()
                page.wait_for_function("document.querySelector('.prb-zoom output').value === '125%'")
                ready()
                check('放大改变视图变换', zoom() == '125%', zoom())
                origin = pos(b['id'])
                box = page.locator('.prb-surface').bounding_box()
                page.mouse.move(box['x'] + 40, box['y'] + 70); page.mouse.down(); page.mouse.move(box['x'] + 140, box['y'] + 120, steps=5); page.mouse.up()
                ready()
                check('拖动平移且不误开详情', far(pos(b['id']), origin) > 100 and page.locator('.prb-detail').count() == 0)
                origin = pos(b['id'])
                page.locator('[data-prb="local"]').click()
                page.mouse.click(*pos(b['id']))
                page.locator('.prb-issue').wait_for()
                ready()
                check('两层局部图显示另一个问题', page.locator('.prb-pn').count() == 2 and page.locator('.prb-qn').count() == 2)
                page.locator('[data-prb="local"]').click()
                page.wait_for_function("document.querySelectorAll('.prb-pn').length === 4")
                ready()
                page.locator('[data-preview="close"]').click()
                ready()
                check('离开局部图恢复缩放和平移', zoom() == '125%' and far(pos(b['id']), origin) < 1, (zoom(), origin, pos(b['id'])))
                page.locator('[data-prb="zoomFit"]').click(); ready()
                check('复位视图', zoom() == '100%', zoom())

                page.locator('[data-prb-field="query"]').fill('端点')
                page.locator('.prb-result').first.wait_for()
                check('搜索命中问题且保留全图', page.locator('.prb-result').first.get_attribute('data-id') == b['id'] and page.locator('.prb-pn').count() == 4)
                page.keyboard.press('Enter'); page.locator('.prb-issue').wait_for()
                check('搜索回车打开问题', page.locator('.prb-issue h2').inner_text() == b['title'])
                page.locator('[data-preview="close"]').click()

                page.reload(wait_until='networkidle'); ready()
                check('刷新后仍停留在图谱', page.locator('.prb-surface').is_visible())

                page.emulate_media(reduced_motion='reduce')
                page.reload(wait_until='networkidle'); ready()
                check('减少动效时不绽放', page.locator('.prb-surface').get_attribute('data-sim') == 'idle')
                p_a, p_q0 = pos(a['id']), pos(q[0])
                x, y = center(a['id'])
                page.mouse.move(x, y); page.mouse.down(); page.mouse.move(x + 80, y, steps=6); page.mouse.up(); ready()
                check('减少动效时只移动被拖的节点', far(pos(a['id']), p_a) > 40 and far(pos(q[0]), p_q0) < 0.2, (pos(a['id']), p_a, pos(q[0]), p_q0))
                page.emulate_media(reduced_motion='no-preference')

                for theme in ('light', 'dark'):
                    page.evaluate("t=>{document.documentElement.dataset.theme=t;localStorage.setItem('omrs-theme',t)}", theme)
                    for width in (390, 1024, 1440):
                        page.set_viewport_size({'width': width, 'height': 960 if width > 760 else 844})
                        page.evaluate('document.fonts.ready')
                        audit = page.evaluate(visual.AUDIT_JS)
                        stage = page.locator('.prb-graph-stage').bounding_box()
                        check(f'{theme}/{width}图谱布局', not audit['page_overflow_x'] and audit['small_targets'] == 0 and stage and stage['height'] >= 260, {**audit, 'stage': stage})
                        page.screenshot(path=str(out / f'graph-{theme}-{width}.png'))
                page.locator('.prb-graph-settings [data-prb="settings"]').click()
                page.locator('[data-graph-pref="preview"]').select_option('float')
                page.keyboard.press('Escape')
                page.reload(wait_until='networkidle'); ready()
                page.mouse.click(*pos(a['id']))
                page.locator('.prb-preview.is-float .prb-issue').wait_for()
                stage = page.locator('.prb-graph-stage').bounding_box()
                floating = page.locator('.prb-preview.is-float').bounding_box()
                check('记住浮窗偏好且浮窗在画布内', all(floating[k] >= stage[k] and floating[k] + floating[size] <= stage[k] + stage[size]
                                                  for k, size in [('x', 'width'), ('y', 'height')]))
                page.locator('[data-preview="pin"]').click()
                check('浮窗固定到侧栏', page.locator('.prb-preview.is-side').is_visible())
                ready()
                page.route('**/api/problems/graph?*preview=*', lambda r: r.abort(), times=1)
                page.mouse.click(*pos(d['id']))
                page.locator('[data-preview="retry"]').wait_for()
                check('读取错误保留上次预览', page.locator('.prb-issue h2').inner_text() == a['title'])
                page.locator('[data-preview="retry"]').click()
                page.get_by_text('还没有关联题目。', exact=True).wait_for()
                check('重试打开无关联问题', page.locator('.prb-issue h2').inner_text() == d['title'])
                page.keyboard.press('Escape')
                page.add_init_script("window.Worker = undefined")
                page.reload(wait_until='networkidle'); ready()
                check('无 Worker 时分帧布局', page.locator('.prb-surface').get_attribute('data-layout') == 'frame')
                page.locator('.prb-graph-settings [data-prb="settings"]').click()
                check('重新打开保留拖后固定', page.locator('[data-graph-pref="pin"]').is_checked())
                page.locator('[data-graph-pref="shared"]').check()
                page.wait_for_function("document.querySelectorAll('.prb-qn').length === 1")
                ready()
                check('只看共享题不隐藏孤立问题', page.locator('.prb-pn').count() == 4)
                page.locator('[data-graph-pref="shared"]').uncheck()
                page.locator('[data-graph-pref="numbers"]').uncheck()
                page.locator('.prb-graph-settings [data-prb="settings"]').click()
                ready()
                page.mouse.move(*pos(a['id']))
                page.wait_for_selector('.prb-pn[data-emphasis="selected"]')
                check('隐藏题号仍高亮直接邻居', page.locator('.prb-qn[data-emphasis="near"]').count() == 3
                      and not page.locator('.prb-qn span:not([hidden])').count())
                page.mouse.move(400, 90)
                page.locator('[data-prb="resetLayout"]').click(); ready()
                page.evaluate('''() => {
                  const ctx = document.querySelector('.prb-surface canvas').getContext('2d'), original = ctx.clearRect;
                  window.paints = 0;
                  ctx.clearRect = function(...args) { window.paints++; original.apply(ctx, args); };
                }''')
                page.wait_for_timeout(180)
                check('稳定后停止重绘', page.evaluate("window.paints") == 0)
                touch = browser.new_context(viewport={'width': 390, 'height': 844}, has_touch=True, is_mobile=True, device_scale_factor=2)
                phone = touch.new_page()
                phone.on('pageerror', lambda e: errors.append(str(e)))
                open_app(phone, base, 'problems')
                phone.wait_for_selector('.prb-surface[data-sim="idle"]')
                dims = phone.locator('.prb-surface canvas').evaluate('e => [e.clientWidth, e.width]')
                check('按设备像素比绘制', dims[0] * 2 == dims[1])
                rect = phone.locator(f'[data-node="{q[2]}"]').bounding_box()
                phone.touchscreen.tap(rect['x'] + 16, rect['y'] + 16)
                phone.locator('.prb-preview.is-side .qv-q').wait_for()
                phone.wait_for_selector('.prb-surface[data-sim="idle"]')
                stage = phone.locator('.prb-surface').bounding_box()
                panel = phone.locator('.prb-preview').bounding_box()
                check('手机点按进入一层局部图，预览在下方', phone.locator('.prb-qn').count() == 1 and phone.locator('.prb-pn').count() == 2 and panel['y'] >= stage['y'] + stage['height'])
                check('手机局部图能继续翻看全图题目', phone.locator('.prb-turn').is_visible())
                cdp = touch.new_cdp_session(phone)
                def fingers(action, span):
                    points = [{'x': stage['x'] + stage['width'] / 2 + v, 'y': stage['y'] + stage['height'] / 2} for v in (-span, span)] if span else []
                    cdp.send('Input.dispatchTouchEvent', {'type': action, 'touchPoints': points})
                fingers('touchStart', 40)
                fingers('touchMove', 60)
                fingers('touchMove', 80)
                fingers('touchEnd', 0)
                phone.wait_for_function("parseInt(document.querySelector('.prb-zoom output').value) > 140")
                check('双指缩放不触发误开', phone.locator('.prb-preview').get_attribute('data-preview-id') == q[2])
                phone.locator('[data-preview="expand"]').tap()
                check('手机展开阅读', not phone.locator('.prb-graph').is_visible() and phone.locator('.prb-preview').bounding_box()['height'] > 500)
                phone.locator('[data-preview="close"]').tap()
                phone.wait_for_function("document.querySelectorAll('.prb-qn').length === 5")
                check('关闭手机阅读回到全图', phone.locator('.prb-pn').count() == 4)
                touch.close()
                check('图谱操作保留历史问题事实', problems.get(vault, c['id'])['revision'] == 2)
                check('无浏览器脚本错误', not errors, errors)
                context.close()
                if not os.environ.get('OMRS_TEST_CDP_URL'): browser.close()
        finally:
            proc.terminate(); proc.wait(timeout=10)
            (out / 'report.json').write_text(json.dumps({'checks': checks, 'errors': errors}, ensure_ascii=False, indent=2))
    print(f'{sum(c["ok"] for c in checks)}/{len(checks)} 通过；截图 {out}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
