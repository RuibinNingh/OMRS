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
    review_filter(page, 'type', 'draft')


def review_menu(page, name):
    """审核中心「更多操作」菜单：筛选、刷新、清理过期草稿。"""
    page.locator('[data-action="ai-review.draftQueueMenu"]').click()
    page.get_by_role('menuitem', name=name, exact=True).click()


def review_filter(page, key, value):
    control = page.locator(f'[data-change="ai-review.{key}"]')
    if not control.count():
        review_menu(page, '筛选')
    control.select_option(value)


def refresh_review(page):
    review_menu(page, '刷新')


def select_review_item(page, item_id):
    """待审核从右上角弹层切题，操作记录从列表切题；保留实际未保存保护交互。"""
    page.locator('dialog[open]').wait_for(state='detached')
    row = page.locator(f'.arv-row[data-arg="{item_id}"]')
    row.wait_for(state='attached')
    if not row.is_visible():
        back = page.locator('[data-action="ai-review.back"]')
        if back.is_visible():
            back.click()
        else:
            page.locator('[data-action="ai-review.toggleQueue"]').click()
    row.click()


def edit_draft(page, item_id='', root=None):
    """新题默认只读对照；从「改一下」进入编辑器。已在编辑器或只读记录时不操作。"""
    root = root or page
    root.locator(f'.drf-detail[data-draft-id="{item_id}"]' if item_id else '.drf-detail[data-draft-id]').wait_for()
    opener = root.locator('[data-action="ai-review.draftEditor"][data-arg="open"]')
    if opener.count():
        opener.click()
    root.locator('.drf-detail[data-workspace-mode]').wait_for()


def edit_operation(page):
    page.locator('.arv-operation-focus').wait_for()
    if not page.locator('.arv-changes').count():
        page.locator('.arv-operation-focus [data-action="ai-review.edit"]').click()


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
