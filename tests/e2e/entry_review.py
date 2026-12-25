"""自动录入审核中心专项：原图截图对照、换候选替换未改动的节、保留人工改过的节；由 entry_jobs.py 调用。"""

from e2e_navigation import edit_draft, refresh_review


def _fields(draft):
    return {key: draft[key] for key in ('subject', 'category', 'difficulty', 'knowledge_points', 'labels', 'cause', 'note')}


def _blocks(draft):
    rows = []
    for block in draft['blocks']:
        row = {'id': block['id'], 'section': block['section'], 'kind': block['kind'], 'note': block.get('note') or ''}
        if block['kind'] == 'text':
            row['text'] = block['text']
        else:
            row.update(image_sha=block['image_sha'], box=block.get('box'), box_origin=block.get('box_origin'), ai_box=block.get('ai_box'))
        rows.append(row)
    return rows


def verify_review(page, context, base, draft, output, check, fail_render):
    identity = draft['id']
    page.evaluate(f"window.__omrs.router.go('ai-review?draft={identity}')")
    page.wait_for_selector('#panel-ai-review.active')
    page.locator('.arv-focus-item').wait_for(timeout=30000)
    page.wait_for_function("() => document.querySelector('.arv-pane:not(.is-result) img')?.naturalWidth > 0")
    check('默认画面左边是你拍的、右边是将录入，只有一张来源图', page.locator('.arv-pane').count() == 2
          and page.locator('.arv-pane').first.inner_text().startswith('你拍的') and page.locator('.arv-source').count() == 1)
    check('来源与候选入口使用日常说法', page.locator('.arv-focus-top').inner_text().startswith('作业帮录入')
          and page.locator('[data-action="ai-review.draftCandidates"]').is_visible())
    for width in (1440, 390):
        page.set_viewport_size({'width': width, 'height': 900})
        check(f'{width}px默认画面无横向溢出', not page.evaluate('document.documentElement.scrollWidth > innerWidth + 1'))
        page.screenshot(path=str(output / f'review-focus-{width}.png'))
    page.set_viewport_size({'width': 1440, 'height': 1000})
    edit_draft(page, identity)
    page.locator('.drf-entry').wait_for(timeout=30000)
    page.wait_for_function("() => document.querySelector('.drf-entry-crop img')?.naturalWidth > 0")
    check('审核中心并排显示原图截图', page.locator('.drf-entry-crop figcaption').inner_text() == '原图截图')
    check('来源标为自动录入', '来源：自动录入' in page.locator('.drf-eyebrow').inner_text())
    check('列出该题全部候选并标出当前', page.locator('.drf-entry-candidate').count() == 2
          and page.locator('.drf-entry-candidate.on').inner_text().startswith('结果 1 · 当前'))
    check('原图截图同时作为首张来源图', page.locator('.drf-canvas').count() == 1)
    page.screenshot(path=str(output / 'review-entry-1440.png'), full_page=True)

    # 人工改过题目块（经正式草稿更新接口），换候选时题目节应整节保留。
    current = context.request.get(base + '/api/drafts/item?id=' + identity).json()['draft']
    blocks = _blocks(current)
    blocks[0]['note'] = '人工核对过的题图'
    saved = context.request.post(base + '/api/drafts/update', data={'id': identity, 'revision': current['revision'],
                                                                     'fields': _fields(current), 'blocks': blocks})
    check('人工修改题目块成功', saved.ok)
    edited = saved.json()['draft']
    refresh_review(page)
    page.wait_for_function("rev => document.querySelector('.drf-detail-title h2')?.getAttribute('title') === '草稿版本 ' + rev", arg=edited['revision'], timeout=15000)
    fail_render.touch()
    page.locator('.drf-entry-candidate').nth(1).click()
    failure = page.locator('.drf-entry .drf-error')
    failure.wait_for(timeout=30000)
    check('换候选失败显示渲染原因并保留原草稿', '模拟渲染失败' in failure.inner_text()
          and page.locator('.drf-entry-candidate.on').inner_text().startswith('结果 1 · 当前'))
    failure.get_by_role('button', name='重试', exact=True).click()
    page.wait_for_function("() => document.querySelector('.drf-entry-candidate.on')?.textContent.trim().startsWith('结果 2')", timeout=60000)
    after = context.request.get(base + '/api/drafts/item?id=' + identity).json()['draft']
    question = [b for b in after['blocks'] if b['section'] == '题目']
    answer = [b for b in after['blocks'] if b['section'] == '答案']
    check('换候选后 revision 加 1，草稿记录新候选', after['revision'] == edited['revision'] + 1 and after['entry']['candidate_index'] == 1)
    check('人工改过的题目节保留', [b['note'] for b in question] == ['人工核对过的题图'] and question[0]['id'] == edited['blocks'][0]['id'])
    check('未改动的答案节换成新候选内容', answer and answer[0]['id'] != edited['blocks'][-1]['id'])
    page.wait_for_function("() => document.querySelector('.drf-entry')?.textContent.includes('题目有人工修改')", timeout=15000)
    check('页面提示人工修改的节已保留', True)
    for width in (1440, 390):
        page.set_viewport_size({'width': width, 'height': 900})
        check(f'{width}px审核中心自动录入面板无横向溢出', not page.evaluate('document.documentElement.scrollWidth > innerWidth + 1'))
        page.screenshot(path=str(output / f'review-entry-switched-{width}.png'), full_page=True)
    page.set_viewport_size({'width': 1440, 'height': 1000})

