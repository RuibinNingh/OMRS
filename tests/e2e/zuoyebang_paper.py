"""独立整卷页面的真实题框、候选隔离、画框、刷新与按原图截取录入。"""
import io
import time
from PIL import Image
from omrs.zuoyebang.geometry import crop_bounds


def select_candidate(page, index):
    """点结果头的序号切换结果；只有一个结果时不显示切换，当前结果即为它。"""
    target = page.locator(f'[data-action="zuoyebang.zybSelect"][data-arg="{index}"]')
    if target.count():
        target.click()


def candidate_count(page):
    """当前位置的结果数：多个结果显示序号按钮，单个结果只在结果头标记 data-selected。"""
    count = page.locator('[data-action="zuoyebang.zybSelect"]').count()
    return count or page.locator('.zyb-result-head[data-selected]').count()


def selected(page):
    """结果头记录的当前预览结果下标。"""
    return page.locator('.zyb-result-head').get_attribute('data-selected')


def open_region(page, index):
    """点原卷上的题框切到该题。"""
    page.locator(f'#zyb-paper rect.crp-box[data-rid="{index}"]').click()


def more_menu(page, item):
    """识别结果头的「更多」菜单。"""
    page.locator('[data-action="zuoyebang.zybMore"]').click()
    page.get_by_role('menuitem', name=item).click()


def tool_menu(page, kind, item):
    """页头菜单：桌面「换图」(source)，手机「更多」(more)。"""
    page.locator(f'#zyb-toolbar [data-action="zuoyebang.zybTools"][data-arg="{kind}"]').click()
    page.get_by_role('menuitem', name=item).click()


