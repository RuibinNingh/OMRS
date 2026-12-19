"""手机题图与旧预览升级回归；仅在调用方的临时Vault修改合成记录。"""
from omrs.zuoyebang import store
from zuoyebang_paper import select_candidate, selected, open_region, tool_menu


def verify_mobile(page, context, base, vault, output, check):
    saved = "() => JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace'))"
    open_region(page, 0)
    page.wait_for_function("() => document.querySelector('#zyb-rendered-image')?.naturalWidth===1080")
    select_candidate(page, 1)
    page.wait_for_function("() => {const s=JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace'));return s.selected===1 && s.render_id && !s.job}")
    identity = page.evaluate(saved)['render_id']
    record = store.read(vault, identity)
    check('新候选记录保存手机排版和高清倍率', record['layout'] == {'version': 'mobile-360-v2', 'css_width': 360, 'device_scale_factor': 3})
    page.set_viewport_size({'width': 390, 'height': 844})
    tabs = page.locator('[data-action="zuoyebang.zybMobileView"]')
    check('手机默认展示识别结果，页头只留「原卷 / 识别结果」与「更多」', page.locator('.zyb-workspace.is-mobile-review').count() == 1
          and page.locator('.zyb-source').is_hidden() and page.locator('.zyb-review').is_visible()
          and page.locator('.zyb-preview-card:visible').count() == 2 and page.locator('.zyb-preview-tabs').is_hidden()
          and tabs.all_inner_texts()[1] == '识别结果' and tabs.nth(1).get_attribute('aria-pressed') == 'true'
          and page.locator('.zyb-workspace-head h2').is_hidden() and page.locator('#zyb-toolbar button:visible').count() == 1
          and page.locator('.zyb-first-hint').is_hidden())
    bar = page.locator('#zyb-confirm').bounding_box()
    toggle = page.locator('.zyb-toggle').inner_text()
    buttons = page.locator('#zyb-confirm button:visible').count()
    check('手机录入条固定在底栏上方，只含当前题开关与加入录入', bar['y'] + bar['height'] <= 844 - 50
          and buttons == 2 and toggle in ('录入第 1 题', '本题已加入录入'))
    page.screenshot(path=str(output / 'mobile-review.png'))
    page.locator('[data-action="zuoyebang.zybMobileView"][data-arg="source"]').click()
    check('手机原卷视图隐藏识别结果，保留题框操作与录入条', page.locator('.zyb-workspace.is-mobile-source').count() == 1
          and page.locator('.zyb-source').is_visible() and page.locator('#zyb-preview').is_hidden() and page.locator('#zyb-confirm').is_visible()
          and page.locator('#zyb-paper-image').is_visible() and page.locator('#zyb-badges .zyb-badge').count() == 3)
    page.screenshot(path=str(output / 'mobile-source.png'))
    open_region(page, 1)
    page.locator('.zyb-workspace.is-mobile-review').wait_for()
    check('手机原卷点题框直接切到该题识别结果', page.locator('#zyb-candidates h3').inner_text().startswith('第 2 题'))
    tool_menu(page, 'more', '搜索与录入记录')
    page.locator('.ui-drawer .zyb-history').wait_for()
    check('手机「更多」打开记录抽屉', page.locator('.ui-drawer [data-action="zuoyebang.zybHistory"]').count() > 0)
    page.keyboard.press('Escape')
    page.wait_for_function("() => !document.querySelector('.ui-drawer[open]')")
    check('记录抽屉可用 Esc 关闭', True)
    page.locator('[data-action="zuoyebang.zybMobileView"][data-arg="source"]').click()
    open_region(page, 0)
    page.locator('.zyb-review').wait_for(state='visible')
    select_candidate(page, 1)
    page.wait_for_function("id => {const s=JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace'));return s.render_id===id && !s.job}", arg=identity)
    # 旧版手机版仍可读取并主动重新生成；PNG和原搜索正文保留原样。
    record['layout']['version'] = 'mobile-360-v1'
    store.save(vault, identity, record)
    page.reload(wait_until='networkidle')
    upgrade = page.get_by_role('button', name='重新生成手机版', exact=True)
    upgrade.wait_for()
    check('刷新后旧预览仍可读取并提供主动升级入口', page.evaluate(saved)['render_id'] == identity)
    for width in (320, 390):
        page.set_viewport_size({'width': width, 'height': 1000})
        upgrade.scroll_into_view_if_needed()
        check(f'{width}px旧预览升级入口无横向溢出', not page.evaluate('document.documentElement.scrollWidth > innerWidth + 1'))
        page.screenshot(path=str(output / f'legacy-mobile-entry-{width}.png'), full_page=True)
    page.set_viewport_size({'width': 1440, 'height': 1000})
    original_record = (store.location(vault, identity) / 'record.json').read_bytes()
    original_png = (store.location(vault, identity) / 'question.png').read_bytes()
    requests = []
    def track(request):
        if request.url.endswith('/api/zuoyebang/jobs') and request.method == 'POST':
            requests.append(request.post_data_json['type'])
    page.on('request', track)
    held = []
    def hold_once(route):
        if held:
            route.continue_()
            return
        held.append(True)
        response = route.fetch()
        payload = response.json()
        payload['job']['status'] = 'running'
        route.fulfill(response=response, json=payload)
        held.append('done')
    page.route('**/api/zuoyebang/job?*', hold_once)
    upgrade.click()
    page.wait_for_function("() => JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace')).job?.type==='render'")
    while len(held) < 2:
        page.wait_for_timeout(50)
    page.unroute('**/api/zuoyebang/job?*', hold_once)
    page.reload(wait_until='networkidle')
    page.wait_for_function("id => {const s=JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace'));return s.render_id && s.render_id!==id && !s.job}", arg=identity, timeout=60000)
    check('重新生成期间刷新仍恢复新版预览', selected(page) == '1')
    check('升级复用已有搜题正文且只启动一次渲染', requests == ['render'])
    current_id = page.evaluate(saved)['render_id']
    current = context.request.get(base + '/api/zuoyebang/record?id=' + current_id).json()['record']
    check('新版记录包含排版版本且不再提示升级', current['layout']['version'] == 'mobile-360-v2' and upgrade.count() == 0)
    check('旧预览记录和图片未被替换', (store.location(vault, identity) / 'record.json').read_bytes() == original_record and (store.location(vault, identity) / 'question.png').read_bytes() == original_png)
    for role in ('question', 'answer'):
        (output / f'mobile-{role}.png').write_bytes(context.request.get(base + current['images'][role]['url']).body())
    page.locator('#zyb-preview').screenshot(path=str(output / 'mobile-preview.png'))
    page.remove_listener('request', track)
