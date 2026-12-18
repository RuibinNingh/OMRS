"""桌面与手机录入：临时题库、假模型、真实侧栏、审核中心和手动保存。"""
import os
import shutil
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from tests.e2e.ai_dock import make_vault, start, api, open_app, launch_chromium, shot
from tests.fixtures.make_vault import free_port
from playwright.sync_api import sync_playwright


def png(shade=255):
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    pixels = b''.join(b'\0' + bytes([shade]) * 3 * 64 for _ in range(64))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 64, 64, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(pixels)) + chunk(b'IEND', b'')


def run(browser, width):
    vault, port = make_vault(), free_port()
    proc = start(vault, port)
    base = f'http://127.0.0.1:{port}'
    page = browser.new_page(viewport={'width': width, 'height': 844}, is_mobile=width == 390, has_touch=width == 390)
    page.set_default_timeout(9000)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    try:
        api(base, '/api/config', {'agent_enabled': False})
        open_app(page, base, 'create')
        page.wait_for_selector('#entry-images:disabled', state='attached')
        assert '尚未开启' in page.inner_text('#entry-guide')
        shot(page, f'create-disabled-{width}.png')
        page.locator('#entry-guide a').click()
        page.wait_for_selector('#st-sec-assistant.active')
        api(base, '/api/config', {'agent_enabled': True})
        open_app(page, base, 'create')
        page.wait_for_selector('#entry-images:enabled', state='attached')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        shot(page, f'create-{width}.png')
        page.set_input_files('#entry-images', {'name': '函数.png', 'mimeType': 'image/png', 'buffer': png()})
        page.wait_for_selector('#ai-dock .ast-attachment')
        assert page.input_value('#ast-input') == '请把这些题录成草稿'
        assert not page.locator('.ast-user').count()
        shot(page, f'create-attach-{width}.png')
        page.click('[data-action="assistant.send"]')
        page.wait_for_selector('#entry-pending .entry-item', state='attached')
        assert '待审核草稿 · 1' in page.inner_text('#entry-pending')
        page.click('[data-action="assistant.dockClose"]')
        page.click('#entry-pending .entry-item')
        page.wait_for_url('**#/ai-review?draft=*')
        page.wait_for_selector('.drf-review-workspace')
        open_app(page, base, 'create')
        page.fill('#cr-subject', '数学')
        page.fill('#cr-category', '函数')
        page.fill('#cr-question', '求函数的定义域')
        page.click('[data-action="create.submit"]')
        page.wait_for_selector('#cr-result .crw-result.is-success')
        assert not errors, errors
        print(f'{width}px 未启用、配置跳转、选图、预填、发送、待审计数、审核与手动保存通过')
    except Exception:
        print(errors, page.url, page.inner_text('body')[-1200:])
        raise
    finally:
        page.close()
        proc.terminate()
        proc.wait(timeout=10)
        proc._omrs_log.close()
        shutil.rmtree(vault)


if __name__ == '__main__':
    with sync_playwright() as playwright:
        browser = launch_chromium(playwright)
        for width in (1440, 390):
            run(browser, width)
        browser.close()
