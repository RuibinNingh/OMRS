"""在独立资源副本上模拟更新，用真实 Chromium 和服务端响应头核对流量与缓存失效。"""
import collections
from http.server import ThreadingHTTPServer
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from omrs import web_assets
from omrs.server import OMRSHandler
from tests.browser_runtime import launch_chromium, open_app


def measure(browser, base, tree, records):
    ctx = browser.new_context()
    try:
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))

        def visit(label):
            records.clear()
            if page.url == "about:blank":
                open_app(page, base)
            else:
                page.reload(wait_until="networkidle")
            page.wait_for_selector("[data-dash-ready]")
            page.evaluate("document.fonts.ready")
            page.wait_for_load_state("networkidle")
            print(label, "HTTP 请求", len(records), "响应正文字节", sum(size for _, _, size in records),
                  "状态", dict(collections.Counter(code for _, code, _ in records)), flush=True)
            assert not errors, errors
            assert all(status in (200, 304) for _, status, _ in records), records
            return list(records)

        cold = visit("首次")
        assert not any("/features/settings/" in path for path, _, _ in cold)
        assert sum(path == "/api/history" for path, _, _ in cold) == 1
        page.wait_for_function("!!navigator.serviceWorker.controller")
        # 首次装好 SW 后由浏览器 HTTP 缓存填充 Cache Storage。
        visit("刷新")
        page.wait_for_function("""async () => (await (await caches.open('omrs-assets')).keys())
            .some(r => r.url.endsWith('/app/main.js'))""")
        warm = visit("再次刷新")
        assert not any(path.startswith("/assets/") and size for path, _, size in warm)
        assert ("/api/stats", 304, 0) in warm and ("/api/history", 304, 0) in warm, warm
        script = tree / "assets/app/core/api.js"
        script.write_bytes(script.read_bytes() + b"\nglobalThis.__cacheCheck = true;\n")
        changed = visit("只改一个模块")
        assert page.evaluate("globalThis.__cacheCheck === true")
        assert not any("/vendor/" in path for path, _, _ in changed)
        scripts = [(path, status) for path, status, _ in changed if path.endswith(".js") and path.startswith("/assets/")]
        assert any(status == 304 for _, status in scripts), scripts
        assert [path.rsplit("/", 1)[1] for path, status in scripts if status == 200] == ["api.js"], scripts
        # 只有正确地以新版本目录解析相对地址，304 复用的入口才能和更新后的模块共享单例。
        page.evaluate("window.__omrs.router.go('settings')")
        page.wait_for_selector("#st-app button")
        page.evaluate("window.__omrs.router.go('dashboard')")
        page.wait_for_selector("[data-dash-ready]")
        assert not errors, errors
        print("首屏、私有校验、跨版本单文件更新与按需切页通过")
    finally:
        ctx.close()


def main():
    from playwright.sync_api import sync_playwright
    for key in ("OMRS_SYSTEMD_SERVICE", "OMRS_BOXDETECT_CONTROL"):
        os.environ.pop(key, None)
    with tempfile.TemporaryDirectory(prefix="omrs-web-cache-") as work:
        tree = Path(work)
        vault = tree / "vault"
        subprocess.run([sys.executable, str(ROOT / "tests/fixtures/make_vault.py"), "--out", str(vault)],
                       check=True, stdout=subprocess.DEVNULL)
        shutil.copytree(ROOT / "assets", tree / "assets")
        web_assets.ASSETS = web_assets.AssetStore(tree)
        records = []

        class Handler(OMRSHandler):
            vault_path = str(vault)

            def log_message(self, *args):
                pass

            def send_response(self, code, message=None):
                self.status_code = code
                self.length = 0
                super().send_response(code, message)

            def send_header(self, name, value):
                if name.lower() == "content-length":
                    self.length = int(value)
                super().send_header(name, value)

            def end_headers(self):
                records.append((urlsplit(self.path).path, self.status_code, self.length))
                super().end_headers()

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as playwright:
                    browser = launch_chromium(playwright)
                    try:
                        measure(browser, f"http://127.0.0.1:{server.server_port}", tree, records)
                    finally:
                        if not os.environ.get("OMRS_TEST_CDP_URL"):
                            browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    main()
