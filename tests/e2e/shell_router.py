"""P1 主路径 E2E：hash 路由、刷新停留、前进后退、旧 onclick、外壳（两级导航、折叠、手机底栏与面板）、静态资源 304；
DP4：顶栏只留「录入题目」，「重新扫描」在仪表盘 / 题库 / 目录三页。

    python3 tests/e2e/shell_router.py         # 全部通过退出码 0；没有 playwright 退出码 2

自己生成 fixture Vault（tests/fixtures/make_vault.py），在临时端口起隔离实例，不碰真实数据。
"""
import base64
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from omrs import security
from omrs.common import save_config
sys.path.insert(0, os.path.join(ROOT, "tests"))
from browser_runtime import open_app
_spec = importlib.util.spec_from_file_location("visual_run", os.path.join(ROOT, "tests", "visual", "run.py"))
visual = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(visual)


def launch_browser(p):
    """设了 OMRS_TEST_CDP_URL 时连接已开着的 Chromium（本机直接启动会崩溃的环境用），否则自行启动。"""
    url = os.environ.get("OMRS_TEST_CDP_URL")
    return p.chromium.connect_over_cdp(url) if url else p.chromium.launch()

PAGES = {"dashboard": ("仪表盘", False), "data": ("数据复盘", False), "questions": ("题目库", True),
         "board": ("展示板", True), "catalog": ("目录", False), "schedule": ("复习调度", False),
         "instant": ("即时练习", True), "feedback": ("反馈录入", True), "create": ("录入题目", False),
         "ai-review": ("审核中心", True), "history": ("历史记录", False), "reports": ("报告", False), "settings": ("设置", False)}
STATE = """() => ({ hash: location.hash, title: document.getElementById('topbar-title').textContent,
  docTitle: document.title, panel: document.querySelector('.content > .panel.active')?.id,
  current: document.querySelector('.subnav .tab[aria-current="page"]')?.dataset.tab,
  group: document.querySelector('.nav-primary[aria-current]')?.dataset.group,
  workbench: document.querySelector('.content').classList.contains('is-workbench') })"""


def settle(page, expression, timeout=3000):
    """等到页面里的条件成立（过渡结束、地址改回等）；超时返回 False，由调用方记为失败而不是直接抛错。"""
    try:
        page.wait_for_function(expression, timeout=timeout)
        return True
    except Exception:  # playwright 的 TimeoutError
        return False