def wait_entry(context, base, count, timeout=90):
    """等待已完成（done 或 failed）的录入项达到 count，返回已完成项。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        items = context.request.get(base + '/api/entry/items').json()['items']
        finished = [item for item in items if item['status'] in ('done', 'failed')]
        if len(finished) >= count and not [item for item in items if item['status'] in ('queued', 'running')]:
            return finished
        time.sleep(.3)
    raise AssertionError(f'录入项未在 {timeout} 秒内完成：{items}')


def verify_wide_preview(page, output, check):
    # 结果栏内容宽度≥590px（容器查询）时题目与答案并排，否则标签切换；1440px 桌面默认并排。
    for width in (1161, 1440, 1920, 2550):
        page.set_viewport_size({'width': width, 'height': 1000})
        cards = page.locator('.zyb-preview-card:visible')
        inner = page.locator('.zyb-review').evaluate('(el)=>{const s=getComputedStyle(el);return el.clientWidth-parseFloat(s.paddingLeft)-parseFloat(s.paddingRight)}')
        wide = inner >= 590
        check(f'{width}px预览按结果栏宽度切换单双栏', cards.count() == (2 if wide else 1) and page.locator('.zyb-preview-tabs').is_visible() == (not wide) and wide == (width >= 1440))
        if wide:
            left, right = [cards.nth(i).bounding_box() for i in range(2)]
            check(f'{width}px题目答案并排且页面无横溢', abs(left['y'] - right['y']) < 1 and left['x'] + left['width'] < right['x'] and not page.evaluate('document.documentElement.scrollWidth > innerWidth + 1'))
        check(f'{width}px页面只有加入录入入口，没有入库表单', page.locator('#zyb-confirm [data-action="zuoyebang.zybSubmit"]').count() == 1 and page.locator('[data-zyb-field]').count() == 0)
    question = page.locator('[data-preview-role=question] .zyb-viewport')
    answer = page.locator('[data-preview-role=answer] .zyb-viewport')
    before = question.evaluate('(el)=>el.scrollTop')
    answer.evaluate('(el)=>el.scrollTop=400')
    check('并排长图独立滚动，答案不带动题目', answer.evaluate('(el)=>el.scrollTop') > 0 and question.evaluate('(el)=>el.scrollTop') == before)
    answer.evaluate('(el)=>el.scrollTop=0')
    page.screenshot(path=str(output / 'wide-preview-2550.png'), full_page=True)
    page.set_viewport_size({'width': 1440, 'height': 1000})


def verify_paper(page, context, base, photo, output, check, cached_id):
    saved = "() => JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace'))"
    page.evaluate('''id => {
      const original = window.fetch;
      window.fetch = async (...args) => {
        const response = await original(...args);
        const url = new URL(args[0], location.href);
        if (url.pathname === '/api/zuoyebang/record' && url.searchParams.get('id') === id && !window.zybCachedRead) {
          window.zybCachedRead = true;
          await new Promise(resolve => window.zybResumeRead = resolve);
        }
        return response;
      };
    }''', cached_id)
    select_candidate(page, 0)
    page.wait_for_function('() => window.zybCachedRead')
    page.evaluate("window.__omrs.router.go('create')")
    page.wait_for_selector('#panel-create.active')
    page.evaluate("window.__omrs.router.go('zuoyebang')")
    page.wait_for_selector('#panel-zuoyebang.active')
    page.evaluate('() => window.zybResumeRead()')
    page.wait_for_function("id => JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace')).render_id===id && document.querySelector('#zyb-rendered-image')?.naturalWidth===1080", arg=cached_id)
    check('缓存预览读取中离页再回来可恢复且不锁死', page.evaluate(saved)['render_id'] == cached_id and page.get_by_role('button', name='下一题', exact=True).is_enabled())
    search_id = page.evaluate(saved)['search_id']
    raw = context.request.get(base + '/api/zuoyebang/image?id=' + search_id + '&role=source')
    check('刷新来源接口保留上传的原图字节和媒体类型', raw.body() == photo.read_bytes() and raw.headers['content-type'].startswith('image/webp'))
    check('原图展示三个返回题框', page.locator('#zyb-paper rect.crp-box').count() == 3)
    page.locator('#zyb-paper rect.crp-box[data-rid="1"]').click()
    page.wait_for_function("() => document.querySelector('#zyb-rendered-image')?.naturalWidth===1080")
    check('点击第二题框只显示该位置候选并自动选中', candidate_count(page) == 1 and selected(page) == '3')
    second_id = page.evaluate(saved)['render_id']
    open_region(page, 0)
    page.wait_for_function("() => document.querySelector('#zyb-rendered-image')?.naturalWidth===1080")
    open_region(page, 1)
    page.wait_for_function("id => JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace')).render_id===id", arg=second_id)
    check('逐题返回复用已生成的预览', page.evaluate(saved)['render_id'] == second_id)
    page.locator('#zyb-paper rect.crp-box[data-rid="2"]').click()
    check('无匹配题框可勾选按原图截取且不沿用上一题', page.locator('[data-action="zuoyebang.zybSelect"]').count() == 0 and page.locator('#zyb-rendered-image').count() == 0
          and page.locator('[data-change="zuoyebang.zybCheck"][data-arg="loc:2"]').is_enabled() and '按原图截取录入' in page.locator('#zyb-candidates').inner_text())
    page.get_by_role('button', name='显示题框', exact=True).click()
    check('隐藏题框同时隐藏序号，保留原图与当前题号', page.locator('#zyb-paper rect.crp-box').count() == 0 and page.locator('#zyb-paper-image').is_visible()
          and page.locator('#zyb-badges .zyb-badge').count() == 0 and page.locator('#zyb-candidates h3').inner_text().startswith('第 3 题'))
    page.get_by_role('button', name='显示题框', exact=True).click()
    badge = page.locator('#zyb-badges .zyb-badge').nth(1).bounding_box()
    frame = page.locator('#zyb-paper rect.crp-box[data-rid="1"]').bounding_box()
    check('序号勾选框贴在对应题框左上角且元素无行内样式', abs(badge['x'] + badge['width'] * .35 - frame['x']) < 3 and abs(badge['y'] + badge['height'] * .35 - frame['y']) < 3
          and page.locator('#zyb-badges [style]').count() == 0)
    page.get_by_role('button', name='调整题框', exact=True).click()
    box = page.locator('#zyb-paper rect.crp-box[data-rid="2"]').bounding_box()
    page.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
    page.mouse.down(); page.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2 - 12, steps=4); page.mouse.up()
    moved = page.evaluate(saved)['boxes']['2']
    check('拖动题框更新原图坐标', moved['y'] < 165 and abs(moved['height'] - 70) < .01)
    handle = page.locator('#zyb-paper [data-rid="2"][data-h="se"]').bounding_box()
    hx, hy = handle['x'] + handle['width'] / 2, handle['y'] + handle['height'] / 2
    page.mouse.move(hx, hy); page.mouse.down(); page.mouse.move(hx - 20, hy - 8, steps=4); page.mouse.up()
    bounds = page.evaluate(saved)['boxes']['2']
    check('控制点缩放题框保留正尺寸且小于原范围', 0 < bounds['width'] < moved['width'] and 0 < bounds['height'] < moved['height'])
    page.get_by_role('button', name='完成调整', exact=True).click()
    page.reload(); page.wait_for_selector('#panel-zuoyebang.active')
    page.wait_for_function("() => document.querySelector('#zyb-paper-image')?.naturalWidth===420")
    check('刷新恢复原图、当前题号与人工调整坐标', page.evaluate(saved)['boxes']['2'] == bounds and page.locator('#zyb-candidates h3').inner_text().startswith('第 3 题'))
    page.get_by_role('button', name='画框', exact=True).click()
    paper = page.locator('#zyb-paper').bounding_box()
    start_x, start_y = paper['x'] + paper['width'] * .55, paper['y'] + paper['height'] * .2
    page.mouse.move(start_x, start_y); page.mouse.down(); page.mouse.move(start_x + 60, start_y + 40, steps=5); page.mouse.up()
    drawn = page.evaluate(saved)['drawn']
    check('画框新增一个框并自动勾选', len(drawn) == 1 and page.evaluate(saved)['picked'].get('box:' + drawn[0]['id']) is True
          and page.locator('#zyb-paper rect.crp-box.is-drawn').count() == 1)
    check('在自动题框上拖动是画新框，不移动原题框', '0' not in page.evaluate(saved)['boxes'] and page.locator('#zyb-paper .crp-passive').count() == 3)
    page.get_by_role('button', name='完成画框', exact=True).click()
    page.locator('[data-change="zuoyebang.zybCheck"][data-arg="loc:2"]').check()
    with page.expect_request('**/api/entry/submit') as submitted:
        page.get_by_role('button', name='加入录入（2）', exact=True).click()
    sent = submitted.value.post_data_json['items']
    check('提交按调整后的题框截取未匹配题，并提交画框', sent[0] == {'location': 2, 'bounds': {k: round(bounds[k], 2) for k in bounds}} and sent[1]['drawn'] is True)
    items = [item for item in wait_entry(context, base, 4) if item['kind'] == 'crop']
    check('两项按原图截取并完成', len(items) == 2 and all(item['status'] == 'done' for item in items))
    crop_item = next(item for item in items if item['location'] == 2)
    draft = context.request.get(base + '/api/drafts/item?id=' + crop_item['draft_id']).json()['draft']
    cropped = context.request.get(base + '/api/drafts/image?sha=' + draft['source_images'][0]['sha256']).body()
    with Image.open(io.BytesIO(cropped)) as actual, Image.open(photo) as original:
        expected = original.crop(crop_bounds(sent[0]['bounds'], original.width, original.height)).convert('RGB')
        check('截图按调整后的原始像素裁切，草稿标待补答案', actual.convert('RGB').tobytes() == expected.tobytes()
              and draft['note'].startswith('待补答案') and [b['section'] for b in draft['blocks']] == ['题目'])
    page.wait_for_function("() => document.querySelector('#zyb-queue').textContent.includes('已加入录入 4 道')")
    page.locator('#zyb-account').scroll_into_view_if_needed()
    page.screenshot(path=str(output / 'paper-entry-submitted.png'), full_page=True)
