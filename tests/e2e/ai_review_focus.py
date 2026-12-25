"""审核中心「一次一项」：自动打开、处理后推进、空状态自动出现新请求、其它页面提示。真实浏览器加临时 Vault。"""
import importlib.util
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
if sys.path and Path(sys.path[0]).resolve() == Path(__file__).resolve().parent:
    sys.path.pop(0)
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from browser_runtime import launch_chromium, open_app
from omrs import ai_review, drafts

spec = importlib.util.spec_from_file_location('review_mosaic', ROOT / 'tests/e2e/ai_review_mosaic.py')
seeded = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seeded)

ASKS = {'draft': '这道题录对了吗？', 'update': '要这样改答案吗？', 'suspend': '要停用这道题吗？', 'labels': '要这样整理标记吗？',
        'feedback': '这 3 道题的对错记对了吗？', 'session': '要用这 4 道题建复习计划吗？', 'reflection': '要记下这条错因吗？',
        'workflow': '要录入这道题，并记下错因、新建问题吗？'}
SHOWS = {'draft': 'CD 是斜边', 'update': '求函数', 'suspend': '汽车从静止开始', 'labels': '求参数的取值范围', 'feedback': '求椭圆的离心率',
         'session': '最小正周期', 'reflection': '忘记代回原式', 'workflow': '两边同时除以负数'}


