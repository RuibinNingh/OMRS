"""问题工作台全库检索、历史局部图、勾选差异与整批冲突。使用临时 Vault 和独立 Chromium。"""
import os
from pathlib import Path
import sys
import tempfile

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests'), str(ROOT / 'tests/visual')]
import run as visual
from browser_runtime import launch_chromium, open_app
from omrs import problems, problem_store
from omrs.creation import create_question
from omrs.data_repository import mastery_rows
from omrs.question_ops import delete_question, suspend_question


def seed(vault):
    q = [create_question(vault, '数学', '几何', 5, question_text=stem, answer_text='首尾检查')
         for stem in ('已归档的题', '一条公共弦与圆', '停用题仍可预览', '旋转角度与半径', '单独求出斜率')]
    def issue(name, items):
        return problems.execute(vault, 'create_problem', {'request_id': name[:8], 'title': name,
            'description_md': '阅读' + name, 'question_ids': [item['question_id'] for item in items]})['problem']
    old = issue('很早以前保存的一个需要保留所有文字的长问题标题', q[:3])
    other = issue('折线夹角', [q[2]])
    main = issue('圆心位置与相交情况', [q[1]])
    last = issue('角度取值', [])
    with problem_store.connect(vault, write=True) as db:
        for i in range(498):
            problem_store.save(db, 'problem', {**last, 'id': f'PRB-legacy-{i}', 'title': f'合成问题第{i}项'})
    delete_question(vault, q[0]['uid'])
    suspend_question(vault, q[2]['uid'])
    return q, old, other, main, last