def run_checks(page, base, vault, results):
    def check(name, ok, detail=""):
        results.append((name, bool(ok), detail))

    ev = page.evaluate
    open_app(page, base)
    st = ev(STATE)
    check("首次打开落到 #/dashboard", st["hash"] == "#/dashboard" and st["panel"] == "panel-dashboard", str(st))
    check("文档标题、二级标签与一级入口 aria-current", st["docTitle"] == "仪表盘 · OMRS" and st["current"] == "dashboard" and st["group"] == "today")
    check("没有待审操作时「录入」一级入口角标隐藏", ev("document.getElementById('nav-review-count').hidden && getComputedStyle(document.getElementById('nav-review-count')).display === 'none'"))
    check("没有待审操作时「审核中心」页签角标隐藏", ev("document.getElementById('tab-review-count').hidden && getComputedStyle(document.getElementById('tab-review-count')).display === 'none'"))
    primary = ev("[...document.querySelectorAll('.sidebar-nav .nav-primary')].map(a => [a.dataset.group, a.querySelector('.nav-label').textContent])")
    groups = page.locator('.subnav-group').evaluate_all("els => els.map(group => ({title: group.dataset.label, pages: [...group.querySelectorAll('[data-tab]')].map(link => link.dataset.tab)}))")
    check("侧栏收为 5 个一级入口，二级页面按组放在顶栏", primary == [["today", "今天"], ["capture", "录入"], ["library", "题库"], ["review", "回顾"], ["settings", "设置"]] and groups == [
        {"title": "今天", "pages": ["dashboard", "schedule", "instant", "feedback"]},
        {"title": "录入", "pages": ["create", "zuoyebang", "ai-review"]},
        {"title": "题库", "pages": ["questions", "problems", "board", "catalog"]},
        {"title": "回顾", "pages": ["data", "reports", "history"]},
        {"title": "设置", "pages": ["settings"]},
    ], f"{primary} {groups}")
    check("顶栏只显示当前分组的二级标签，h1 留给读屏", ev("[...document.querySelectorAll('.subnav .tab')].filter(t => t.offsetParent).map(t => t.dataset.tab).join()") == "dashboard,schedule,instant,feedback"
          and ev("document.querySelector('.topbar').hasAttribute('data-subnav')"))
    check("桌面录入有顶栏按钮，搜索框常驻", page.locator('.topbar-action[data-tab="create"]').is_visible() and page.locator('.topbar-search').is_visible())
    check("init() 由 main.js 调用，reloadData 同步到 store", ev("!!window.__omrs && !!window.__omrs.store.get().data")
          and ev("!!document.querySelector('#panel-dashboard [data-dash-ready]')"))
    bad = []
    for pid, (title, workbench) in PAGES.items():
        open_app(page, base, pid)
        st = ev(STATE)
        if not (st["panel"] == f"panel-{pid}" and st["title"] == title and st["current"] == pid and st["workbench"] == workbench):
            bad.append(f"{pid}:{st}")
    check("13 个页面都能按地址直接进入（刷新停留）", not bad, "; ".join(bad[:2]))
    open_app(page, base)
    # 上面逐页打开只改 hash，一级入口已记住各组上次停留的页面；刷新清空记忆，从分组首页开始
    page.reload(wait_until="networkidle")
    page.wait_for_function("!!window.__omrs && window.__omrs.router.current() === 'dashboard'")
    page.click('a.nav-primary[data-group="library"]')
    check("点一级入口同步切到分组首页", ev(STATE)["panel"] == "panel-questions" and ev("location.hash") == "#/questions" and ev(STATE)["group"] == "library")
    page.click('a.tab[data-tab="board"]')
    page.go_back()
    page.wait_for_function("location.hash === '#/questions'")
    back1 = ev(STATE)["panel"]
    page.go_back()
    page.wait_for_function("location.hash === '#/dashboard'")
    back2 = ev(STATE)["panel"]
    page.go_forward()
    page.wait_for_function("location.hash === '#/questions'")
    check("浏览器后退 / 前进", back1 == "panel-questions" and back2 == "panel-dashboard" and ev(STATE)["panel"] == "panel-questions")
    ev("() => { window.__omrs.router.go('board'); window.__guardDispose = window.__omrs.router.setLeaveGuard(() => new Promise(resolve => { window.__guardResolve = resolve; })); }")
    ev("window.history.back()")
    page.wait_for_function("typeof window.__guardResolve === 'function'")
    waiting = ev(STATE)
    ev("window.__guardResolve(false)")
    settle(page, "location.hash === '#/board' && history.state?.omrsRouteIndex >= 0")
    page.wait_for_timeout(100)
    check("异步离页守卫取消后退时保留页面与地址", waiting["panel"] == "panel-board" and ev(STATE)["hash"] == "#/board")
    ev("window.__guardResolve = null; window.history.back()")
    page.wait_for_function("typeof window.__guardResolve === 'function'")
    ev("window.__guardResolve(true)")
    settle(page, "location.hash === '#/questions' && document.querySelector('.content > .panel.active')?.id === 'panel-questions'")
    check("取消后再次允许后退仍到原上一页", ev(STATE)["panel"] == "panel-questions" and ev(STATE)["hash"] == "#/questions")
    ev("window.__guardDispose(); delete window.__guardDispose; delete window.__guardResolve")
    page.reload(wait_until="networkidle")
    check("刷新后停在原页", ev(STATE)["panel"] == "panel-questions")
    ev("window.__omrs.router.go('history')")
    check("旧 window.__omrs.router.go() 仍可用并写地址", ev(STATE)["panel"] == "panel-history" and ev("location.hash") == "#/history")
    page.click('a.nav-primary[data-group="library"]')
    check("一级入口回到分组里上次停留的页面", ev(STATE)["panel"] == "panel-questions"
          and ev("document.querySelector('a.nav-primary[data-group=\"library\"]').getAttribute('href')") == "#/questions")
    page.click('a.nav-primary[data-group="today"]')
    page.click("#panel-dashboard [data-action=\"dashboard.go\"][data-arg=\"history\"]")
    check("仪表盘「完整时间线」按钮（data-action）切到历史记录", ev(STATE)["panel"] == "panel-history")
    page.goto(f"{base}/#/nope", wait_until="networkidle")
    check("未知地址回到仪表盘", ev(STATE)["panel"] == "panel-dashboard" and ev("location.hash") == "#/dashboard")
    ev("window.__omrs.router.go('board')")
    ev("location.hash = '#'")
    settle(page, "location.hash === '#/board'")
    check("非路由 hash 不切页并恢复地址", ev(STATE)["panel"] == "panel-board" and ev("location.hash") == "#/board")
    # 展示板使用独立窄导航；侧栏折叠控件在普通页面验证。
    ev("window.__omrs.router.go('questions')")
    width = "Math.round(document.querySelector('.sidebar').getBoundingClientRect().width)"
    page.click(".sidebar-collapse")
    settle(page, f"{width} === 58")
    collapsed = ev("[document.documentElement.dataset.sidebar, Math.round(document.querySelector('.sidebar').getBoundingClientRect().width), document.querySelector('.nav-primary[data-group=\"library\"]').dataset.tooltip]")
    check("图标栏隐藏入口文字", settle(page, "[...document.querySelectorAll('.nav-label')].every(l => getComputedStyle(l).opacity === '0')"))
    page.click(".sidebar-collapse")
    settle(page, f"{width} === 232")
    expanded = ev("[Math.round(document.querySelector('.sidebar').getBoundingClientRect().width), document.querySelector('.nav-primary[data-group=\"library\"]').hasAttribute('data-tooltip')]")
    check("侧栏折叠为 58px 图标栏并挂提示，展开恢复", collapsed == ["collapsed", 58, "题库"] and expanded == [232, False], f"{collapsed} / {expanded}")
    # DP4：顶栏只剩「录入题目」；三页工具栏各有一个「重新扫描」，点击走 /api/scan，期间按钮置忙
    ev("window.__omrs.router.go('dashboard')")
    top = ev("[...document.querySelectorAll('.topbar-actions .topbar-action')].map(b => b.textContent.trim())")
    where = {}
    for pid in ("dashboard", "questions", "catalog"):
        ev(f"window.__omrs.router.go('{pid}')")
        where[pid] = ev(f"[...document.querySelectorAll('#panel-{pid} [data-action=\"app.scan\"]')].filter(b => b.offsetParent).map(b => Math.round(b.getBoundingClientRect().height))")
    check("DP4：顶栏只剩「录入题目」，三页各有一个可见的「重新扫描」", top == ["录入题目"] and all(len(v) == 1 for v in where.values()), f"{top} {where}")
    page.click('.topbar-action[data-tab="create"]')
    check("顶栏录入跳转并标明当前页", ev("location.hash === '#/create'")
          and page.locator('.topbar-action[data-tab="create"]').get_attribute('aria-current') == 'page')
    ev("window.__omrs.router.go('catalog')")
    with page.expect_response(lambda r: r.url.endswith("/api/scan") and r.request.method == "POST") as scan:
        page.click('#panel-catalog [data-action="app.scan"]')
        busy = ev("document.querySelector('#panel-catalog [data-action=\"app.scan\"]').getAttribute('aria-busy')")
    done = settle(page, "!document.querySelector('[data-action=\"app.scan\"][aria-busy]') && [...document.querySelectorAll('.ui-toast')].some(t => t.textContent.includes('扫描完成'))", 8000)
    check("DP4：点「重新扫描」调用 /api/scan、期间置忙、完成后提示", scan.value.status == 200 and busy == "true" and done, f"busy={busy} done={done}")
    # PIN 专项仍走真实入口，先滚到入口操作区再填写。
    security.set_pin(vault, "2468")
    page.goto(f"{base}/", wait_until="networkidle")
    page.locator("#entry-form:not([hidden])").wait_for()
    page.keyboard.press("End")
    page.locator("#pin").fill("2468")
    page.locator("#submit").click()
    page.wait_for_function("location.search.includes('omrs_reload') && !!window.__omrs", timeout=15000)
    pin_state = ev("({ url: location.href, panel: document.querySelector('.content > .panel.active')?.id, text: document.body.innerText })")
    check("配置 PIN 后点击解锁仍进入仪表盘", "omrs_reload=" in pin_state["url"] and
          pin_state["panel"] == "panel-dashboard" and "仪表盘" in pin_state["text"], str(pin_state))
    security.disable_pin(vault)


