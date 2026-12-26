"""题库画廊的加载量与缓存复用：大题库、公网身份、真实 Chromium，按服务端响应核对。

    python3 tests/e2e/library_cache.py                       # 断言全部通过退出码 0
    python3 tests/e2e/library_cache.py --count 450 --measure  # 只测量不断言，用于前后对比

自建临时 Vault、PIN 与会话，不碰真实数据。覆盖：首屏只取可见卡片的题面与题图、滚动补取、刷新走 304、
切页返回不重复请求、加载途中不误报空题库、登出后旧标签取不到题图。
"""
import argparse
import collections
import io
import os
import random
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from omrs import security
from omrs.creation import create_question
from omrs.server import OMRSHandler
from tests.browser_runtime import launch_chromium, open_app

REMOTE = {"X-Real-IP": "192.0.2.15", "X-Forwarded-Proto": "https"}
PIN = "13572468"
IN_VIEW = """() => { const box = document.querySelector('.qlb-gallery')?.getBoundingClientRect();
  if (!box) return [];
  return [...document.querySelectorAll('.qlb-gcard')].filter(card => { const r = card.getBoundingClientRect();
    return r.bottom > Math.max(0, box.top) && r.top < Math.min(innerHeight, box.bottom); }); }"""
SETTLED = f"""() => {{ const cards = ({IN_VIEW})();
  return cards.length > 0 && cards.every(card => card.querySelector('[data-preview-ready="1"] .qv')
    && [...card.querySelectorAll('img')].every(img => img.complete && img.naturalWidth > 0)); }}"""


def make_vault(vault, count):
    """每三题一张互不相同、压不动的 PNG，体积接近手机截图裁切图。"""
    from PIL import Image
    attachments = Path(vault, "错题", "附件")
    attachments.mkdir(parents=True)
    rng = random.Random(7)
    for index in range(count):
        text = f"第 {index} 题：已知 $x^2+{index}x=0$，求 $x$。"
        if index % 3 == 0:
            data = io.BytesIO()
            Image.frombytes("RGB", (240, 160), rng.randbytes(240 * 160 * 3)).save(data, "PNG")
            (attachments / f"fig-{index}.png").write_bytes(data.getvalue())
            text += f"\n![[fig-{index}.png]]"
        create_question(vault, "数学", f"分类{index % 6}", 5, question_text=text, answer_text="略")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=120)
    parser.add_argument("--measure", action="store_true")
    args = parser.parse_args()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("跳过：没有安装 playwright")
        return 2
    for key in ("OMRS_SYSTEMD_SERVICE", "OMRS_BOXDETECT_CONTROL"):
        os.environ.pop(key, None)
    results, records, hold = [], [], threading.Event()
    hold.set()

    def check(name, ok, detail=""):
        results.append((name, bool(ok)))
        if not args.measure:
            print("通过" if ok else "失败", name, "" if ok else detail, flush=True)

    with tempfile.TemporaryDirectory(prefix="omrs-library-cache-") as vault:
        make_vault(vault, args.count)
        security.set_pin(vault, PIN)
        token = security.login(vault, PIN, REMOTE["X-Real-IP"])[0]

        class Handler(OMRSHandler):
            vault_path = vault

            def log_message(self, *_):
                pass

            def do_GET(self):
                if self.path.startswith("/api/stats"):
                    hold.wait(20)
                super().do_GET()

            def send_response(self, code, message=None):
                self.status_code, self.length = code, 0
                super().send_response(code, message)

            def send_header(self, name, value):
                if name.lower() == "content-length":
                    self.length = int(value)
                super().send_header(name, value)

            def end_headers(self):
                records.append((urlsplit(self.path).path, self.status_code, self.length))
                super().end_headers()

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                with sync_playwright() as playwright:
                    browser = launch_chromium(playwright)
                    try:
                        run(browser, base, token, records, hold, check, args.count)
                    finally:
                        if not os.environ.get("OMRS_TEST_CDP_URL"):
                            browser.close()
            finally:
                hold.set()
                server.shutdown()
    failed = [name for name, ok in results if not ok]
    print(f"{len(results) - len(failed)}/{len(results)} 通过")
    return 0 if args.measure or not failed else 1


