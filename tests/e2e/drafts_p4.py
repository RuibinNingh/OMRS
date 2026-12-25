"""旧设置不触发自动框，归档后的对话和草稿可查看。"""
import os
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.e2e.ai_dock import make_vault, start, api, open_app, launch_chromium
from tests.e2e_navigation import edit_draft
from tests.e2e.create import png
from tests.fixtures.make_vault import free_port
from playwright.sync_api import sync_playwright
from omrs.common import save_config


def main():
    vault, port = make_vault(), free_port()
    save_config(vault, {'agent_vision': True, 'draft_crop_mode': 'auto', 'draft_force_crop': True})
    base = f'http://127.0.0.1:{port}'
    proc = start(vault, port)
    try:
        with sync_playwright() as playwright:
            browser = launch_chromium(playwright)
            page = browser.new_page()
            page.set_default_timeout(10000)
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            open_app(page, base, 'create')
            page.set_input_files('#entry-images', [{'name': f'{x}.png', 'mimeType': 'image/png', 'buffer': png(x)} for x in (99, 120)])
            page.wait_for_selector('.ast-attachment:nth-child(2)')
            page.wait_for_function("document.querySelector('#ast-input')?.value === '请把这些题录成草稿'")
            page.click('[data-action="assistant.send"]')
            page.wait_for_selector('.entry-item')
            draft = api(base, '/api/drafts/list?status=pending')['drafts'][0]
            detail = api(base, '/api/drafts/item?id=' + draft['id'])['draft']
            assert not detail['jobs'] and 'training_tasks' not in detail
            assert detail['status'] == 'review', detail['blocks']
            sha = detail['source_images'][0]['sha256']
            os.unlink(Path(vault) / '错题' / '.omrs' / 'drafts' / 'images' / (sha + '.png'))
            open_app(page, base, 'assistant?conv=' + detail['conversation_id'])
            page.get_by_text('IMG-1 图片已不存在').first.wait_for()
            assert page.locator('.ast-user__images button').count() == 1
            page.locator('.ast-user__images button').click()
            page.wait_for_selector('dialog.ui-image-viewer[open] img')
            page.keyboard.press('Escape')
            open_app(page, base, 'ai-review?draft=' + draft['id'])
            edit_draft(page, draft['id'])
            if page.locator('.drf-source-trigger').get_attribute('aria-expanded') == 'false':
                page.locator('.drf-source-trigger').click()
            page.get_by_text('图片已不存在', exact=True).first.wait_for()
            assert not page.get_by_text('参与训练').count()
            assert not page.get_by_text('AI 框选', exact=True).count()
            assert not errors, errors
            browser.close()
            print('通过：旧设置忽略，全文字草稿直接待审，缺图占位及其余图片预览')
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        proc._omrs_log.close()
        shutil.rmtree(vault)


if __name__ == '__main__':
    main()