def run_mobile(browser, base, results):
    context = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    open_app(page, base, "questions")
    tabs = page.evaluate("[...document.querySelectorAll('.subnav .tab')].filter(t => t.offsetParent).map(t => [t.textContent, t.classList.contains('active')])")
    buttons = page.evaluate("[...document.querySelectorAll('.topbar-action')].map(b => [Math.round(b.getBoundingClientRect().width), Math.round(b.getBoundingClientRect().height)])")
    results.append(("手机：顶栏显示当前分组的二级标签，当前页高亮", tabs[:1] == [["题目库", True]] and len(tabs) == 4, str(tabs)))
    results.append(("手机：顶栏只有一个 40×40 图标按钮（录入题目）", buttons == [[40, 40]], str(buttons)))
    shell = page.evaluate("""() => ({ sidebar: getComputedStyle(document.querySelector('.sidebar')).display, hamburger: getComputedStyle(document.querySelector('.topbar-hamburger')).display,
      bottom: [...document.querySelectorAll('.bottom-nav > *')].filter(e => e.offsetParent).map(e => e.textContent.trim()),
      search: document.querySelector('.bottom-nav [data-bottom="search"]').classList.contains('active'),
      overflow: document.documentElement.scrollWidth > innerWidth + 1 })""")
    results.append(("手机：侧栏与汉堡键收起，底栏今天 / 搜题 / 拍照 / 更多（助手未启用不显示 AI），题库高亮「搜题」",
                    shell["sidebar"] == "none" and shell["hamburger"] == "none" and shell["bottom"] == ["今天", "搜题", "拍照", "更多"]
                    and shell["search"] and not shell["overflow"], str(shell)))
    page.tap('.bottom-nav [data-action="app.more"]')
    page.wait_for_selector('.more-sheet [data-go="schedule"]')
    page.tap('.more-sheet [data-go="schedule"]')
    moved = settle(page, "location.hash === '#/schedule' && !document.querySelector('dialog[open]') && document.querySelector('.bottom-nav [data-bottom=\"today\"]').classList.contains('active')")
    results.append(("手机：「更多」面板列出全部页面，点后切页并关闭面板、底栏高亮「今天」", moved, page.evaluate("location.hash")))
    page.tap('.bottom-nav [data-action="app.capture"]')
    page.wait_for_selector('.capture-sheet [data-go="zuoyebang"]')
    options = page.locator('.capture-sheet [data-go]').evaluate_all("els => els.map(e => e.dataset.go)")
    page.tap('.capture-sheet [data-go="zuoyebang"]')
    results.append(("手机：「拍照」给出录入题目与作业帮，选作业帮进入搜题页",
                    options == ["create", "zuoyebang"] and settle(page, "location.hash === '#/zuoyebang'"), str(options)))
    page.evaluate("window.__omrs.router.go('board')")
    hint = page.evaluate("[document.getElementById('mobile-hint').hidden, document.getElementById('mobile-hint').textContent]")
    page.evaluate("window.__omrs.router.go('dashboard')")
    gone = page.evaluate("document.getElementById('mobile-hint').hidden")
    results.append(("手机：展示板顶部提示「建议在电脑上使用」，离开后消失", hint[0] is False and "建议在电脑上使用" in hint[1] and gone, str(hint)))
    results.append(("手机：页面无脚本错误", not errors, "; ".join(errors[:2])))
    context.close()


