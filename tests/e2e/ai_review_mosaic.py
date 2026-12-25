"""真实审核中心拼接、清单和大图。全部数据在独立的临时 Vault 构建，助手使用本地送审核心，不调用模型。"""
from contextlib import contextmanager
import hashlib
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread, Event

ROOT = Path(__file__).resolve().parents[2]
if sys.path and Path(sys.path[0]).resolve() == Path(__file__).resolve().parent:
    sys.path.pop(0)
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from e2e_navigation import edit_draft
from browser_runtime import launch_chromium, open_app
from omrs import ai_review, drafts, label_plan_prepare, label_plan_review, problem_review, question_workflow
from omrs.agent import runtime
from omrs.agent.tools import build_registry
from omrs.common import save_config
from omrs.creation import create_question
from omrs.mcp.keys import create_key
from omrs.mcp.question_write import propose
from omrs.server import OMRSHandler

TRIANGLE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 340 188" width="340" height="188">
<title>直角三角形中的高</title><rect width="340" height="188" fill="white"/>
<path d="M30 146 L110 26 L290 146 Z M103 36 L114 43 L121 33" fill="none" stroke="#1c2633" stroke-width="2"/>
<path d="M110 26 V146" stroke="#1756bc" stroke-dasharray="6 4" stroke-width="2"/>
<path d="M110 133 H123 V146" stroke="#1756bc" fill="none" stroke-width="2"/>
<text x="10" y="152" font-size="19">A</text><text x="297" y="152" font-size="19">B</text>
<text x="104" y="20" font-size="19">C</text><text x="104" y="170" font-size="19">D</text>
<text x="62" y="170" font-size="18">4</text><text x="194" y="170" font-size="18">9</text>
<text x="121" y="99" fill="#1756bc" font-size="22">?</text></svg>"""
PARABOLA = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 340 210" width="340" height="210">
<title>二次函数的最小值</title><rect width="340" height="210" fill="white"/>
<path d="M40 18 V182 M100 18 V182 M160 18 V182 M220 18 V182 M280 18 V182 M20 30 H312 M20 60 H312 M20 90 H312 M20 120 H312 M20 150 H312" stroke="#c3cfde" fill="none" stroke-width="1.5"/>
<path d="M20 120 H318 M310 112 L318 120 L310 128 M40 186 V12 M32 20 L40 12 L48 20" stroke="#354454" stroke-width="2" fill="none"/>
<path d="M40 30 Q160 270 280 30" stroke="#1756bc" stroke-width="5" fill="none"/>
<path d="M40 150 H160 V120" stroke="#1756bc" stroke-width="2" stroke-dasharray="6 4" fill="none"/>
<circle cx="160" cy="150" r="7" fill="#1756bc"/>
<text x="3" y="157" font-size="22">−1</text><text x="154" y="183" font-size="22">2</text></svg>"""


