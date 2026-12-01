"""真实浏览器验证掌握度、价值、计划与反馈；默认完整界面验收。"""
import argparse
import io
import json
import os
from pathlib import Path
import shutil
import sys
import subprocess
import tarfile
import tempfile
from urllib.parse import urlsplit
from urllib.request import urlopen
from unittest.mock import patch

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
      await Promise.all([...document.images].map(img=>img.decode?.().catch(()=>{})));
      await Promise.all(document.getAnimations().filter(a => a.effect?.getTiming().iterations !== Infinity)
        .map(a => a.finished.catch(() => {})));
      await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
    }""")


def capture_views(page, base, out, key, check, *, side='after', strict=True):
    """同一数据和同一帧测矩形，初始首屏含完整工具栏。"""
    shots = out / side
    shots.mkdir(parents=True, exist_ok=True)
    result = {'key': key, 'side': side, 'date': DAY.isoformat(), 'fixture': FIXTURE_VERSION}
    open_app(page, base, 'questions')
    page.locator("[data-action='questions.view'][data-arg='gallery']").click()
    cards = page.locator('.qlb-gcard')
    cards.first.wait_for()
    for at in range(0, cards.count(), 3):
        cards.nth(at).scroll_into_view_if_needed()
        # 预览进入视口后等待真实缓存挂载，图片与字体随后统一稳定。
        page.wait_for_function("uid => !!document.querySelector(`[data-q-row=\"${uid}\"] .qv`)",
                               arg=cards.nth(at).get_attribute('data-q-row'))
    settle(page)
    page.evaluate("""() => {
      window.scrollTo({top:0,left:0,behavior:'instant'});
      document.querySelectorAll('.content, .qlb-gallery, .qlb-table-wrap, .qlb-results').forEach(el => el.scrollTo({top:0,left:0,behavior:'instant'}));
    }""")
    page.wait_for_function('window.scrollY === 0')
    settle(page)
    gallery = page.evaluate("""() => {
      const rect = el => { const r=el.getBoundingClientRect();return {uid:el.dataset.qRow,x:r.x,y:r.y,right:r.right,bottom:r.bottom,width:r.width,height:r.height}; };
      const cards=[...document.querySelectorAll('.qlb-gcard')].map(rect);
      return { viewport:[innerWidth,innerHeight], cards, columns:getComputedStyle(document.querySelector('.qlb-gallery')).gridTemplateColumns.split(' ').length,
        scroll:window.scrollY, contentScroll:document.querySelector('.content')?.scrollTop||0,
        firstScreen:cards.filter(r=>r.y>=0&&r.bottom<=innerHeight&&r.x>=0&&r.right<=innerWidth).length,
        overflow:document.documentElement.scrollWidth>innerWidth+1 };
    }""")
    result['gallery'] = gallery
    (shots / f'{key}-metrics.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    page.screenshot(path=str(shots / f'questions-{key}.png'), full_page=True)
    if strict:
        check(key + ' 画廊无横向溢出', not gallery['overflow'])
        check(key + ' 图片题真实加载，没有缺图降级', page.locator('.qlb-gcard .md-img-missing').count() == 0
              and page.locator('.qlb-gcard img.md-img').evaluate_all('images=>images.length>0&&images.every(img=>img.complete&&img.naturalWidth>0)'))
        if gallery['viewport'][0] == 1440:
            by_row = {}
            for card in gallery['cards']:
                by_row.setdefault(round(card['y']), []).append(card['height'])
            check(key + ' 画廊默认四列且舒适卡片不超过220px', gallery['columns'] == 4 and all(c['height'] <= 220 for c in gallery['cards']))
            check(key + ' 同排卡片等高差不超过1px', all(max(heights)-min(heights) <= 1 for heights in by_row.values()))
        if gallery['viewport'][0] == 390:
            check(key + ' 画廊滚动为零且首屏前三卡完整', gallery['scroll'] == 0 and gallery['contentScroll'] == 0
                  and len(gallery['cards']) >= 3 and all(c['y'] >= 0 and c['bottom'] <= 844 for c in gallery['cards'][:3]))

    open_app(page, base, 'schedule')
    page.locator('#today-status').wait_for()
    page.fill('#rec-target-count', '10')
    page.wait_for_function("() => document.querySelectorAll('#today-groups [data-card-key]').length === 10")
    today_cards = page.locator('#today-groups [data-card-key]')
    for at in range(today_cards.count()):
        card = today_cards.nth(at)
        card.scroll_into_view_if_needed()
        if card.locator('[data-preview-kind=snippet]').count():
            page.wait_for_function("key => document.querySelector(`[data-card-key=\"${key}\"] [data-preview-kind=snippet]`)?.dataset.previewReady === 'true'",
                                   arg=card.get_attribute('data-card-key'))
        else:
            card.locator('.qv').first.wait_for(state='attached')
    page.evaluate("window.scrollTo({top:0,left:0,behavior:'instant'})")
    page.wait_for_function('window.scrollY === 0')
    settle(page)
    schedule = page.evaluate("""() => {
      const panel=document.querySelector('#today-panel'),r=panel.getBoundingClientRect();
      const buttons=[...document.querySelectorAll('#recommend-panel-v2 [data-action="schedule.todayGenerate"],#recommend-panel-v2 [data-action="schedule.confirm"]')];
      return {viewport:[innerWidth,innerHeight], panel:{x:r.x,y:r.y,width:r.width,height:r.height},
        uids:[...panel.querySelectorAll('[data-card-key]')].map(el=>el.dataset.cardKey),
        primary:buttons.filter(el=>el.classList.contains('ui-btn--primary')&&!el.disabled).length,
        overflow:document.documentElement.scrollWidth>innerWidth+1};
    }""")
    result['schedule'] = {**schedule, 'request': {'count': 10}}
    (shots / f'{key}-metrics.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    page.screenshot(path=str(shots / f'schedule-{key}.png'), full_page=True)
    if strict:
        check(key + ' 调度无横向溢出且有唯一可执行生成主操作', not schedule['overflow'] and schedule['primary'] == 1)
        limit = {1440: 1100, 390: 1700}.get(schedule['viewport'][0])
        if limit:
            check(key + f' 十题今日面板高度不超过{limit}px', schedule['panel']['height'] <= limit)

    open_app(page, base, 'dashboard')
    settle(page)
    result['dashboard'] = page.evaluate("""() => ({ viewport:[innerWidth,innerHeight],
      overflow:document.documentElement.scrollWidth>innerWidth+1,
      today:document.querySelector('.dsh-today')?.innerText, low:document.querySelector('[data-action="dashboard.lowMastery"]')?.innerText })""")
    if strict:
        check(key + ' 主页无横向溢出且低掌握可操作', not result['dashboard']['overflow']
              and page.locator('[data-action="dashboard.lowMastery"]').count() > 0)
    page.screenshot(path=str(shots / f'dashboard-{key}.png'), full_page=True)
    (shots / f'{key}-metrics.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    return result


def manual_interactions(page, base, check):
    open_app(page, base, 'schedule')
    page.locator('#today-status').wait_for()
    page.fill('#rec-target-count', '10')
    page.wait_for_function("() => document.querySelectorAll('#today-groups [data-card-key]').length === 10")
    first = page.locator('#today-groups [data-card-key]').first
    expand = first.locator('button[aria-expanded]').first
    expand.click()
    first.locator('[data-preview-kind=full] .qv').first.wait_for(state='attached')
    check('推荐行可展开题面', expand.get_attribute('aria-expanded') == 'true')
    expand.focus()
    page.keyboard.press('Enter')
    check('推荐行可用键盘收起', expand.get_attribute('aria-expanded') == 'false')
    expand.click()
    other = page.locator('#today-groups [data-card-key]').nth(1).locator('button[aria-expanded]').first
    other.click()
    check('一次只展开一道推荐题', expand.get_attribute('aria-expanded') == 'false' and other.get_attribute('aria-expanded') == 'true')
    other.click()
    manual = page.locator('#rec-manual-pick')
    check('手动挑题默认折叠，空选择没有底栏', manual.evaluate('el => !el.open') and page.locator('#rec-selection-bar-v2').count() == 0)
    manual.locator('summary').first.click()
    checkbox = page.locator('#rec-unified-list-v2 input[type=checkbox]').first
    checkbox.check()

    def primary_count():
        return page.locator('#recommend-panel-v2 .ui-btn--primary[data-action="schedule.todayGenerate"]:enabled,#recommend-panel-v2 .ui-btn--primary[data-action="schedule.confirm"]:enabled').count()

    check('勾选手动题只突出底栏生成且勾选可取消', checkbox.is_checked() and primary_count() == 1
          and page.locator('#rec-confirm').evaluate("el=>el.classList.contains('ui-btn--primary')"))
    checkbox.uncheck()
    check('取消选择恢复摘要主入口并移除底栏', primary_count() == 1 and page.locator('#rec-selection-bar-v2').count() == 0)
    checkbox.check()
    selected_key = checkbox.get_attribute('data-arg')
    page.fill('#rec-search-v2', '不存在的筛选合成文本')
    page.wait_for_function("() => document.querySelector('#rec-hidden-count')?.textContent.includes('隐藏')")
    manual.locator('summary').first.click()
    check('折叠后活动筛选仍可识别，隐藏已选保留', page.locator('#rec-filter-chips').is_visible()
          and '不存在的筛选合成文本' in page.locator('#rec-filter-chips').inner_text()
          and '1' in page.locator('#rec-selected-count-v2').inner_text())
    page.locator("[data-action='schedule.resetFilters']").first.click()
    page.wait_for_function("() => document.querySelectorAll('#today-groups [data-card-key]').length === 10")
    page.route('**/api/confirm-schedule', lambda route: route.fulfill(status=500, content_type='application/json', body='{"msg":"验收生成失败"}'))
    page.locator('#rec-confirm').click()
    page.wait_for_function("() => document.querySelector('#rec-status-v2')?.innerText.includes('失败')")
    check('生成失败保留手动选择并允许重试', page.locator('#rec-confirm').is_enabled()
          and '1' in page.locator('#rec-selected-count-v2').inner_text())
    page.unroute('**/api/confirm-schedule')
    page.locator("[data-action='schedule.clearSelection']").click()


def context_for(browser, theme, width, height):
    context = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=1,
                                  color_scheme=theme, reduced_motion='reduce')
    context.add_init_script(f"localStorage.setItem('omrs-theme', {json.dumps(theme)});")
    frozen = 1796083200000  # 上海2026-12-01上午
    context.add_init_script(f"{{const D=Date,T={frozen};globalThis.Date=class extends D{{constructor(...a){{a.length?super(...a):super(T)}}static now(){{return T}}}};}}")
    return context


def dashboard_edges(browser, fixture, work, out, check):
    from omrs.common import load_config, save_config
    from omrs.feedback import process_feedback
    from omrs.planner_repository import load_plan
    from omrs.sessions import list_sessions, get_session
    for scenario in ('over', 'zero'):
        vault = Path(work) / ('edge-' + scenario)
        shutil.copytree(fixture, vault)
        if scenario == 'over':
            with patch('omrs.feedback.business_today', return_value=DAY):
                for session in list_sessions(str(vault), status='active'):
                    detail = get_session(str(vault), session['session_id'])
                    process_feedback(str(vault), [{'question_id': item['question_id'], 'entry_id': item['entry_id'], 'sub_score': 8, 'is_correct': True}
                                                 for item in detail['items']], session['session_id'])
                plan = load_plan(str(vault), DAY)
                done = plan.state['capacity']['today_done']
                weak = next(item for item in plan.items if item['mastery'] == 0)
                process_feedback(str(vault), [{'question_id': weak['question_id'], 'sub_score': 2, 'is_correct': False} for _ in range(42-done)])
        else:
            config = load_config(str(vault))
            save_config(str(vault), {**config, 'tuning': {**config.get('tuning', {}), 'weekday_capacity': 0, 'weekend_capacity_default': 0}})
        with instance(vault, out / ('edge-' + scenario)) as base:
            for theme in ('light', 'dark'):
                context = context_for(browser, theme, 390, 844)
                page = context.new_page()
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                try:
                    open_app(page, base, 'dashboard')
                    page.locator('[data-today-completion]').wait_for()
                    settle(page)
                    text = page.locator('[data-today-completion]').inner_text()
                    bar = page.locator('[data-today-progress]')
                    if scenario == 'over':
                        check(theme + ' 实际42次反馈与建议10题显示超出32且进度填满',
                              '42' in text and '32' in text and '超出' in text
                              and bar.evaluate('el=>el.value===el.max'))
                    else:
                        check(theme + ' 实际容量零显示无需新增，进度不除零', '今天无需新增计划' in text
                              and bar.evaluate('el=>Number.isFinite(el.value)&&el.value===0'))
                    page.screenshot(path=str(out / 'after' / f'dashboard-{scenario}-{theme}-390x844.png'), full_page=True)
                    low = page.locator('[data-action="dashboard.lowMastery"]')
                    low.focus()
                    page.keyboard.press('Enter')
                    page.wait_for_function("() => document.querySelector('.content > .panel.active')?.id==='panel-questions' && document.querySelectorAll('tr[data-q-row]').length>0")
                    visible = page.locator('tr[data-q-row]').evaluate_all('rows=>rows.map(row=>row.dataset.qRow)')
                    expected = {i['uid'] for i in read(base, '/api/stats')['items'] if not i['suspended'] and i['mastery'] is not None and i['mastery'] < .4}
                    check(theme + ' 低掌握KPI可用键盘跳转且过滤严格', set(visible) == expected)
                    check(theme + ' 边界状态无溢出和脚本错误', not errors and page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                    if scenario == 'zero':
                        open_app(page, base, 'schedule')
                        page.locator('#today-status').wait_for()
                        check(theme + ' 零建议没有可执行生成主操作和底栏', page.locator('#today-generate').is_disabled()
                              and not page.locator('#today-generate').evaluate("el=>el.classList.contains('ui-btn--primary')")
                              and page.locator('#rec-selection-bar-v2').count() == 0)
                finally:
                    context.close()


def reference_screens(browser, fixture, work, out, ref):
    tree = out / 'reference-tree'
    tree.mkdir(exist_ok=True)
    archive = subprocess.check_output(['git', 'archive', '--format=tar', ref], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(archive)) as source:
        source.extractall(tree, filter='data')
    results = []
    for theme in ('light', 'dark'):
        for width, height in VIEWPORTS:
            key = f'{theme}-{width}x{height}'
            vault = Path(work) / ('before-' + key)
            shutil.copytree(fixture, vault)
            with instance(vault, out / ('before-' + key), tree=tree) as base:
                context = context_for(browser, theme, width, height)
                try:
                    results.append(capture_views(context.new_page(), base, out, key, lambda *args: None, side='before', strict=False))
                finally:
                    context.close()
    return results


def data_path(page, base, check, *, feedback=True):
    snapshot = read(base, '/api/stats')
    items = snapshot['items']
    weak = next(item for item in items if item['mastery'] == 0 and not item['suspended'])
    fresh = [item for item in items if item['mastery'] is None]
    check('新题与已练零掌握使用独立数值，记忆预测没有覆盖掌握度',
          len(fresh) == 2 and weak['recall'] != weak['mastery'] and snapshot['mastery_sample_count'] == 9)
    open_app(page, base, 'questions')
    page.locator('#qlb-sort').wait_for()
    page.locator("[data-action='questions.view'][data-arg='table']").click()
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
    held = []
    page.route('**/api/confirm-schedule', lambda route: held.append(route))
    with page.expect_request('**/api/confirm-schedule'):
        page.locator('#today-generate').dblclick()
    page.wait_for_function("() => document.querySelector('#today-generate')?.disabled")
    check('连续点击提交只发一次生成请求并立即禁用', len(held) == 1 and page.locator('#today-generate').is_disabled())
    with page.expect_response('**/api/confirm-schedule') as created:
        held[0].continue_()
    page.unroute('**/api/confirm-schedule')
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
    parser.add_argument('--reference-ref', help='用同一夹具从该提交补拍三页改前截图')
    parser.add_argument('--before-only', action='store_true', help='只补拍指定参照并保留夹具，供当前树复用')
    parser.add_argument('--fixture-vault', help='复用本测试已保存的合成夹具')
    args = parser.parse_args()
    out = Path(args.out or os.environ.get('OMRS_E2E_SHOTS') or tempfile.mkdtemp(prefix='omrs-mastery-value-ui-')).resolve()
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
        if args.fixture_vault:
            shutil.copytree(args.fixture_vault, fixture)
        else:
            seed(fixture)
        if args.before_only:
            if not args.reference_ref:
                parser.error('--before-only需要--reference-ref')
            shutil.copytree(fixture, out / 'fixture-snapshot')
        with sync_playwright() as playwright:
            browser = launch_chromium(playwright)
            try:
                if args.stage == 'full' and args.reference_ref:
                    metrics.extend(reference_screens(browser, fixture, work, out, args.reference_ref))
                if args.before_only:
                    print(f'同夹具改前截图完成：{out}', flush=True)
                    return
                cases = [('light', (1440, 900))] if args.stage == 'data' else [(theme, size) for theme in ('light', 'dark') for size in VIEWPORTS]
                for theme, (width, height) in cases:
                    key = f'{theme}-{width}x{height}'
                    vault = Path(work) / key
                    shutil.copytree(fixture, vault)
                    with instance(vault, out / key) as base:
                        context = context_for(browser, theme, width, height)
                        page = context.new_page()
                        errors = []
                        page.on('pageerror', lambda error: errors.append(str(error)))
                        try:
                            if args.stage == 'full':
                                geometry = capture_views(page, base, out, key, check)
                                metrics.append(geometry)
                                manual_interactions(page, base, lambda name, ok: check(key + ' ' + name, ok))
                            data_path(page, base, lambda name, ok: check(key + ' ' + name, ok))
                            settle(page)
                            check(key + ' 主路径脚本错误为零', not errors)
                            check(key + ' 主路径无横向溢出', page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'))
                            metrics.append({'viewport': [width, height], 'theme': theme, 'date': DAY.isoformat(),
                                            'fixture': FIXTURE_VERSION, 'errors': errors, 'base': base})
                            page.screenshot(path=str(out / f'data-{key}.png'), full_page=True)
                        finally:
                            context.close()
                if args.stage == 'full':
                    dashboard_edges(browser, fixture, work, out, check)
            finally:
                (out / 'ui-metrics.json').write_text(json.dumps(metrics, ensure_ascii=False, indent=2))
                browser.close()
    (out / 'ui-metrics.json').write_text(json.dumps(metrics, ensure_ascii=False, indent=2))
    print(f'{len(checks)}项通过，证据：{out}', flush=True)


if __name__ == '__main__':
    main()
