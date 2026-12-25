"""真实助手 → 组合录题审核 → 正式题目与问题关系的浏览器闭环。"""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from browser_runtime import launch_chromium, open_app
from fixtures.make_vault import free_port
from tests.test_drafts import make_png
from omrs import ai_review, drafts, problems

import importlib.util
spec = importlib.util.spec_from_file_location('assistant_support', ROOT / 'tests/e2e/assistant.py')
support = importlib.util.module_from_spec(spec)
spec.loader.exec_module(support)


def main():
    from playwright.sync_api import sync_playwright

    vault, port = support.make_vault(), free_port()
    faux = Path(vault) / 'question-workflow-faux.json'
    faux.write_text(json.dumps({'scenarios': [{
        'match': '请把这道题录入并关联移项错误',
        'rounds': [
            {'tool_calls': [{'name': 'load_tools', 'arguments': {'groups': ['录题', '问题与错因']}}]},
            {'tool_calls': [{'name': 'search_problems', 'arguments': {'query': '移项错误'}}]},
            {'tool_calls': [{'name': 'create_problem', 'arguments': {
                'title': '长' * 17, 'request_id': 'too-long'}}]},
            {'tps': 300, 'text': '重写标题。{{r:create_problem.error}}', 'tool_calls': [{'name': 'create_question_workflow',
                'arguments': {'subject': '数学', 'category': '函数', 'blocks': [
                    {'section': '题目', 'kind': 'text', 'text': '求 x+1=2。'}],
                    'problem': {'new_problem': {'title': '移项时符号错误', 'description_md': '文' * 121}}}}]},
            {'tps': 300, 'text': '重写说明。{{r:create_question_workflow.error}}', 'tool_calls': [{'name': 'create_question_workflow', 'arguments': {
                'subject': '数学', 'category': '函数', 'images': ['IMG-1'],
                'blocks': [
                    {'section': '题目', 'kind': 'text', 'text': '求 x+1=2。'},
                    {'section': '答案', 'kind': 'text', 'text': 'x=1。'},
                ],
                'problem': {'new_problem': {'title': '移项时符号错误', 'subject': '数学'}},
                'reflection': {'content_md': '移项时漏改符号', 'occurred_at': '2026-12-20'},
                'problem_asset': {'image': 'IMG-1'},
                'post_actions': {'review': True}
            }}]},
            {'text': '题目和问题已作为一个联合任务送到审核中心。'},
        ],
    }]}, ensure_ascii=False), encoding='utf-8')
    support.FAUX = str(faux)
    proc = support.start(vault, port)
    base = f'http://127.0.0.1:{port}'
    shots = os.environ.get('OMRS_WORKFLOW_SHOTS')
    if shots:
        Path(shots).mkdir(parents=True, exist_ok=True)
    checks = []

    def check(name, passed, detail=''):
        checks.append(name)
        print(('PASS ' if passed else 'FAIL ') + name + (': ' + str(detail) if detail else ''), flush=True)
        if not passed:
            raise AssertionError(name)

    try:
        with sync_playwright() as playwright:
            browser = launch_chromium(playwright)
            page = browser.new_page(viewport={'width': 1365, 'height': 900})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            open_app(page, base, 'assistant')
            page.set_input_files('#ast-image-picker', {
                'name': 'workflow-question.png', 'mimeType': 'image/png',
                'buffer': make_png(160, 96, (40, 90, 180)),
            })
            page.locator('.ast-attachment img').wait_for()
            page.fill('#ast-input', '请把这道题录入并关联移项错误')
            page.click('[data-action="assistant.send"]')
            page.locator('.ast-op.is-waiting').wait_for(timeout=15000)

            text = page.locator('body').inner_text()
            check('超长标题和说明的纠正提示交还模型，重试仅建一份草稿',
                  '重写标题。工具出错：问题标题共 17 字' in text
                  and '重写说明。工具出错：问题说明共 121 字' in text
                  and len(drafts.list_drafts(vault, readonly=True)) == 1)
            deadline = time.monotonic() + 10
            operation = None
            while time.monotonic() < deadline:
                rows = ai_review.items(vault, {'view': 'pending', 'limit': 100})['items']
                operation = next((row for row in rows if row.get('tool') == 'create_question_workflow'), None)
                if operation:
                    break
                time.sleep(0.05)
            check('助手模型循环创建一张组合审核卡', bool(operation) and len(rows) == 1,
                  operation and operation['operation_id'])
            operation = ai_review.get(vault, operation['operation_id'])
            check('组合预览同时带题目和问题提案',
                  operation['preview']['draft']['blocks'][0]['text'] == '求 x+1=2。'
                  and operation['preview']['problem']['title'] == '移项时符号错误'
                  and operation['preview']['reflection']['content_md'] == '移项时漏改符号'
                  and operation['preview']['asset']['mime'] == 'image/png'
                  and operation['preview']['post_actions']['review'] is True)
            draft = drafts.get_draft(vault, operation['payload']['draft_id'], readonly=True)
            check('对话图片随题目草稿保留', len(draft['source_images']) == 1)

            page.get_by_role('button', name='查看审核详情').click()
            card = page.locator(f'.arv-operation[data-key="operation-{operation["operation_id"]}"]')
            card.wait_for()
            check('审核中心同屏展示题目、问题和联合批准动作',
                  '将录入' in card.inner_text() and '新建问题' in card.inner_text()
                  and '移项时符号错误' in card.inner_text() and '错因' in card.inner_text()
                  and '移项时漏改符号' in card.inner_text() and '问题附件' in card.inner_text()
                  and page.locator('[data-action="ai-review.approve"]').inner_text() == '同意录入')
            page.locator('[data-action="ai-review.edit"]').click()
            page.locator('[data-input="ai-review.editField"][data-arg="problem_title"]').fill('修订后的移项问题保留用户原话与具体上下文')
            page.locator('[data-input="ai-review.editField"][data-arg="reflection_content_md"]').fill('修订后的错因记录')
            page.locator('[data-action="ai-review.save"]').click()
            page.wait_for_function("() => document.querySelector('.arv-operation .arv-trace')?.textContent.includes('第 2 版') && !document.querySelector('.arv-edit')")
            check('整项修订后问题和错因仍在联合预览',
                  '修订后的移项问题保留用户原话与具体上下文' in card.inner_text() and '修订后的错因记录' in card.inner_text())
            review_choice = card.get_by_role('checkbox', name='创建复习计划')
            check('后续动作默认不勾选', not review_choice.is_checked())
            for width in (390, 1365):
                page.set_viewport_size({'width': width, 'height': 900})
                check(f'{width}px 下联合详情无横向溢出',
                      card.evaluate('node => node.scrollWidth <= node.clientWidth + 1'))
                if shots:
                    page.screenshot(path=str(Path(shots) / f'workflow-{width}.png'), animations='disabled')
            review_choice.check()
            page.locator('[data-action="ai-review.approve"]').click()

            deadline = time.monotonic() + 10
            final = None
            while time.monotonic() < deadline:
                final = ai_review.get(vault, operation['operation_id'])
                if final['status'] == 'applied':
                    break
                time.sleep(0.05)
            check('审核后题目、问题、错因和后续整理均完成', final and final['status'] == 'applied',
                  final and final['result'].get('applied_steps'))
            result = final['result']
            question_id = result['question']['question_id']
            issue = problems.get(vault, result['problem']['problem']['id'])
            check('问题详情引用刚入库题目的正式身份',
                  [item['question_id'] for item in issue['questions']] == [question_id]
                  and result['asset']['asset']['id'] in issue['description_md']
                  and issue['title'] == '修订后的移项问题保留用户原话与具体上下文')
            check('后续动作建立正式复习计划',
                  final['result']['post_actions']['review']['count'] == 1
                  and 'board' not in final['result']['post_actions'])
            card.get_by_role('button', name='查看入库题目').click()
            page.get_by_text('求 x+1=2。', exact=True).last.wait_for()
            page.keyboard.press('Escape')
            card.get_by_role('button', name='查看关联问题').click()
            page.locator('[data-prb="question"][data-id="' + question_id + '"]').wait_for()
            check('可从执行回执打开正式题目和关联问题详情', 'problem=' in page.url)
            check('浏览器主路径无脚本错误', not errors, errors)
            browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=5)
        proc._omrs_test_log.close()
        shutil.rmtree(vault)
    print(f'{len(checks)}/{len(checks)} 通过', flush=True)


if __name__ == '__main__':
    main()
