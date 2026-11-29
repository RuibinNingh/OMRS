"""即时练习工作台：真实浏览器验证菜单、首屏、排版、队列与原位错因。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
sys.path.insert(0, str(ROOT / 'tests/e2e'))
from browser_runtime import launch_chromium, open_app
from instant import visual
from fixtures.make_vault import make_image
from omrs.creation import create_question
from playwright.sync_api import sync_playwright, expect


def main():
    os.environ.pop('OMRS_SYSTEMD_SERVICE', None)
    os.environ.pop('OMRS_BOXDETECT_CONTROL', None)
    evidence = Path(os.environ.get('OMRS_INSTANT_SHOTS', tempfile.mkdtemp(prefix='omrs-instant-shots-')))
    evidence.mkdir(parents=True, exist_ok=True)
    checks, errors = [], []

    def check(name, value, detail=None):
        checks.append({'name': name, 'ok': bool(value), 'detail': detail})
        print(('通过 ' if value else '失败 ') + name + (f'：{detail}' if detail is not None else ''), flush=True)
        assert value, name

    def load(page):
        open_app(page, base, 'instant')
        page.select_option('#instant-subject', '数学')
        page.locator('.inst-bar [data-action="instant.load"]').click()
        page.locator('[data-qv-host] .qv').wait_for()
        page.evaluate('document.fonts.ready')

    with tempfile.TemporaryDirectory(prefix='omrs-instant-workspace-') as work:
        vault = Path(work) / 'vault'
        subprocess.run([sys.executable, str(ROOT / 'tests/fixtures/make_vault.py'), '--out', str(vault)], check=True, capture_output=True)
        create_question(str(vault), '数学', '滚动回归', 5,
            question_text='\n\n'.join(f'第{n}步：检查函数定义域与端点，写出推导过程并解释每一次变形的依据。给出一个满足条件和一个不满足条件的例子，再核对边界。' for n in range(30)),
            answer_text='核对全部边界后得到结论。', question_images=[make_image('sine')])
        proc, port = visual.start_server(str(ROOT), str(vault), str(evidence / 'server.log'))
        base = f'http://127.0.0.1:{port}'
        try:
            with sync_playwright() as pw:
                browser = launch_chromium(pw)
                for theme in ('light', 'dark'):
                    for width in (320, 390, 1024, 1440):
                        ctx = browser.new_context(viewport={'width': width, 'height': 900 if width > 760 else 844})
                        ctx.add_init_script(f"localStorage.setItem('omrs-theme','{theme}')")
                        page = ctx.new_page()
                        page.on('pageerror', lambda error: errors.append(str(error)))
                        load(page)
                        key = f'{theme}-{width}'
                        metrics = page.evaluate('''() => ({
                          top: Math.round(document.querySelector('[data-qv-host] .q-md').getBoundingClientRect().top),
                          overflow: document.documentElement.scrollWidth > innerWidth + 1,
                          rail: !!document.querySelector('.inst-rail').offsetParent,
                          small: [...document.querySelectorAll('#panel-instant button, #panel-instant select')].filter(e => e.offsetParent && e.getBoundingClientRect().height < (innerWidth <= 760 ? 40 : 28)).map(e=>e.outerHTML)
                        })''')
                        check(f'{key} 首屏、队列断点与操作尺寸', not metrics['overflow'] and not metrics['small'] and metrics['rail'] == (width > 1160) and (width > 760 or metrics['top'] <= 320), metrics)
                        check(f'{key} 未翻答案没有占位与答案DOM', page.locator('.qv-locked, .q-answer-md').count() == 0)
                        page.screenshot(path=str(evidence / f'{key}-ready.png'), full_page=True)
                        page.get_by_role('button', name='显示答案', exact=True).click()
                        expect(page.locator('.q-answer-md')).to_be_visible()
                        page.locator('.inst-verdict__btn--no').click()
                        page.get_by_role('button', name='收起答案', exact=True).click()
                        check(f'{key} 收起答案保留判定分数', page.locator('.q-answer-md').count() == 0 and page.locator('.inst-score__value').inner_text() == '4' and page.locator('.inst-verdict__btn--no').get_attribute('aria-pressed') == 'true')
                        page.get_by_role('button', name='显示答案', exact=True).click()
                        page.locator('[data-action="instant.layoutMenu"]').click()
                        before = page.locator('.inst-card__title').inner_text()
                        page.keyboard.press('j')
                        page.keyboard.press('Control+Enter')
                        check(f'{key} 菜单隔离切题和提交快捷键', page.locator('.inst-card__title').inner_text() == before and page.locator('.inst-q.is-submitted').count() == 0)
                        page.get_by_role('menuitem', name='左右对照', exact=False).click()
                        page.locator('[data-qv-host] .qv-split').wait_for()
                        columns = page.locator('.qv-split').evaluate('(e) => getComputedStyle(e).gridTemplateColumns.split(" ").length')
                        check(f'{key} 左右对照在窄容器自动上下排列', columns == (1 if width <= 760 else 2))
                        page.screenshot(path=str(evidence / f'{key}-answer.png'), full_page=True)
                        page.locator('[data-action="instant.tools"]').click()
                        page.get_by_role('menuitem', name='重置本题判定', exact=True).click()
                        check(f'{key} 重置不收答案且清除判定', page.locator('.q-answer-md').count() == 1 and page.locator('.inst-verdict__btn[aria-pressed="true"]').count() == 0)
                        page.locator('[data-action="instant.tools"]').click()
                        page.evaluate("async () => { await Promise.all(document.getAnimations().filter(a => a.effect?.getTiming().iterations !== Infinity).map(a => a.finished.catch(() => {}))); }")
                        page.screenshot(path=str(evidence / f'{key}-menu.png'), full_page=False)
                        page.keyboard.press('Escape')
                        check(f'{key} 关闭菜单归还焦点', page.locator('[data-action="instant.tools"]').evaluate('(e) => document.activeElement === e'), page.evaluate('document.activeElement.tagName'))
                        if width <= 1160:
                            page.locator('[data-action="instant.queue"]').click()
                            expect(page.locator('.inst-queue-drawer')).to_be_visible()
                            page.select_option('#instant-queue-drawer', 'wrong')
                            check(f'{key} 队列筛选空状态', '此状态下没有题目' in page.locator('.inst-queue-drawer').inner_text())
                            page.select_option('#instant-queue-drawer', 'all')
                            page.evaluate("async () => { await Promise.all(document.getAnimations().filter(a => a.effect?.getTiming().iterations !== Infinity).map(a => a.finished.catch(() => {}))); }")
                            page.screenshot(path=str(evidence / f'{key}-queue.png'), full_page=False)
                            page.locator('.inst-queue-drawer .inst-q[data-arg="2"]').click()
                            expect(page.locator('.inst-queue-drawer')).to_have_count(0)
                            check(f'{key} 抽屉按原序号切题并关闭', '第 3 题' in page.locator('.inst-card__title').inner_text())
                        ctx.close()
                ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
                page = ctx.new_page()
                page.on('pageerror', lambda error: errors.append(str(error)))
                load(page)
                page.evaluate('window.instantHost = document.querySelector("[data-qv-host]")')
                page.locator('[data-action="instant.settings"]').click()
                page.locator('[data-action="instant.settings"]').click()
                page.locator('[data-action="instant.focus"]').click()
                check('专注模式不重建题面且隐藏侧栏', page.locator('.inst-rail').is_hidden() and page.evaluate('window.instantHost === document.querySelector("[data-qv-host]")'))
                page.locator('.inst-card__title').click()
                page.keyboard.press('Escape')
                check('Esc退出专注', page.locator('.inst-rail').is_visible())
                page.get_by_role('button', name='记错因', exact=True).click()
                editor = page.locator('#modal [data-ref-input="content_md"]')
                expect(editor).to_be_visible()
                editor.fill('合成练习错因：忽略定义域边界。')
                page.locator('#modal [data-ref="save"]').click()
                page.get_by_text('已保存；可以继续补记下一条。', exact=True).wait_for()
                page.keyboard.press('Escape')
                expect(page.locator('#modal')).to_have_count(0)
                check('快捷错因真实保存且不翻开练习答案', page.locator('#panel-instant .q-answer-md').count() == 0)
                uid = page.locator('[data-qv-host]').get_attribute('data-uid')
                page.locator('[data-action="instant.labels"]').click()
                picker = page.locator('.label-picker-pop')
                picker.wait_for()
                option = picker.locator('[data-lbl-name]').first
                name = option.get_attribute('data-lbl-name')
                selected = 'selected' in option.get_attribute('class').split()
                option.click()
                picker.locator('[data-lbl-save]').click()
                expect(picker).to_have_count(0)
                page.wait_for_function('''([name, expected]) => [...document.querySelectorAll('.inst-card__tags [data-lbl-name]')].some(e => e.dataset.lblName === name) === expected''', arg=[name, not selected])
                check('标记工具保存并立即刷新本题标签', True)
                catalog = page.request.get(base + '/api/boards').json()
                created = page.request.post(base + '/api/board/create', data={'name': '练习工具测试', 'uids': [], 'expected_catalog_revision': catalog['catalog_revision']})
                assert created.ok, created.text()
                page.locator('[data-action="instant.board"]').click()
                page.get_by_role('option', name='练习工具测试', exact=False).click()
                expect(page.locator('.bpicker')).to_have_count(0)
                page.get_by_text('已加入', exact=False).first.wait_for()
                board = next(b for b in page.request.get(base + '/api/boards').json()['boards'] if b['name'] == '练习工具测试')
                check('展示板工具将当前稳定身份加入目标板', uid in board.get('uids', []))
                page.locator('[data-action="instant.settings"]').click()
                page.select_option('#instant-category', '滚动回归')
                page.locator('.inst-bar [data-action="instant.load"]').click()
                page.locator('[data-qv-host] img').wait_for()
                page.wait_for_function("[...document.querySelectorAll('[data-qv-host] img')].every(i => i.complete && i.naturalWidth > 0)")
                check('合成题图与长题真实加载', len(page.locator('[data-qv-host] .q-md').first.inner_text()) > 1000)
                for width in (1440, 390):
                    page.set_viewport_size({'width': width, 'height': 900 if width > 760 else 844})
                    page.locator('[data-qv-host]').hover()
                    page.mouse.wheel(0, 10000)
                    page.wait_for_timeout(200)
                    geometry = page.evaluate('''() => ({ end: document.querySelector('[data-qv-host]').getBoundingClientRect().bottom,
                      action: document.querySelector('.inst-actions').getBoundingClientRect().top,
                      bottom: document.querySelector('.inst-actions').getBoundingClientRect().bottom,
                      overflow: document.documentElement.scrollWidth > innerWidth + 1 })''')
                    check(f'{width}px长题末尾不被吸附操作遮挡', geometry['end'] <= geometry['action'] + 1 and geometry['bottom'] <= (900 if width > 760 else 844) + 1 and not geometry['overflow'], geometry)
                    page.screenshot(path=str(evidence / f'long-{width}.png'))
                page.set_viewport_size({'width': 1440, 'height': 900})
                page.locator('[data-action="instant.layoutMenu"]').click()
                page.evaluate("window.__omrs.router.go('dashboard')")
                expect(page.locator('.ui-menu.is-floating')).to_have_count(0)
                layer_count = page.evaluate('''async () => { const main = document.querySelector('script[type="module"][src*="/app/main.js"]').src;
                  return (await import(new URL('core/keys.js', main))).keyLayerCount(); }''')
                check('离页清理菜单及独占快捷键层', layer_count == 0)
                page.evaluate("window.__omrs.router.go('instant')")
                page.locator('[data-action="instant.layoutMenu"]').click()
                page.get_by_role('menuitem', name='左右对照', exact=False).click()
                page.reload(wait_until='networkidle')
                page.locator('[data-action="instant.layoutMenu"]').click()
                check('排版偏好刷新保留', page.get_by_role('menuitem', name='左右对照', exact=False).inner_text().startswith('左右对照') and page.get_by_role('menuitem', name='左右对照', exact=False).locator('use').get_attribute('href') == '#ic-check')
                page.keyboard.press('Escape')
                ctx.close()
                if not os.environ.get('OMRS_TEST_CDP_URL'):
                    browser.close()
                check('所有场景脚本错误为0', not errors, errors)
        finally:
            proc.terminate()
            proc.wait(timeout=10)
            (evidence / 'checks.json').write_text(json.dumps(checks, ensure_ascii=False, indent=2))
    print(f'工作台浏览器 {len(checks)} 项通过；证据：{evidence}', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
