"""端到端测试复用真实导航；不注入页面业务状态。"""
import time


def open_drafts(page):
    # 审核中心在一级「录入」下：先点一级入口，再点顶栏二级标签；窄屏走底栏「更多」面板
    primary = page.locator('.sidebar-nav .nav-primary[data-group="capture"]')
    primary.wait_for(state='attached')
    if primary.is_visible():
        primary.click()
        page.locator('.subnav .tab[data-tab="ai-review"]').click()
    else:
        page.locator('.bottom-nav [data-action="app.more"]').click()
        page.locator('.more-sheet [data-go="ai-review"]').click()
    page.locator('#panel-ai-review.active').wait_for(state='visible')
    kind = page.locator('[data-change="ai-review.type"]')
    kind.wait_for(state='attached')
    back = page.locator('[data-action="ai-review.back"]')
    if not kind.is_visible() and back.is_visible():
        back.click()
    kind.select_option('draft')


def select_review_item(page, item_id):
    """通过可见队列或顶部选择器切题，保留实际未保存保护交互。"""
    page.locator('dialog[open]').wait_for(state='detached')
    row = page.locator(f'.arv-row[data-arg="{item_id}"]')
    row.wait_for(state='attached')
    selector = page.locator('#arv-entry-select')
    if selector.is_visible() and selector.locator(f'option[value="{item_id}"]').count():
        selector.select_option(item_id)
        return
    if not row.is_visible():
        back = page.locator('[data-action="ai-review.back"]')
        if back.is_visible():
            back.click()
        else:
            page.locator('[data-action="ai-review.toggleQueue"]').click()
    row.click()


def ensure_assistant_rail(page, selector):
    from playwright.sync_api import TimeoutError as BrowserTimeout
    page.wait_for_selector(selector, state='attached')
    deadline = time.monotonic() + 5
    while True:
        if page.locator('#panel-assistant .ast').get_attribute('data-rail') != 'open':
            page.locator('[data-action="assistant.toggleRail"]').click()
        try:
            page.wait_for_selector(selector, state='visible', timeout=300)
            return
        except BrowserTimeout:
            if time.monotonic() >= deadline:
                raise
