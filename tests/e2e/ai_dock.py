"""AI 侧栏、命令面板、就地 AI 动作与手机底栏 E2E（v2.20.0 P3/P4）。

    python3 tests/e2e/ai_dock.py      # 全部通过退出码 0；没有 playwright 退出码 2

临时 Vault ＋ 随机端口 ＋ 假模型脚本（tests/fixtures/agent_faux.json），不碰真实数据、不调真实模型。
设了 OMRS_PREVIEW_DIR 时把关键界面截图写进该目录。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from browser_runtime import launch_chromium, open_app  # noqa: E402

FAUX = os.path.join(ROOT, "tests", "fixtures", "agent_faux.json")
PREVIEW = os.environ.get("OMRS_PREVIEW_DIR", "")


def make_vault():
    vault = tempfile.mkdtemp(prefix="omrs-dock-")
    subprocess.run([sys.executable, os.path.join(ROOT, "tests", "fixtures", "make_vault.py"), "--out", vault], check=True,
                   stdout=subprocess.DEVNULL)
    from omrs.common import save_config
    save_config(vault, {"agent_enabled": True})
    return vault


def start(vault, port):
    env = dict(os.environ, OMRS_AGENT_FAUX_SCRIPT=FAUX)
    env.pop("OMRS_SYSTEMD_SERVICE", None)
    env.pop("OMRS_BOXDETECT_CONTROL", None)
    log = open(os.path.join(vault, "server.log"), "w")
    proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "tests", "fixtures", "serve_diagnostics.py"), "--vault", vault,
                             "serve", "-p", str(port)], env=env, stdout=log, stderr=log)
    proc._omrs_log = log
    for _ in range(100):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/auth/session", timeout=2)
            break
        except OSError:
            time.sleep(0.2)
    return proc


def api(base, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)


def shot(page, name):
    if PREVIEW:
        os.makedirs(PREVIEW, exist_ok=True)
        page.wait_for_timeout(350)
        page.screenshot(path=os.path.join(PREVIEW, name))


def desktop(browser, base, check):
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    errors, calls = [], []
    page.on("pageerror", lambda e: errors.append(str(e)[:300]))
    page.on("request", lambda r: "/api/agent/" in r.url and calls.append(r.url.split("/api/agent/")[1].split("?")[0]))
    open_app(page, base)
    page.wait_for_function("document.documentElement.dataset.ai === 'on'")
    check("助手启用时显示顶栏 AI 键与搜索框，加载页面不请求对话、不发消息",
          page.is_visible(".topbar-ai") and page.is_visible(".topbar-search") and not {"message", "conversations"} & set(calls), calls)
    shot(page, "dashboard.png")

    page.keyboard.press("Control+k")
    page.wait_for_selector("#cmdk-input")
    page.keyboard.type("三角")
    page.wait_for_function("document.querySelectorAll('.cmdk__opt').length > 1")
    rows = page.evaluate("[...document.querySelectorAll('.cmdk__opt')].map(o => [o.querySelector('.cmdk__type').textContent, o.querySelector('.cmdk__label').textContent])")
    check("Ctrl+K 命令面板：输入匹配题目，最后一行是「问 AI」", rows[-1] == ["AI", "问 AI：三角"] and any(r[0] == "题目" and r[1].startswith("三角") for r in rows), rows)
    shot(page, "palette.png")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    page.wait_for_selector("dialog#modal")
    check("命令面板方向键 + Enter 打开题目弹窗", page.evaluate("!!document.querySelector('dialog#modal') && !document.querySelector('.cmdk')"))
    page.keyboard.press("Escape")
    page.wait_for_function("!document.querySelector('dialog[open]')")
    page.keyboard.press("Control+k")
    page.wait_for_selector("#cmdk-input")
    page.keyboard.type("题目库")
    page.keyboard.press("Enter")
    check("命令面板跳页", page.wait_for_function("location.hash === '#/questions'") is not None)

    page.click('[data-q-row="三角函数1"] td[data-col="main"]')
    page.wait_for_selector('dialog#modal [data-qv-ai="explain"]')
    shot(page, "modal-ai.png")
    page.click('dialog#modal [data-qv-ai="explain"]')
    page.wait_for_function("!document.querySelector('dialog#modal')")
    page.wait_for_function("document.querySelectorAll('#ai-dock .ast-turn:not(.is-live)').length >= 1", timeout=30000)
    convs = api(base, "/api/agent/conversations?limit=5")["conversations"]
    detail = api(base, "/api/agent/conversation?id=" + convs[0]["id"])
    users = [it for it in detail["items"] if it.get("type") == "user"]
    check("题目弹窗「AI 讲解」：关弹窗、侧栏发预置提问，服务端保存题目上下文",
          users and users[-1].get("context") == {"page": "questions", "refs": [{"kind": "question", "id": "三角函数1"}]}
          and "三角函数1" in page.locator("#ai-dock .ast-user__ctx").first.inner_text(), users[-1:] if users else detail)
    check("侧栏打开时内容区让出宽度（>1160px 并排）",
          page.evaluate("document.querySelector('.content').getBoundingClientRect().right <= document.getElementById('ai-dock').getBoundingClientRect().left + 1"))
    shot(page, "dock-explain.png")

    page.locator('[data-q-row="三角函数2"] input[type=checkbox]').check()
    page.locator('[data-q-row="三角函数3"] input[type=checkbox]').check()
    page.click('[data-action="questions.batchAi"]')
    page.wait_for_function("[...document.querySelectorAll('#ai-dock .ast-user__b')].some(b => b.textContent.includes('归类'))", timeout=30000)
    check("题库多选「AI 归类」在新对话里发送并附带选中的题",
          page.evaluate("document.querySelector('#ai-dock .ast-user__ctx').textContent").count("题目") == 2)
    page.locator('[data-q-row="三角函数2"] input[type=checkbox]').uncheck()
    page.locator('[data-q-row="三角函数3"] input[type=checkbox]').uncheck()
    page.fill("#qlb-search", "三角")
    page.wait_for_function("document.querySelector('#ai-dock-ctx') && !document.querySelector('#ai-dock-ctx').hidden || true")
    page.keyboard.press("Control+j")
    page.keyboard.press("Control+j")
    page.wait_for_function("!document.getElementById('ai-dock').hidden")
    chips = page.evaluate("[...document.querySelectorAll('#ai-dock-ctx .ai-chip__text')].map(c => c.textContent)")
    check("题库有筛选时芯片附带「题库筛选」，可逐个移除", chips == ["题库筛选 搜索：三角"], chips)
    shot(page, "dock-questions.png")
    page.click('#ai-dock-ctx [data-action="assistant.dockDropRef"]')
    check("移除芯片后整行收起", page.evaluate("document.getElementById('ai-dock-ctx').hidden"))

    page.click('[data-action="assistant.dockExpand"]')
    page.wait_for_selector("#panel-assistant .ast")
    page.wait_for_timeout(500)
    state = page.evaluate("""() => ({ hash: location.hash, dock: document.getElementById('ai-dock').hidden,
      asts: document.querySelectorAll('.ast').length, inputs: document.querySelectorAll('#ast-input').length,
      title: document.querySelector('#panel-assistant .ast-head__title')?.textContent })""")
    check("「在助手页展开」打开同一对话，侧栏收起，文档里只有一份 .ast",
          state["hash"].startswith("#/assistant?conv=") and state["dock"] and state["asts"] == 1 and state["inputs"] == 1
          and "按错因" in (state["title"] or ""), state)
    page.click('a.nav-primary[data-group="today"]')
    page.keyboard.press("Control+j")
    page.wait_for_function("!document.getElementById('ai-dock').hidden && document.querySelectorAll('#ast-input').length === 1", timeout=8000)
    check("离开助手页后 Ctrl+J 重新挂侧栏", True)
    page.click('[data-action="assistant.dockClose"]')
    check("关闭侧栏", page.evaluate("document.getElementById('ai-dock').hidden && document.querySelector('.topbar-ai').getAttribute('aria-expanded') === 'false'"))
    check("桌面主路径无脚本错误", not errors, errors[:2])
    page.close()


def disabled(browser, base, check):
    api(base, "/api/config", {"agent_enabled": False})
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    open_app(page, base, "questions")
    page.wait_for_function("document.documentElement.dataset.ai === 'off'")
    page.keyboard.press("Control+j")
    page.keyboard.press("Control+k")
    page.wait_for_selector("#cmdk-input")
    page.keyboard.type("三角")
    rows = page.evaluate("[...document.querySelectorAll('.cmdk__type')].map(t => t.textContent)")
    check("助手未启用：AI 键与就地 AI 入口隐藏，Ctrl+J 不打开，命令面板只剩搜索",
          page.locator(".topbar-ai").is_hidden() and page.evaluate("document.getElementById('ai-dock').hidden") and "AI" not in rows, rows)
    page.close()
    api(base, "/api/config", {"agent_enabled": True})


def mobile(browser, base, check):
    context = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)[:300]))
    open_app(page, base)
    page.wait_for_function("document.documentElement.dataset.ai === 'on'")
    items = page.evaluate("[...document.querySelectorAll('.bottom-nav > *')].filter(e => e.offsetParent).map(e => e.textContent.trim())")
    ai = page.evaluate("(() => { const m = document.querySelector('.bottom-nav__ai-mark').getBoundingClientRect(); const n = document.querySelector('.bottom-nav').getBoundingClientRect(); return m.top < n.top; })()")
    check("手机底栏：今天 / 搜题 / AI / 拍照 / 更多，AI 键凸起", items == ["今天", "搜题", "AI", "拍照", "更多"] and ai, items)
    shot(page, "m-dashboard.png")
    page.tap('[data-bottom="capture"]')
    page.wait_for_selector(".capture-sheet")
    shot(page, "m-capture.png")
    page.keyboard.press("Escape")
    page.wait_for_function("!document.querySelector('dialog[open]')")
    page.tap('[data-bottom="more"]')
    page.wait_for_selector(".more-sheet")
    shot(page, "m-more.png")
    page.tap('.more-sheet [data-go="board"]')
    page.wait_for_function("location.hash === '#/board' && !document.getElementById('mobile-hint').hidden")
    shot(page, "m-board.png")
    page.tap('[data-bottom="search"]')
    page.wait_for_function("location.hash === '#/questions'")
    shot(page, "m-search.png")
    page.tap(".bottom-nav__ai")
    page.wait_for_function("!document.getElementById('ai-dock').hidden && !!document.querySelector('#ai-dock #ast-input') && !document.getElementById('ai-dock').getAnimations().length")
    rect = page.evaluate("(() => { const r = document.getElementById('ai-dock').getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })()")
    check("手机 AI 键打开全屏侧栏", rect == [0, 0, 390, 844], rect)
    page.fill("#ai-dock #ast-input", "最近哪块最弱？")
    page.tap('#ai-dock [data-action="assistant.send"]')
    page.wait_for_function("document.querySelectorAll('#ai-dock .ast-turn:not(.is-live)').length >= 1", timeout=30000)
    shot(page, "m-ai.png")
    page.tap('[data-action="assistant.dockClose"]')
    page.tap('[data-bottom="today"]')
    check("关侧栏后「今天」回到今天分组", page.wait_for_function("location.hash === '#/dashboard'") is not None)
    check("手机无横向溢出、无脚本错误", not page.evaluate("document.documentElement.scrollWidth > innerWidth + 1") and not errors, errors[:2])
    context.close()


def main():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("跳过：没有安装 playwright")
        return 2
    from fixtures.make_vault import free_port
    vault, port = make_vault(), free_port()
    base = f"http://127.0.0.1:{port}"
    proc = start(vault, port)
    results = []

    def check(name, ok, detail=""):
        results.append((name, bool(ok), str(detail)[:300]))

    try:
        with sync_playwright() as p:
            browser = launch_chromium(p)
            desktop(browser, base, check)
            disabled(browser, base, check)
            mobile(browser, base, check)
            browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        proc._omrs_log.close()
        shutil.rmtree(vault, ignore_errors=True)
    for name, ok, detail in results:
        print(f"  {'ok  ' if ok else 'FAIL'}  {name}" + ("" if ok else f"  {detail}"))
    failed = sum(1 for _, ok, _ in results if not ok)
    print(f"E2E ai_dock：{len(results) - failed} 通过 / {failed} 失败")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
