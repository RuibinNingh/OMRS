"""真实浏览器验证掌握度、价值、计划与反馈；默认完整界面验收。"""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tests.browser_runtime import launch_chromium, open_app
from tests.mastery_value_fixture import DAY, FIXTURE_VERSION, instance, seed

VIEWPORTS = ((1440, 900), (1024, 900), (390, 844), (320, 720))


def read(base, path):
    with urlopen(base + path, timeout=20) as response:
        return json.load(response)


def settle(page):
    page.evaluate("""async () => {
      await document.fonts.ready;
      await Promise.all(document.getAnimations().filter(a => a.effect?.getTiming().iterations !== Infinity)
        .map(a => a.finished.catch(() => {})));
      await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
    }""")


def data_path(page, base, check, *, feedback=True):
    snapshot = read(base, '/api/stats')
    items = snapshot['items']
    weak = next(item for item in items if item['mastery'] == 0 and not item['suspended'])
    fresh = [item for item in items if item['mastery'] is None]
    check('新题与已练零掌握使用独立数值，记忆预测没有覆盖掌握度',
          len(fresh) == 2 and weak['recall'] != weak['mastery'] and snapshot['mastery_sample_count'] == 9)
    open_app(page, base, 'questions')
    page.locator('#qlb-sort').wait_for()
    page.wait_for_function("() => document.querySelectorAll('tr[data-q-row]').length > 0")
    check('题库默认掌握度升序，新题排在数值前',
          page.locator('tr[data-q-row]').first.get_attribute('data-q-row') in [item['uid'] for item in fresh])
    page.select_option('#qlb-sort', 'value-desc')
    page.wait_for_function("() => document.querySelector('.qlb-value-hint')")
    visible = page.locator('tr[data-q-row]').evaluate_all("rows => rows.map(row => row.dataset.qRow)")
    order = {'review': 0, 'new': 1, 'early': 2}
    expected = [item['uid'] for item in sorted((i for i in items if not i['suspended']),
        key=lambda item: (order[item['value_pool']], item['value_rank']))]
    check('价值排序使用池序和基础rank，不直接混比分数', visible == expected)
    row = page.locator(f'tr[data-q-row="{weak["uid"]}"]')
    check('零掌握在题库显示0%', '0%' in row.locator('[data-col=mastery]').inner_text())
    row.locator('[data-col=main]').click()
    page.locator('#modal .qv-chips').wait_for()
    text = page.locator('#modal .qv-chips').inner_text()
    check('详情以真实掌握度与价值为主，独立显示次要记忆预测',
          '掌握度 0%' in text and '价值' in text and '记忆预测' in text)
    page.keyboard.press('Escape')
    page.locator('#modal').wait_for(state='hidden')
    page.locator("[data-action='questions.quick'][data-arg='lowMastery']").click()
    actual = page.locator('tr[data-q-row]').evaluate_all("rows => rows.map(row => row.dataset.qRow)")
    wanted = {i['uid'] for i in items if not i['suspended'] and i['mastery'] is not None and i['mastery'] < .4}
    check('没掌握快捷入口严格小于40%，排除新题和40%边界', set(actual) == wanted)
    page.locator("[data-action='questions.quick'][data-arg='lowMastery']").click()
    page.select_option('#qlb-sort', 'value-desc')
    selected = page.locator('tr[data-q-row] [data-change="questions.select"]').first
    selected.check()
    page.locator("[data-action='questions.drawer']").first.click()
    page.evaluate("""() => {
      window.__masteryStorageWrite = Storage.prototype.setItem;
      Storage.prototype.setItem = function(key, value) {
        if (key === 'omrs-question-views') throw new Error('验收保存失败');
        return window.__masteryStorageWrite.call(this, key, value);
      };
    }""")
    try:
        page.locator("#qlb-drawer [data-action='questions.saveView']").click()
        page.locator('dialog[open] input.ui-input').fill('失败时保留选择')
        page.locator('dialog[open] [data-dialog-ok]').click()
        page.get_by_text('视图未能保存，本次筛选与选择已保留', exact=True).wait_for()
        check('偏好保存失败保留已选题与当前价值排序',
              selected.is_checked() and page.locator('#qlb-sort').input_value() == 'value-desc')
    finally:
        page.evaluate('() => { Storage.prototype.setItem = window.__masteryStorageWrite; }')
    page.locator("[data-action='questions.drawer'][data-arg='0']").first.click()
    page.locator("[data-action='questions.clearSelection']").click()

    open_app(page, base, 'schedule')
    page.locator('#today-status').wait_for()
    page.fill('#rec-target-count', '10')
    page.wait_for_function("() => document.querySelectorAll('#today-groups [data-card-key]').length === 10")
    current = read(base, '/api/recommend?count=10&due_count=0&prof_count=0')['today']
    check('十题夹具覆盖三科、全部五种展示类别', len(current['groups']) >= 3
          and all(current['plan']['composition'][kind] for kind in ('relearn', 'review', 'killed_review', 'new_fresh', 'early')))
    check('今日推荐显示真实掌握度及独立基础价值',
          '掌握度' in page.locator('#today-groups').inner_text() and '价值' in page.locator('#today-groups').inner_text())
    if not feedback:
        return
    with page.expect_response('**/api/confirm-schedule') as created:
        page.locator('#today-generate').click()
    payload = created.value.request.post_data_json['selected']
    check('纯展示排序没有改写生成计划身份、来源和原顺序',
          [(i['question_id'], i['source']) for i in payload] == [(i['question_id'], i['_source']) for i in current['items']])
    session = created.value.json()['session_id']
    page.wait_for_function("sid => document.querySelector('#sch-plan-detail')?.innerText.includes(sid)", arg=session)
    page.locator("[data-action='schedule.feedback']").click()
    page.locator('.fbw-q').first.wait_for()
    for question, correct, score in ((fresh[0], False, 2), (fresh[1], True, 9)):
        index = next(i for i, selected in enumerate(payload) if selected['question_id'] == question['question_id'])
        page.locator('.fbw-q').nth(index).click()
        page.locator(f"[data-action='feedback.verdict'][data-arg='{int(correct)}']").click()
        page.locator('[data-input="feedback.score"]').fill(str(score))
    with page.expect_response(lambda response: urlsplit(response.url).path == '/api/feedback') as submitted:
        page.locator("[data-action='feedback.submit']").click()
    page.locator('dialog[open] .fbw-result__row').first.wait_for()
    rows = submitted.value.json()['results']
    check('真实反馈回执带语义标记、首练null和独立作答结果',
          {r['new_mastery'] for r in rows} == {0, 1} and all(r['old_mastery'] is None and r['mastery_semantics'] == 'answer-v1' for r in rows))
    check('反馈界面展示新题到0%及100%的掌握度变化',
          '掌握度 新题 → 0%' in page.locator('dialog[open]').inner_text()
          and '掌握度 新题 → 100%' in page.locator('dialog[open]').inner_text())
    page.locator('dialog[open] [data-dialog-ok]').click()
    open_app(page, base, 'questions')
    page.select_option('#qlb-sort', 'mastery-asc')
    for question, value in ((fresh[0], '0%'), (fresh[1], '100%')):
        cell = page.locator(f'tr[data-q-row="{question["uid"]}"] [data-col=mastery]')
        check(f'回题库显示反馈后的{value}掌握度', value in cell.inner_text())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage', choices=('data', 'full'), default='full')
    parser.add_argument('--out')
    args = parser.parse_args()
    out = Path(args.out or tempfile.mkdtemp(prefix='omrs-mastery-value-ui-')).resolve()
    out.mkdir(parents=True, exist_ok=True)
    checks, metrics = [], []

    def check(name, ok):
        checks.append({'name': name, 'passed': bool(ok)})
        (out / 'checks.json').write_text(json.dumps(checks, ensure_ascii=False, indent=2))
        assert ok, name
        print('通过 ' + name, flush=True)

    from playwright.sync_api import sync_playwright
    with tempfile.TemporaryDirectory(prefix='omrs-mastery-ui-vault-') as work:
        fixture = Path(work) / 'fixture'
        seed(fixture)
        with sync_playwright() as playwright:
            browser = launch_chromium(playwright)
            try:
                cases = [('light', (1440, 900))] if args.stage == 'data' else [(theme, size) for theme in ('light', 'dark') for size in VIEWPORTS]
                for theme, (width, height) in cases:
                    key = f'{theme}-{width}x{height}'
                    vault = Path(work) / key
                    shutil.copytree(fixture, vault)
                    with instance(vault, out / key) as base:
                        context = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=1,
                                                      color_scheme=theme, reduced_motion='reduce')
                        context.add_init_script(f"localStorage.setItem('omrs-theme', {json.dumps(theme)});")
                        frozen = 1796083200000  # 上海2026-12-01上午
                        context.add_init_script(f"{{const D=Date,T={frozen};globalThis.Date=class extends D{{constructor(...a){{a.length?super(...a):super(T)}}static now(){{return T}}}};}}")
                        page = context.new_page()
                        errors = []
                        page.on('pageerror', lambda error: errors.append(str(error)))
                        try:
                            data_path(page, base, lambda name, ok: check(key + ' ' + name, ok))
                            settle(page)
                            check(key + ' 主路径脚本错误为零', not errors)
                            check(key + ' 主路径无横向溢出', page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'))
                            metrics.append({'viewport': [width, height], 'theme': theme, 'date': DAY.isoformat(),
                                            'fixture': FIXTURE_VERSION, 'errors': errors, 'base': base})
                            page.screenshot(path=str(out / f'data-{key}.png'), full_page=True)
                        finally:
                            context.close()
            finally:
                browser.close()
    (out / 'ui-metrics.json').write_text(json.dumps(metrics, ensure_ascii=False, indent=2))
    print(f'{len(checks)}项通过，证据：{out}', flush=True)


if __name__ == '__main__':
    main()
