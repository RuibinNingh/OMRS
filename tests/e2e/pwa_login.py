"""长期登录与 PWA 的真实浏览器验收：记住设备跨重启、设备吊销、二次验证、SW 缓存边界、离线页、可安装性、分享目标。

临时 Vault + 固定随机端口（重启沿用同一端口），去掉 OMRS_SYSTEMD_SERVICE / OMRS_BOXDETECT_CONTROL。
远端设备用可信代理头（X-Real-IP）模拟；本机 http://127.0.0.1 属于安全上下文，可注册 SW。
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tests.visual.run import free_port

PIN = '135790'


def start(vault, port, log_path):
    env = dict(os.environ, OMRS_AGENT_FAUX_SCRIPT=str(ROOT / 'tests' / 'fixtures' / 'agent_faux.json'))
    for key in ('OMRS_SYSTEMD_SERVICE', 'OMRS_BOXDETECT_CONTROL'):
        env.pop(key, None)
    log = open(log_path, 'a')
    proc = subprocess.Popen([sys.executable, str(ROOT / 'omrs_engine.py'), '--vault', vault, 'serve', '-p', str(port)],
                            cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
    for _ in range(150):
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{port}/login', timeout=2) as response:
                if response.status == 200:
                    return proc
        except OSError:
            time.sleep(0.2)
    proc.terminate()
    raise RuntimeError(f'实例没有起来，见 {log_path}')


def stop(proc):
    proc.terminate()
    proc.wait(timeout=10)


def wait(page, expression, timeout=10000, arg=None):
    try:
        page.wait_for_function(expression, arg=arg, timeout=timeout)
        return True
    except Exception:
        return False


def login(page, base, remember=True):
    page.goto(base + '/')
    page.wait_for_selector('#entry-form:not([hidden])')
    if page.locator('#remember').is_checked() != remember:
        page.locator('#remember').click()
    page.fill('#pin', PIN)
    page.click('#submit')
    page.wait_for_url('**unlocked=1**', timeout=15000)
    page.wait_for_selector('#app-sidebar, .sidebar, nav', timeout=15000)


def at_dashboard(page):
    return 'unlocked=1' in page.url and page.locator('#entry-form').count() == 0


def remote_headers(ip):
    return {'X-Real-IP': ip, 'X-Forwarded-Proto': 'http'}


def main():
    from playwright.sync_api import sync_playwright
    results = []

    def check(label, ok, detail=''):
        results.append((label, bool(ok)))
        print(('PASS ' if ok else 'FAIL ') + label + ('' if ok or not detail else f'：{detail}'), flush=True)

    with tempfile.TemporaryDirectory(prefix='omrs-e2e-pwa-') as work:
        vault = os.path.join(work, 'vault')
        subprocess.run([sys.executable, str(ROOT / 'tests' / 'fixtures' / 'make_vault.py'), '--out', vault],
                       check=True, capture_output=True)
        sys.path.insert(0, str(ROOT))
        from omrs import security, common
        common.save_config(vault, {'agent_enabled': True})
        security.set_pin(vault, PIN)
        port = free_port()
        base = f'http://127.0.0.1:{port}'
        log_path = os.path.join(work, 'server.log')
        proc = start(vault, port, log_path)
        try:
            with sync_playwright() as playwright:
                # 持久化上下文不是隐身模式，才能拿到真实的可安装性结论。
                local = playwright.chromium.launch_persistent_context(
                    os.path.join(work, 'profile'), viewport={'width': 1280, 'height': 860}, accept_downloads=True)
                page = local.pages[0] if local.pages else local.new_page()
                page.set_default_timeout(10000)
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))

                # §8.1 勾选记住 → 重启 → 桌面图标直达工作台
                login(page, base, remember=True)
                check('记住此设备默认勾选并登录进入工作台', at_dashboard(page))
                sessions = Path(vault, '错题', '.omrs', 'sessions.json')
                check('长期会话写入 sessions.json 且权限 0600', sessions.exists() and (sessions.stat().st_mode & 0o777) == 0o600)
                stop(proc)
                proc = start(vault, port, log_path)
                page.goto(base + '/?source=pwa')
                page.wait_for_load_state('domcontentloaded')
                check('重启后从应用图标启动直接进入工作台（不经锁屏）', wait(page, "() => location.search.includes('unlocked=1') && !document.querySelector('#entry-form')"))
                page.goto(base + '/')
                check('浏览器直接打开 / 仍显示锁屏入口，但改为「进入」按钮',
                      wait(page, "() => !document.querySelector('#enter').hidden && document.querySelector('#entry-form').hidden"))

                # §8.7 SW 激活与缓存边界
                page.reload()
                ready = wait(page, "async () => !!(await navigator.serviceWorker.ready).active", timeout=15000)
                page.reload()
                page.wait_for_load_state('networkidle')
                check('Service Worker 激活并接管页面', ready and wait(page, "() => !!navigator.serviceWorker.controller"))
                cached = page.evaluate("""async () => {
                  const out = [];
                  for (const name of await caches.keys()) {
                    for (const req of await (await caches.open(name)).keys()) out.push(new URL(req.url).pathname);
                  }
                  return out;
                }""")
                bad = [path for path in cached if path.startswith('/api/') or path in ('/', '/index.html', '/login', '/m')]
                check('Cache Storage 不含 /api/ 与导航 HTML', not bad and '/offline' in cached, ','.join(bad[:5]))
                check('带版本号的资产进入缓存', any(path.startswith('/assets/_v/') for path in cached))

                # §8.8 可安装性
                cdp = local.new_cdp_session(page)
                installability = cdp.send('Page.getInstallabilityErrors').get('installabilityErrors', [])
                manifest = cdp.send('Page.getAppManifest')
                check('Chromium 可安装性检查无错误', not installability, json.dumps(installability, ensure_ascii=False)[:300])
                check('manifest 解析无错误', not manifest.get('errors'), json.dumps(manifest.get('errors'), ensure_ascii=False)[:300])

                # §8.9 分享目标：真实的 multipart 导航 POST 交给 SW 中转
                page.evaluate("""async () => {
                  const canvas = Object.assign(document.createElement('canvas'), { width: 640, height: 360 });
                  const g = canvas.getContext('2d'); g.fillStyle = 'white'; g.fillRect(0, 0, 640, 360);
                  g.fillStyle = 'black'; g.font = '40px sans-serif'; g.fillText('分享 ' + Date.now(), 40, 180);
                  const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
                  const form = Object.assign(document.createElement('form'), { method: 'POST', action: '/share-target', enctype: 'multipart/form-data' });
                  const input = Object.assign(document.createElement('input'), { type: 'file', name: 'files' });
                  const files = new DataTransfer(); files.items.add(new File([blob], 'share.png', { type: 'image/png' }));
                  input.files = files.files; form.append(input); document.body.append(form); form.submit();
                }""")
                page.wait_for_url('**#/create?shared=*', timeout=15000)
                attached = wait(page, "() => document.querySelector('.ast-attachment') && document.querySelector('#ast-input')?.value === '请把这些题录成草稿'", timeout=20000)
                left = page.evaluate("async () => (await (await caches.open('omrs-share')).keys()).length")
                check('分享图片附到侧栏等待发送', attached)
                check('附图完成后删除分享暂存', left == 0)
                page.screenshot(path=os.path.join(os.environ.get('OMRS_PREVIEW_DIR', work), 'pwa-share-m.png'))

                # 混合批次仅一张可用，不能因部分成功而清空分享暂存。
                page.evaluate("""() => {
                  const form = Object.assign(document.createElement('form'), { method: 'POST', action: '/share-target', enctype: 'multipart/form-data' });
                  const input = Object.assign(document.createElement('input'), { type: 'file', name: 'files', multiple: true });
                  const files = new DataTransfer();
                  const url = document.createElement('canvas').toDataURL();
                  const png = Uint8Array.from(atob(url.split(',')[1]), c => c.charCodeAt(0));
                  files.items.add(new File([png], '可用.png', { type: 'image/png' }));
                  files.items.add(new File(['broken'], '损坏.png', { type: 'image/png' }));
                  input.files = files.files; form.append(input); document.body.append(form); form.submit();
                }""")
                partial = wait(page, "() => document.querySelector('#entry-notice')?.textContent.includes('分享图片未全部附上') && document.querySelectorAll('.ast-attachment').length === 1")
                left = page.evaluate("async () => (await (await caches.open('omrs-share')).keys()).length")
                check('部分附图时保留本批分享暂存并提示补选', partial and left == 2)

                # 离线：导航回退到离线页
                local.set_offline(True)
                try:
                    page.reload()
                except Exception:
                    pass
                check('断网刷新显示离线提示页', wait(page, "() => document.body.textContent.includes('暂时连不上 OMRS')"))
                local.set_offline(False)
                check('本机主路径无脚本错误', not errors, '; '.join(errors[:3]))
                local.close()

                # §8.1 反例：不勾选 → 重启后回到锁屏
                browser = playwright.chromium.launch()
                temp = browser.new_context()
                tpage = temp.new_page()
                login(tpage, base, remember=False)
                stop(proc)
                proc = start(vault, port, log_path)
                tpage.goto(base + '/?source=pwa')
                check('不勾选记住：重启后从应用图标启动回到 PIN 锁屏',
                      wait(tpage, "() => document.querySelector('#entry-form') && !document.querySelector('#entry-form').hidden"))
                temp.close()

                # §8.3 远端设备吊销：A 退出 B，B 下一次请求回登录，A 不受影响
                a_ctx = browser.new_context(extra_http_headers=remote_headers('192.0.2.31'), viewport={'width': 1280, 'height': 900}, accept_downloads=True)
                b_ctx = browser.new_context(extra_http_headers=remote_headers('192.0.2.32'))
                a, b = a_ctx.new_page(), b_ctx.new_page()
                for item in (a, b):
                    item.on('dialog', lambda dialog: dialog.accept())
                login(a, base)
                login(b, base)
                a.goto(base + '/?unlocked=1#/settings?section=access')
                listed = wait(a, "() => document.querySelectorAll('#st-devices-list .st-device').length >= 2")
                check('设置里列出已登录设备并标出当前设备', listed and a.locator('.st-device.is-current').count() == 1)
                a.screenshot(path=os.path.join(os.environ.get('OMRS_PREVIEW_DIR', work), 'pwa-devices.png'), full_page=False)
                b_row = a.locator('.st-device', has_text='192.0.2.32')
                b_row.locator('.st-device-revoke').click()
                a.locator('.ui-dialog [data-dialog-ok]').click()
                check('吊销后列表只剩其他设备', wait(a, "() => !document.querySelector('#st-devices-list').textContent.includes('192.0.2.32')"))
                b.goto(base + '/?unlocked=1#/dashboard')
                check('被吊销的设备下一次请求回到登录', wait(b, "() => location.pathname === '/login'"))
                status = a.evaluate("async () => (await fetch('/api/status')).status")
                check('发起吊销的设备不受影响', status == 200)

                # §8.5 二次验证：把 A 的 pin_verified_at 改到 13 小时前（落盘后重启生效）
                stop(proc)
                data = json.loads(sessions.read_text(encoding='utf-8'))
                for item in data['sessions'].values():
                    if item['last_ip'] == '192.0.2.31':
                        item['pin_verified_at'] -= 13 * 3600
                sessions.write_text(json.dumps(data), encoding='utf-8')
                proc = start(vault, port, log_path)
                a.goto(base + '/?unlocked=1#/settings?section=data')
                a.wait_for_selector('#svc-a-export')
                a.click('#svc-a-export')
                check('过期 PIN 做备份导出时弹出 PIN 对话框', wait(a, "() => !!document.querySelector('#reauth-pin')"))
                a.screenshot(path=os.path.join(os.environ.get('OMRS_PREVIEW_DIR', work), 'pwa-reauth.png'))
                a.fill('#reauth-pin', '000000')
                a.locator('.ui-dialog [data-dialog-ok]').click()
                check('输错 PIN 在框内报错且不关闭', wait(a, "() => document.querySelector('#reauth-pin-msg')?.textContent.includes('PIN 错误')"))
                a.fill('#reauth-pin', PIN)
                with a.expect_download(timeout=30000) as download:
                    a.locator('.ui-dialog [data-dialog-ok]').click()
                check('输对后自动重放并开始下载备份', download.value.suggested_filename.endswith('.zip'))
                a_ctx.close(); b_ctx.close(); browser.close()
        finally:
            stop(proc)
    passed = sum(ok for _, ok in results)
    print(f'长期登录与 PWA E2E：{passed}/{len(results)}')
    return 0 if results and passed == len(results) else 1


if __name__ == '__main__':
    sys.exit(main())