def seed(vault):
    save_config(vault, {'agent_enabled': True})
    key = create_key(vault, '审核测试', ['omrs:read', 'question:propose', 'label:write', 'problem:read', 'problem:write'])['key_id']
    data = {}
    def question(category, text):
        return create_question(vault, '数学', category, 5, question_text=text)
    change = create_question(vault, '数学', '二次函数', 5, related_tags=['配方法'],
                             question_text='求函数 $f(x)=x^2-4x+3$ 在区间 $[1,4]$ 上的最小值。',
                             answer_text='当 x = 1 时，最小值为 0。')
    data['question'] = change
    logs = question('对数函数', '求对数函数 y = ln(x − 1) 的零点。')
    old = question('匀变速运动', '汽车从静止开始做匀加速直线运动，求第 3 秒末的速度。')
    feedback = [question(name, text) for name, text in [
        ('等比数列', '求首项为 2、公比为 3 的等比数列的前五项和。'),
        ('正弦定理', '已知边 a、b 和角 A，求角 B。'),
        ('圆锥曲线', '求椭圆的离心率。')]]
    session = [question(name, text) for name, text in [
        ('诱导公式', '化简 sin(π + x)。'), ('图像平移', '说明 y = sin(x − 1) 的平移方向。'),
        ('最小正周期', '求 y = sin(2x) 的最小正周期。'), ('正弦定理', '利用正弦定理求外接圆半径。')]]
    labels = [question(name, '求参数的取值范围。') for name in ('判别式', '单调区间', '对数真数', '分式方程')]
    def digest(q):
        return hashlib.sha256((Path(vault) / q['file_path']).read_bytes()).hexdigest()

    rt = runtime.get_runtime(vault)
    conv = rt.create_conversation()['id']
    rt.set_permission_mode(conv, 'hold', {'kind': 'web', 'access': 'direct', 'client_ip': '127.0.0.1'})
    run = runtime.Run('run_mosaic', conv, 'faux', rt.store)
    rt.store.create_run(run.id, conv, 'faux')
    registry = build_registry()
    hooks = runtime.Hooks(rt, run, registry)
    def agent(tool, args):
        call = {'id': 'call_' + tool, 'name': tool, 'args': args}
        verdict = hooks.before_tool_call(call, registry.get(tool))
        assert verdict['status'] == 'deferred', verdict
        return ai_review.by_identity(vault, runtime._review_identity(run.id, call['id']))['operation_id']

    origin = {'conversation_id': conv, 'run_id': run.id, 'tool_call_id': 'workflow'}
    data['workflow'] = question_workflow.create_agent(vault, {
        'subject': '数学', 'category': '不等式', 'knowledge_points': ['含参不等式的解集'],
        'blocks': [{'section': '题目', 'kind': 'text', 'text': '讨论 $ax>1$ 的解集。'}],
        'problem': {'new_problem': {'title': '忽略参数的符号', 'subject': '数学'}},
        'reflection': {'content_md': '两边同时除以负数，忘记改变不等号方向。'},
    }, origin)['id']
    data['reflection'] = problem_review.propose(vault, key, 'add_reflection_entry', {
        'request_id': 'reflection', 'question_id': logs['question_id'], 'occurred_at': '2026-12-20',
        'content_md': '解出 x 后，忘记代回原式检查 x − 1 是否大于零。'}, '')['id']
    data['session'] = agent('create_review_session', {'items': [
        {'uid': q['uid'], 'source': 'due' if i < 3 else 'proficiency'} for i, q in enumerate(session)]})
    statement = '第一题自己做对了，第二题看了提示才想起来，最后一道还是没做出来。'
    rt.store.add_message(conv, run.id, {'role': 'user', 'content': statement})
    data['feedback'] = agent('record_feedback', {'user_statement': statement, 'items': [
        {'uid': q['uid'], 'is_correct': i < 2, 'sub_score': [10, 6, 2][i]} for i, q in enumerate(feedback)]})
    plan = label_plan_prepare.stage(vault, 'mcp', key, 'labels', {
        'scope': {'subject': '数学'}, 'reason': '集中复习容易遗漏边界条件的题目。',
        'label_changes': [{'action': 'create', 'key': 'edge', 'name': '边界条件'}],
        'question_changes': [{'question_id': q['question_id'], 'expected_content_hash': digest(q),
                              'add': ['edge'], 'reason': '需检验取值边界。'} for q in labels]})
    data['labels'] = label_plan_review.propose_mcp(vault, key, 'plan', plan['plan_id'], plan['version'])['id']
    data['suspend'] = agent('suspend_question', {'uid': old['uid'], 'reason': '与同组练习重复，保留历史记录。'})
    data['update'] = propose(vault, key, 'changes', change['uid'], change['question_id'], digest(change),
                             {'answer_text': '当 x = 2 时，最小值为 −1。', 'knowledge_points': ['配方法', '区间最值'],
                              'diagrams': [{'section': '答案', 'svg': PARABOLA}]},
                             reason='顶点在给定区间内，按顶点坐标更正最小值。')['id']
    data['draft'] = drafts.create_draft(vault, {
        'subject': '数学', 'category': '几何', 'knowledge_points': ['直角三角形中的高'],
        'blocks': [{'kind': 'text', 'section': '题目', 'text': '在直角三角形 ABC 中，CD 是斜边 AB 上的高。已知 AD = 4，DB = 9，求 CD 的长。'},
                   {'kind': 'svg', 'section': '题目', 'svg': TRIANGLE},
                   {'kind': 'text', 'section': '答案', 'text': 'CD = 6。由射影定理，CD² = 4 × 9 = 36。'}],
    }, {**origin, 'tool_call_id': 'geometry'})['id']
    rt.store.save_run(run.id, status='done', stats=runtime.run_stats(run.statistics), ended=True)
    return data