def run(browser, base, token, records, hold, check, count):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, extra_http_headers=REMOTE)
    ctx.add_cookies([{"name": security.COOKIE_NAME, "value": token, "url": base}])
    ctx.add_init_script("localStorage.setItem('omrs-q-view', 'gallery')")
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))

    def phase(label, action):
        records.clear()
        start = time.monotonic()
        action()
        page.wait_for_function(SETTLED, timeout=120000)
        visible = time.monotonic() - start
        page.wait_for_load_state("networkidle", timeout=120000)
        page.wait_for_timeout(700)
        found = {}
        for path in ("/api/question", "/api/image"):
            rows = [(code, size) for name, code, size in records if name == path]
            found[path] = (len(rows), dict(collections.Counter(code for code, _ in rows)), sum(size for _, size in rows))
        print(f"{label}：可见卡片就绪 {visible:.2f}s，全部安静 {time.monotonic() - start - .7:.2f}s，"
              + "，".join(f"{path} {n} 次 {codes} {size} 字节" for path, (n, codes, size) in found.items()), flush=True)
        return found

    cold = phase("首次打开", lambda: open_app(page, base, "questions", timeout=120000))
    check("首次只取可见范围附近的题面", 0 < cold["/api/question"][0] <= 60 < count, cold)
    check("首次只取可见范围附近的题图", 0 < cold["/api/image"][0] <= 20, cold)

    warm = phase("刷新页面", lambda: page.reload(wait_until="domcontentloaded"))
    for path, label in (("/api/question", "题面"), ("/api/image", "题图")):
        check(f"刷新后{label}全部 304、没有正文", set(warm[path][1]) == {304} and warm[path][2] == 0, warm)

    def leave_and_return():
        page.evaluate("window.__omrs.router.go('dashboard')")
        page.wait_for_selector("[data-dash-ready]")
        page.evaluate("window.__omrs.router.go('questions')")
    back = phase("切页再回来", leave_and_return)
    check("切页返回不再请求题面，题图没有正文", back["/api/question"][0] == 0 and back["/api/image"][2] == 0, back)

    last = "document.querySelector('.qlb-gcard:last-child')"
    tail = phase("直接跳到末尾", lambda: page.evaluate(f"{last}.scrollIntoView()"))
    check("跳到末尾只补取末尾附近", 0 < tail["/api/question"][0] <= 60, tail)
    check("末尾卡片题面已显示", page.evaluate(f"!!{last}.querySelector('.qv .katex')"))

    uid = page.evaluate(f"{last}.dataset.uid || {last}.dataset.qRow")
    phase("搜索一题", lambda: page.fill("#qlb-search", uid))
    check("搜索结果卡片题面已显示", page.evaluate("document.querySelector('.qlb-gcard .qv .katex') !== null"))

    hold.clear()
    page.reload(wait_until="domcontentloaded")
    page.wait_for_selector("#panel-questions .qlb")
    text = page.inner_text("#panel-questions .qlb-main")
    hold.set()
    check("数据到达前显示加载中，不误报空题库", "正在加载题库" in text and "还没有题目" not in text, text)
    page.wait_for_function(SETTLED, timeout=60000)

    image = page.evaluate("""async () => { const r = await fetch('/api/image?name=fig-0.png', { cache: 'no-store' });
      return { status: r.status, etag: r.headers.get('ETag') }; }""")
    security.logout(token)
    denied = ctx.request.get(base + "/api/image?name=fig-0.png", headers={**REMOTE, "If-None-Match": image["etag"] or "*"})
    check("登出后带旧标签仍被拒绝", image["status"] == 200 and image["etag"] and denied.status == 401, (image, denied.status))
    check("没有脚本错误", not errors, errors)
    ctx.close()


if __name__ == "__main__":
    raise SystemExit(main())