def check_etag(base, results):
    url = f"{base}/assets/app/main.js"
    etag = urllib.request.urlopen(url, timeout=10).headers.get("ETag")
    request = urllib.request.Request(url, headers={"If-None-Match": etag or ""})
    try:
        status = urllib.request.urlopen(request, timeout=10).status
    except urllib.error.HTTPError as error:
        status = error.code
    results.append(("静态资源带 ETag，未变时回 304", bool(etag) and status == 304, f"{etag} → {status}"))


def run_sidebar_layout(browser, base, results):
    """各尺寸、两种主题下：桌面 5 个一级入口与设置都在视口内；手机改用底栏，底栏固定在视口底部、不遮挡最后一屏内容。"""
    for theme in ("light", "dark"):
        for width, height in ((1440, 900), (1024, 640), (390, 844), (320, 640)):
            mobile = width <= 760
            context = browser.new_context(viewport={"width": width, "height": height}, has_touch=mobile)
            context.add_init_script("localStorage.setItem('omrs-theme', '" + theme + "');"
                                    "localStorage.setItem('omrs-sidebar-collapsed', '" + ('1' if mobile else '0') + "');")
            page = context.new_page()
            page.set_default_timeout(8000)
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            open_app(page, base, "questions")
            prefix = f"导航 {theme} {width}×{height}"
            layout = page.evaluate("""() => {
                const box = el => el.getBoundingClientRect();
                const inView = el => { const r = box(el); return r.width > 0 && r.top >= 0 && r.bottom <= innerHeight + 0.5; };
                const primary = [...document.querySelectorAll('.nav-primary')];
                const bottom = document.querySelector('.bottom-nav');
                return { primary: primary.filter(inView).length, sidebar: getComputedStyle(document.querySelector('.sidebar')).display,
                         bottom: getComputedStyle(bottom).display, bottomAtEdge: Math.abs(box(bottom).bottom - innerHeight) < 1,
                         pad: parseFloat(getComputedStyle(document.querySelector('.content')).paddingBottom) >= box(bottom).height || getComputedStyle(bottom).display === 'none',
                         overflow: document.documentElement.scrollWidth > innerWidth + 1 };
            }""")
            ok = (layout["sidebar"] == "none" and layout["bottom"] == "grid" and layout["bottomAtEdge"] and layout["pad"]) if mobile \
                else (layout["primary"] == 5 and layout["bottom"] == "none")
            results.append((prefix + ("：底栏固定在底部、内容区留出底栏高度" if mobile else "：5 个一级入口与设置都在视口内"),
                            ok and not layout["overflow"], str(layout)))
            results.append((prefix + "：脚本错误为零", not errors, "; ".join(errors[:2])))
            context.close()