def run(base, vault, ids, shots):
    from playwright.sync_api import sync_playwright
    checks, errors = [], []

    def check(name, passed):
        print(('PASS ' if passed else 'FAIL ') + name, flush=True)
        assert passed, name
        checks.append(name)

    def new_draft(name, text):
        return drafts.create_mcp_draft(vault, {'subject': '数学', 'category': '新到请求', 'blocks': [{'section': '题目', 'kind': 'text', 'text': text}]},
                                       {'conversation_id': 'mcp:focus', 'source_key_id': 'focus', 'source_request_id': name})

    with sync_playwright() as pw:
        browser = launch_chromium(pw)
        page = browser.new_page(viewport={'width': 1440, 'height': 900})
        page.set_default_timeout(10000)
        page.on('pageerror', lambda exc: errors.append(str(exc)))
        action = lambda name: page.locator(f'[data-action="ai-review.{name}"]')
        title = lambda: page.locator('.arv-focus-in > h2').inner_text()
        shown = lambda item_id: page.wait_for_function('id => location.hash.includes(id) && !!document.querySelector(".arv-focus-item")', arg=item_id)
        # 固定到达顺序，使新到的请求可以预测排位。
        open_app(page, base, 'ai-review')
        page.locator('.arv-focus-item').wait_for()
        check('进入页面直接看到第一项，不需要先选', title() == ASKS['draft'] and ids['draft'] in page.url and not page.locator('.arv-queue').is_visible())
        action('toggleQueue').click()
        check('展开后列出全部八项', page.locator('.arv-row:visible').count() == 8)
        page.mouse.click(700, 860)
        check('点外面收起', not page.locator('.arv-queue').is_visible())
        action('draftQueueMenu').click()
        page.wait_for_timeout(3000)
        check('后台刷新不会收起「更多操作」菜单', page.get_by_role('menuitem', name='筛选', exact=True).is_visible())
        page.keyboard.press('Escape')

        for key, ask in ASKS.items():
            page.goto('about:blank')
            open_app(page, base, f"ai-review?{'draft' if key == 'draft' else 'operation'}={ids[key]}")
            page.locator('.arv-focus-item').wait_for()
            page.wait_for_function('text => document.querySelector(".arv-focus-in")?.textContent.includes(text)', arg=SHOWS[key])
            body = page.locator('.arv-focus-in').inner_text()
            check(f'{key}：问话、题干与决定按钮齐全，没有内部字段名', title() == ask and page.locator('.arv-foot .ui-btn--primary').is_enabled()
                  and not any(word in body for word in ('question_id', 'expected_', 'content_md', 'undefined', 'null')))
            check(f'{key}：「改一下」只在能改时出现', page.locator('.arv-foot').get_by_text('改一下').count() == (0 if key in ('feedback', 'session', 'suspend') else 1))
        for width, height in ((320, 700), (390, 844), (1024, 768), (1440, 900)):
            page.set_viewport_size({'width': width, 'height': height})
            for key in ('draft', 'update', 'feedback', 'workflow'):
                page.goto('about:blank')
                open_app(page, base, f"ai-review?{'draft' if key == 'draft' else 'operation'}={ids[key]}")
                page.locator('.arv-focus-item').wait_for()
                fit = page.evaluate("""() => { const nav = document.querySelector('.bottom-nav')?.getBoundingClientRect();
                  const fab = document.querySelector('.bottom-nav__ai')?.getBoundingClientRect();
                  const rows = [...document.querySelectorAll('.arv-foot button')].map(el => el.getBoundingClientRect());
                  const bottom = nav?.height ? Math.min(nav.top, fab?.top || nav.top) : innerHeight;
                  return document.documentElement.scrollWidth <= innerWidth + 1 && rows.every(r => r.bottom <= bottom + 1 && r.right <= innerWidth && (innerWidth > 760 || r.height >= 44)); }""")
                check(f'{width}px {key}：无横向溢出，决定按钮可见且不被底栏遮住', fit)
                page.screenshot(path=str(shots / f'{key}-{width}.png'))
        page.set_viewport_size({'width': 1440, 'height': 900})

        # 正在看的内容不被新请求换掉。
        page.goto('about:blank')
        open_app(page, base, 'ai-review?operation=' + ids['suspend'])
        shown(ids['suspend'])
        late = new_draft('late', '后来的一道题。')
        page.wait_for_function('() => document.querySelector("[data-action=\\"ai-review.toggleQueue\\"]")?.textContent.includes("/ 9")')
        check('新请求到达时只增加总数，正在看的不变', title() == ASKS['suspend'] and ids['suspend'] in page.url)
        action('approve').dblclick()
        page.wait_for_function('id => !location.hash.includes(id) && !!document.querySelector(".arv-focus-item")', arg=ids['suspend'])
        check('同意后自动打开下一项，双击不会连带同意下一项', ai_review.detail(vault, ids['suspend'])['status'] == 'applied'
              and sum(row['status'] == 'applied' for row in (ai_review.detail(vault, ids[key]) for key in ASKS if key != 'draft')) == 1)

        for width in (1440, 390):
            page.set_viewport_size({'width': width, 'height': 900 if width == 1440 else 844})
            page.evaluate("() => import(new URL('ui/toast.js', document.querySelector('script[src*=\"/app/main.js\"]').src).href).then(m => m.toast('提示位置检查：' + innerWidth))")
            page.locator('.ui-toast').last.wait_for()
            page.wait_for_timeout(400)
            clear = page.evaluate("""() => { const foot = document.querySelector('.arv-foot, .drf-footer').getBoundingClientRect();
              return [...document.querySelectorAll('.ui-toast')].every(el => el.getBoundingClientRect().bottom <= foot.top + 1); }""")
            check(f'{width}px 操作提示不盖住决定按钮', clear)
        page.set_viewport_size({'width': 1440, 'height': 900})

        # 逐项拒绝或丢弃直到清空；联合录入被拒后，附带的草稿按后端规则单独留在队列，共 9 次。
        for _ in range(9):
            before = page.url
            page.locator('.arv-foot').get_by_role('button', name='不要', exact=True).click()
            page.locator('dialog[open] [data-dialog-ok]').click()
            page.wait_for_function('url => location.href !== url', arg=before)
            page.wait_for_function('() => document.querySelector(".arv-focus-item") || document.querySelector("#panel-ai-review").textContent.includes("都处理完了")')
        check('全部处理完显示空状态', '都处理完了' in page.locator('#panel-ai-review').inner_text() and ai_review.counts(vault)['pending'] == 0
              and drafts.get_draft(vault, late['id'])['status'] == 'discarded')
        page.screenshot(path=str(shots / 'empty.png'))
        arrived = new_draft('arrived', '空页面时到达的题。')
        shown(arrived['id'])
        check('页面空着时新请求自己出现', '空页面时到达的题' in page.locator('.arv-paper').inner_text())

        # 其它页面：已有待审只作基线，新来的才提示。
        page.goto('about:blank')
        open_app(page, base, 'dashboard')
        page.wait_for_timeout(1500)
        check('打开网页时已有的待审不弹提示', page.get_by_role('button', name='去看看').count() == 0)
        first = new_draft('notice-1', '求 $x+1=2$ 的解。')
        page.evaluate("() => window.dispatchEvent(new Event('focus'))")
        page.get_by_role('button', name='去看看').wait_for()
        check('其它页面收到一项时写明内容', '有一道题等你确认' in page.locator('.ui-toaster').inner_text())
        page.screenshot(path=str(shots / 'notice.png'))
        new_draft('notice-2', '第二道。')
        page.evaluate("() => window.dispatchEvent(new Event('focus'))")
        page.locator('.ui-toaster').get_by_text('有 2 项请求等你确认').wait_for()
        page.wait_for_timeout(500)
        check('多项合并成一张提示', page.get_by_role('button', name='去看看').count() == 1)
        page.get_by_role('button', name='去看看').click()
        page.locator('.arv-focus-item').wait_for()
        page.wait_for_timeout(500)
        check('点「去看看」直接看到请求，提示收起', '#/ai-review' in page.url and page.get_by_role('button', name='去看看').count() == 0)
        assert first
        check('全程没有脚本错误', not errors)
        browser.close()
    print(f'{len(checks)} / {len(checks)}，截图 {shots}', flush=True)


if __name__ == '__main__':
    out = Path(os.environ.get('OMRS_E2E_SHOTS') or tempfile.mkdtemp(prefix='omrs-review-focus-'))
    out.mkdir(parents=True, exist_ok=True)
    with seeded.isolated() as (vault, base, ids):
        run(base, vault, ids, out)