def run(vault, browser, base, out):
    q, old, other, main, last = seed(vault)
    ids = [item['question_id'] for item in q]
    before = mastery_rows(vault)
    context = browser.new_context(viewport={'width': 1440, 'height': 930}, reduced_motion='reduce')
    page = context.new_page()
    page.set_default_timeout(8000)
    writes, errors = [], []
    page.on('request', lambda r: writes.append(r.post_data_json) if r.url.endswith('/api/problems/write') else None)
    page.on('pageerror', lambda err: errors.append(str(err)))
    def check(label, result):
        assert result, label
        print(label, '通过', flush=True)

    def settled():
        page.wait_for_selector('.prb-surface[data-sim=idle]')
        page.wait_for_function("!document.querySelector('.prb-graph[aria-busy=true]')")
        page.evaluate("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")

    def search(keyword, node):
        page.locator('[data-prb-field="query"]').fill(keyword)
        page.locator(f'.prb-result[data-id="{node}"]').click()
        page.locator(f'.prb-preview[data-preview-id="{node}"]').wait_for()
        settled()

    def choose(name, key, checked):
        page.locator('#prb-links [data-link-query]').fill(name)
        el = page.locator(f'#prb-links [data-link-id="{key}"]')
        el.set_checked(checked)

    def start():
        page.locator('.prb-preview [data-prb="picker"]').click()
        page.locator('#prb-links .prb-link-option').first.wait_for()

    def apply():
        page.locator('#prb-links [data-dialog-ok]').click()

    def saved():
        page.wait_for_selector('#prb-links', state='detached')
        page.get_by_text('关联已更新', exact=True).last.wait_for()
        settled()

    try:
        open_app(page, base, 'problems')
        settled()
        check('首屏标出最近 500 个与总量', '当前展示最近 500 个问题，共 502 个' in page.locator('.prb-counts').inner_text())
        check('范围外的关系也计算共享题', '共享题 1' in page.locator('.prb-counts').inner_text())
        for width, height in [(390, 844), (1440, 930)]:
            page.set_viewport_size({'width': width, 'height': height})
            settled()
            clear = page.evaluate('''() => {
                const boxes = selector => [...document.querySelectorAll(selector)].map(el => el.getBoundingClientRect());
                const controls = boxes('.prb-counts,.prb-graph-settings,.prb-zoom,.prb-bottom-tools');
                const labels = boxes('.prb-pn span:not([hidden])');
                return labels.length > 1 && labels.every(a => controls.every(b =>
                    a.left >= b.right || a.right <= b.left || a.top >= b.bottom || a.bottom <= b.top));
            }''')
            check(f'{width} 宽度的密集图仍有标题且不挡范围和控件', clear)
            page.screenshot(path=str(out / f'range-{width}.png'))
        search('很早以前', old['id'])
        check('搜索范围外的问题打开两层局部图', page.locator('.prb-pn').count() == 3 and page.locator('.prb-qn').count() == 3)
        check('历史长标题显示全文，图上缩略', page.locator('.prb-issue h2').inner_text() == old['title']
              and page.locator(f'[data-node="{old["id"]}"] span').inner_text().endswith('…'))
        check('默认跳过已归档的首题', page.locator('[data-prb-paper]').get_attribute('data-prb-paper') == ids[1])
        page.locator('[data-preview="prev"]').click()
        check('归档题显示可解释的占位', '已归档' in page.locator('.prb-preview').inner_text())
        page.locator('[data-preview="directory"]').click()
        page.locator('[data-preview="jump"]').last.click()
        page.locator('.prb-preview .qv-q').get_by_text('停用题仍可预览').wait_for()
        check('停用题按身份预览', page.locator('[data-prb-paper]').get_attribute('data-prb-paper') == ids[2])
        page.screenshot(path=str(out / 'old-local.png'))
        start()
        page.locator('[data-links="filter"]').click()
        page.locator(f'[data-link-id="{ids[0]}"]').uncheck()
        page.locator('[data-links="filter"]').click()
        choose('旋转角度', ids[3], True)
        choose('斜率', ids[4], True)
        choose('旋转角度', ids[3], False)
        text = page.locator('.prb-link-summary').inner_text()
        check('跨搜索保留勾选与增删数量', '待添加 1' in text and '待移除 1' in text and not writes)
        page.screenshot(path=str(out / 'problem-options.png'))
        apply(); saved()
        stored = problems.get(vault, old['id'])
        check('问题侧一次写入且只递增一次', len(writes) == 1 and stored['revision'] == 2 and
              {item['question_id'] for item in stored['questions']} == {ids[1], ids[2], ids[4]})
        check('保存后仍在原题', page.locator('[data-prb-paper]').get_attribute('data-prb-paper') == ids[2])
        page.locator('[data-preview="close"]').click(); settled()
        search('公共弦', ids[1])
        check('题干命中并展示全部关联', page.locator('.prb-related button').count() == 2)
        start()
        choose('圆心位置', main['id'], False)
        choose('折线夹角', other['id'], True)
        choose('角度取值', last['id'], True)
        page.keyboard.press('Enter')
        check('搜索回车不提交变更', len(writes) == 1)
        problems.execute(vault, 'update_problem', {'request_id': 'external', 'id': last['id'],
            'expected_revision': 1, 'title': '角度取值更新'})
        apply()
        page.locator('[data-links="rebase"]').wait_for()
        check('任一版本冲突整批不写', len(writes) == 2 and problems.get(vault, main['id'])['revision'] == 1
              and problems.get(vault, other['id'])['revision'] == 1)
        check('冲突后勾选与差异仍保留', page.locator(f'[data-link-id="{last["id"]}"]').is_checked()
              and '待添加 2' in page.locator('.prb-link-summary').inner_text())
        page.screenshot(path=str(out / 'conflict.png'))
        page.locator('[data-links="rebase"]').click()
        page.get_by_text('已按最新版本核对', exact=False).wait_for()
        apply(); saved()
        page.wait_for_function("document.querySelectorAll('.prb-related button').length === 3")
        check('确认后增删在一次调用中生效', len(writes) == 3 and all(w['action'] == 'manage_problem_links' for w in writes)
              and len(writes[-1]['data']['items']) == 3 and problems.get(vault, last['id'])['revision'] == 3)
        page.locator('[data-preview="close"]').click(); settled()
        search(q[1]['uid'], ids[1])
        check('题号命中完整关联', '角度取值更新' in page.locator('.prb-related').inner_text())
        check('成绩与历史标题保持不变', mastery_rows(vault) == before and problems.get(vault, old['id'])['title'] == old['title'])
        check('浏览器无脚本错误', not errors)
    except Exception:
        page.screenshot(path=str(out / 'failure.png'))
        (out / 'failure.txt').write_text(str(errors) + '\n' + page.locator('body').inner_text()[-2500:])
        raise
    finally:
        context.close()


if __name__ == '__main__':
    evidence = Path(os.environ.get('OMRS_E2E_SHOTS') or tempfile.mkdtemp(prefix='atlas-evidence-'))
    evidence.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='omrs-problem-links-') as tmp, sync_playwright() as pw:
        proc, port = visual.start_server(str(ROOT), tmp, str(evidence / 'server.log'))
        try:
            browser = launch_chromium(pw)
            run(tmp, browser, f'http://127.0.0.1:{port}', evidence)
            if not os.environ.get('OMRS_TEST_CDP_URL'):
                browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=10)