def main():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("跳过：没有安装 playwright")
        return 2
    work = tempfile.mkdtemp(prefix="omrs-e2e-shell-")
    vault = os.path.join(work, "vault")
    subprocess.run([sys.executable, os.path.join(ROOT, "tests", "fixtures", "make_vault.py"), "--out", vault],
                   check=True, capture_output=True)
    # 路由/PIN验收使用合成静态背景，入口WebGL由entry_background专项验证。
    media_id = "0123456789abcdef0123456789abcdef"
    media = os.path.join(vault, "错题", ".omrs", "entry-background", media_id + ".png")
    os.makedirs(os.path.dirname(media), exist_ok=True)
    png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwnwEIAgIBV7n3WQAAAABJRU5ErkJggg==")
    with open(media, "wb") as image:
        image.write(png)
    save_config(vault, {"entry_background": {"mode": "custom", "style": "gaussian-blur", "blur_px": 0,
        "asset": {"id": media_id, "kind": "image", "mime": "image/png", "bytes": len(png)}}})
    proc, port = visual.start_server(ROOT, vault, os.path.join(work, "server.log"))
    base = f"http://127.0.0.1:{port}"
    results = []
    try:
        with sync_playwright() as p:
            browser = launch_browser(p)
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            page = context.new_page()
            page.set_default_timeout(8000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("response", lambda r: r.status >= 400 and errors.append(f"{r.status} {r.url}"))
            run_checks(page, base, vault, results)
            results.append(("桌面：页面脚本错误为 0", not errors, "; ".join(errors[:3])))
            context.close()
            run_mobile(browser, base, results)
            run_sidebar_layout(browser, base, results)
            if not os.environ.get("OMRS_TEST_CDP_URL"):
                browser.close()
        check_etag(base, results)
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        shutil.rmtree(work, ignore_errors=True)
    failed = [r for r in results if not r[1]]
    for name, ok, detail in results:
        print(("  ok    " if ok else "  FAIL  ") + name + ("" if ok or not detail else f"（{detail}）"))
    print(f"E2E shell_router：{len(results) - len(failed)} 通过 / {len(failed)} 失败")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