@contextmanager
def isolated():
    for name in ('OMRS_SYSTEMD_SERVICE', 'OMRS_BOXDETECT_CONTROL', 'OMRS_TEST_CDP_URL'):
        os.environ.pop(name, None)
    with tempfile.TemporaryDirectory(prefix='omrs-mosaic-') as vault:
        subprocess.run([sys.executable, str(ROOT / 'tests/fixtures/make_vault.py'), '--out', vault, '--profile', 'empty'],
                       check=True, stdout=subprocess.DEVNULL)
        data = seed(vault)
        class Handler(OMRSHandler):
            vault_path = vault
            def log_message(self, *_args):
                pass
        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                yield vault, f'http://127.0.0.1:{server.server_port}', data
            finally:
                server.shutdown()
                worker.join(timeout=5)
                runtime._RUNTIMES.pop(os.path.abspath(vault), None)


def browser_checks(base, vault, ids, out):
    from playwright.sync_api import sync_playwright
    checks, errors, failures, reads, writes = [], [], [], [], []

    def check(name, condition):
        if not condition:
            raise AssertionError(name)
        checks.append(name)
        print('PASS', name, flush=True)

    with sync_playwright() as pw:
        browser = launch_chromium(pw)
        page = browser.new_page(viewport={'width': 1440, 'height': 900})
        page.add_init_script("localStorage.setItem('omrs-theme','light')")
        page.on('pageerror', lambda exc: errors.append(str(exc)))
        page.on('response', lambda r: failures.append((r.status, r.url)) if r.status >= 400 else None)
        page.on('request', lambda r: reads.append(r.url) if '/ai-review/detail?' in r.url else None)
        page.on('request', lambda r: writes.append(r.url) if r.method == 'POST' and
                any(x in r.url for x in ('/api/ai-review/', '/api/drafts/')) else None)
        page.set_default_timeout(8000)
        def action(key):
            return page.locator(f'[data-action="ai-review.{key}"]')
        def piece(key):
            return page.locator(f'.arv-piece[data-key="piece-{ids[key]}"]')
        def ready():
            page.wait_for_function('document.querySelectorAll(`.arv-piece[data-ready="true"]`).length === 8')
        def shot(name):
            page.mouse.move(2, 2)
            page.evaluate('document.fonts.ready')
            page.screenshot(path=str(out / (name + '.png')), animations='disabled')
        def size(width, height):
            page.set_viewport_size({'width': width, 'height': height})
            page.evaluate('document.fonts.ready')
        def audit():
            return page.evaluate("""() => {
              const host = document.querySelector('.arv-mosaic');
              const controls = [...host.querySelectorAll('button,input')].filter(e => e.getClientRects().length);
              return document.documentElement.scrollWidth <= innerWidth + 1 && host.scrollWidth <= host.clientWidth + 1
                && controls.every(e => e.getBoundingClientRect().height >= (innerWidth <= 760 ? 40 : 28))
                && [...host.querySelectorAll('.arv-piece, .arv-proof-content')].every(e => e.scrollWidth <= e.clientWidth + 1);
            }""")
        open_app(page, base, 'ai-review?draft=' + ids['draft'])
        page.locator('.drf-detail').wait_for()
        shot('single')
        edit_draft(page, ids['draft'])
        action('draftEditFields').click()
        note = page.locator('[data-input="ai-review.draftField"][data-arg="note"]')
        note.fill('尚未保存的个人备注')
        action('batchShow').click()
        page.get_by_role('button', name='留在当前').click()
        check('取消进入批量审核会保留未保存草稿与编辑器', note.input_value() == '尚未保存的个人备注'
              and not page.locator('.arv-mosaic').count())
        reads.clear()
        action('batchShow').click()
        page.get_by_role('button', name='放弃修改并离开').click()
        ready()
        check('由草稿进入拼接，页面不再保留隐藏编辑器', page.locator('#ib-stage-drafts').count() == 0 and 'batch=1' in page.url)
        check('初始没有预选，未选时不能核对', action('batchPrepare').is_disabled() and not page.locator('.arv-piece input:checked').count())
        check('真实题图与改题配图均已载入', page.evaluate("""() => {
          const imgs = [...document.querySelectorAll('.arv-piece-art img')];
          return imgs.length === 2 && imgs.every(i => i.complete && i.naturalWidth > 0);
        }"""))
        check('正文改动、标记、错因、复习计划、停用与评分均来自详情',
              all(text in piece(key).inner_text() for key, text in [('update', '−1'), ('labels', '边界条件'),
                  ('reflection', '代回原式'), ('session', '图像平移'), ('suspend', '停止复习推荐'), ('feedback', '10 分')]))
        check('联合录入只提供单独审核', not piece('workflow').locator('input').count() and '单独审核' in piece('workflow').inner_text())
        shot('unselected')
        for key in ('draft', 'update', 'feedback'):
            piece(key).click()
        check('点拼块选中三项，底部全选为半选', page.locator('.arv-piece input:checked').count() == 3
              and page.locator('[data-change="ai-review.batchVisible"]').evaluate('e=>e.indeterminate'))
        page.wait_for_timeout(2750)
        check('同版本轮询未重复读取详情', len(reads) == 8)
        for theme in ('light', 'dark'):
            page.evaluate('v => document.documentElement.dataset.theme=v', theme)
            for width in (1440, 1280, 1024, 760, 390, 320):
                size(width, 900 if width > 760 else 1150)
                check(f'拼接 {theme}/{width} 无横向溢出，按钮与勾选区域达标', audit())
                shot(f'board-{theme}-{width}')
        page.evaluate("document.documentElement.dataset.density='compact'")
        for width in (1440, 1024, 390, 320):
            size(width, 844)
            check(f'紧凑密度 {width} 勾选可点、顶栏角标完整',
                  audit() and page.locator('#tab-review-count').evaluate(
                      'el=>el.getBoundingClientRect().right<=el.closest(".subnav-group").getBoundingClientRect().right+1'))
        page.evaluate("document.documentElement.dataset.density='comfortable'")
        page.evaluate("document.documentElement.dataset.theme='light'")
        size(390, 844)
        shot('phone')
        page.mouse.move(188, 404)
        page.mouse.wheel(0, 900)
        page.wait_for_function('window.scrollY>0 && innerHeight+window.scrollY>=document.documentElement.scrollHeight-2')
        check('手机滚到底仍可核对，操作栏与底栏分离',
              action('batchPrepare').evaluate('e=>e.getBoundingClientRect().bottom <= document.querySelector(".bottom-nav").getBoundingClientRect().top'))
        original_top = page.evaluate('window.scrollY')
        piece('reflection').locator('.arv-piece-open button').click()
        page.locator('.arv-zoom-back').click()
        check('手机放大后返回原阅读位置和焦点', abs(page.evaluate('window.scrollY') - original_top) <= 2 and
              piece('reflection').locator('.arv-piece-open button').evaluate('el=>document.activeElement===el'))
        size(1440, 900)
        action('batchMode').last.click()
        check('清单保持勾选和顺序', page.locator('.arv-tiles[data-mode="list"] .arv-piece input:checked').count() == 3)
        shot('list')
        piece('draft').locator('button').click()
        check('放大只读原题与答案，保留三项选择', 'CD = 6' in page.locator('.arv-zoom-body').inner_text()
              and page.locator('.arv-zoom-rail input:checked').count() == 3)
        shot('zoom')
        page.keyboard.press('j')
        check('J/K 切换放大详情，不触发审批', '顶点' in page.locator('.arv-zoom-body').inner_text())
        shot('change')
        for key in ('k', 'a', 'r', 'Delete', 'Escape'):
            page.keyboard.press(key)
        check('Esc 回到清单，无隐藏编辑器快捷键写入', page.locator('[data-mode="list"]').is_visible() and not writes)
        action('batchMode').first.click()
        piece('workflow').locator('[data-action="ai-review.batchSingle"]').click()
        page.locator('.arv-operation').wait_for()
        check('联合录入进入真实单项审核，其他勾选仍在', action('approve').is_visible() and '3 项' in action('batchPrepare').inner_text())
        shot('workflow')
        action('batchShow').click()
        ready()
        piece('suspend').click()
        action('batchPrepare').click()
        action('batchRun').wait_for()
        check('停用题目要求明确核对停止推荐的后果', action('batchRun').is_disabled() and '停止复习推荐' in page.locator('.arv-batch-danger').inner_text())
        page.locator('[data-change="ai-review.batchAcknowledge"]').check()
        check('确认后果才可继续', action('batchRun').is_enabled())
        shot('risk')
        action('batchCancel').click()
        ready()
        piece('suspend').click()
        action('batchPrepare').click()
        action('batchRun').wait_for()
        check('冻结预览按勾选顺序，显示真实反馈和前后差异',
              page.locator('.arv-batch-entry').evaluate_all('els=>els.map(e=>e.dataset.batchEntry)') ==
              [ids[k] for k in ('draft', 'update', 'feedback')] and page.locator('.arv-proof-row').count() == 3
              and page.locator('.arv-proof-line ins').count() == 2)
        check('核对阶段没有业务写入或可编辑项', not writes and not page.locator('.arv-proof-grid :is(input,textarea,select)').count())
        for width, height in [(320, 844), (390, 844), (1024, 900), (1440, 1120)]:
            size(width, height)
            check(f'核对 {width} 无横向溢出，按钮与勾选区域达标', audit())
            shot(f'proof-{width}')
        action('batchRun').click()
        page.locator('.arv-results').wait_for()
        page.wait_for_function("document.querySelector('#tab-review-count')?.textContent==='5'")
        check('实际入库、改题、记录反馈全部完成，待审角标从 8 减到 5',
              '已完成 3 项' in page.locator('.arv-batch-top').inner_text() and len(writes) == 3)
        check('复核题库内容和提交回执',
              '−1' in (Path(vault) / ids['question']['file_path']).read_text()
              and drafts.get_draft(vault, ids['draft'])['status'] == 'done'
              and ai_review.detail(vault, ids['feedback'])['result']['recorded'] == 3)
        size(1440, 900)
        shot('results')
        action('batchCancel').click()
        page.locator('.arv-piece').first.wait_for()
        check('本批成功后只剩五项，无重复勾选', page.locator('.arv-piece').count() == 5 and action('batchPrepare').is_disabled())
        action('batchHide').click()
        page.locator('.arv-operation').wait_for()
        check('退出后恢复原先仍待审核的单项', ids['workflow'] in page.url)
        action('batchShow').click()
        page.reload(wait_until='networkidle')
        check('刷新可直达拼接，不恢复旧的批准范围', page.locator('.arv-piece').count() == 5 and action('batchPrepare').is_disabled())
        check('全程无脚本错误与资源请求失败', not errors and not failures)
        browser.close()
    (out / 'checks.json').write_text(json.dumps(checks, ensure_ascii=False, indent=2))
    print(f'{len(checks)} 项检查通过，证据 {out}', flush=True)


def main():
    with isolated() as (vault, base, ids):
        if '--preview' in sys.argv:
            print(f'本机临时题库（关闭后清除） {base}/?unlocked=1#/ai-review?batch=1', flush=True)
            print('按 Ctrl+C 停止预览。', flush=True)
            try:
                Event().wait()
            except KeyboardInterrupt:
                pass
            return
        out = Path(os.environ.get('OMRS_MOSAIC_SHOTS') or tempfile.mkdtemp(prefix='omrs-mosaic-shots-'))
        out.mkdir(exist_ok=True, parents=True)
        browser_checks(base, vault, ids, out)


if __name__ == '__main__':
    main()
