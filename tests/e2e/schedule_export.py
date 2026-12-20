"""临时 Vault 的真实导出闭环：参数、记忆、失败重试、纸面历史与浅深/窄屏截图。"""
import base64
from pathlib import Path
import json
import os
import re
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from playwright.sync_api import sync_playwright
from omrs.creation import create_question
from omrs.data_repository import resolve_question
from omrs.schedule_banner import save_settings
from omrs.sessions import create_session_from_selection
from tests.browser_runtime import launch_chromium, open_app
from tests.test_schedule_export_history import seed_history
from tests.test_schedule_banner import SVG
from tests.fixtures.print_figures import _tall_figure
from tests.visual.run import start_server


def main():
    shots = Path(os.environ.get('OMRS_EXPORT_SHOTS', tempfile.mkdtemp(prefix='omrs-export-shots-')))
    shots.mkdir(parents=True, exist_ok=True)
    checks = 0

    def check(label, condition):
        nonlocal checks
        assert condition, label
        checks += 1
        print(f'通过：{label}', flush=True)

    def check_history_order(page, records, label):
        chart = page.locator('.review-history').first
        audit = chart.evaluate('''el => ({
            bars: [...el.querySelectorAll('g[data-date]')].map(g => ({
                date: g.dataset.date, score: +g.dataset.score, correct: g.dataset.correct === '1',
                x: g.querySelector('rect').getBoundingClientRect().x,
                title: g.querySelector('title').textContent,
            })),
            dates: [...el.querySelectorAll('.history-date')].map(e => e.textContent),
            direction: el.querySelector('figcaption small').textContent,
            description: el.querySelector('svg').getAttribute('aria-label'),
        })''')
        expected = list(reversed(records))
        check(label, [{k: bar[k] for k in ('date', 'score', 'correct')} for bar in audit['bars']]
              == [{k: record[k] for k in ('date', 'score', 'correct')} for record in expected]
              and all(a['x'] < b['x'] for a, b in zip(audit['bars'], audit['bars'][1:]))
              and all(record['time'] in bar['title'] for record, bar in zip(expected, audit['bars']))
              and audit['dates'] == ['10/02', '11/13'] and audit['direction'] == '旧 → 新'
              and audit['description'] == '；'.join(f"{r['date']} {'对' if r['correct'] else '错'} {r['score']}分" for r in expected))

    def pdf_pages(payload):
        assert payload.startswith(b'%PDF-') and payload.rstrip().endswith(b'%%EOF')
        pages = len(re.findall(rb'/Type /Page\b', payload))
        boxes = re.findall(rb'/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]', payload)
        assert pages and len(boxes) == pages and all(
            abs(float(width) - 595) < 1 and abs(float(height) - 842) < 1 for width, height in boxes)
        return pages

    with tempfile.TemporaryDirectory(prefix='omrs-export-e2e-') as temp:
        vault = Path(temp) / 'vault'
        questions = []
        images = [
            'data:image/svg+xml;base64,' + base64.b64encode(SVG.replace('font-size="20"', 'font-size="27"').encode()).decode(),
            'data:image/png;base64,' + base64.b64encode(_tall_figure()).decode(),
        ]
        for index, (question, answer) in enumerate([
            (r'已知函数 $f(x)=x^2-4x+3$，求其单调区间与最小值。', r'递减区间为 $(-\infty,2]$，递增区间为 $[2,+\infty)$，最小值为 $-1$。'),
            (r'等差数列 $\{a_n\}$ 满足 $a_1=2$，$a_5=14$，求前十项和。', r'公差 $d=3$，$S_{10}=155$。'),
            (r'在直角三角形中，两条直角边分别为 $3$ 和 $4$，求斜边上的高。', r'斜边长为 $5$，由面积关系得到高为 $\frac{12}{5}$。'),
            ('这是一道尚未练习的题目。', ''),
        ]):
            table = '\n\n| 项目 | 值 |\n| --- | --- |\n| 已知 | $x=2$ |' if index == 0 else ''
            created = create_question(str(vault), '数学', ['二次函数', '等差数列', '平面几何', '综合'][index], 5,
                                      question_text=question + table, answer_text=answer,
                                      question_images=images[index:index + 1])
            row = resolve_question(str(vault), created['uid'])
            questions.append(row)
            if index < 3:
                seed_history(str(vault), row['question_id'], row['uid'])
        save_settings(str(vault), {'enabled': True, 'svg': SVG, 'expected_revision': 0})
        session = create_session_from_selection(str(vault), [{'question_id': q['question_id'], 'source': 'due'} for q in questions])
        proc, port = start_server(str(ROOT), str(vault), str(Path(temp) / 'server.log'))
        base = f'http://127.0.0.1:{port}'
        try:
            with sync_playwright() as runtime:
                browser = launch_chromium(runtime)
                context = browser.new_context(viewport={'width': 1440, 'height': 1000}, accept_downloads=True)
                context.add_init_script("localStorage.setItem('omrs-theme','light')")
                page = context.new_page()
                errors, requests = [], []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('request', lambda request: requests.append(request.post_data_json) if request.method == 'POST' and request.url.endswith('/api/export') else None)
                open_app(page, base, 'schedule')
                page.click('#sch-tab-plans')
                page.click(f'.schd-plan[data-arg="{session["session_id"]}"]')
                page.click('[data-action="schedule.export"]')
                panel = page.locator('#schedule-export-dialog')
                panel.wait_for()
                check('导出先打开参数面板，未提交请求', not requests)
                check('首次默认 A4 PDF，菜单保留两种 HTML', panel.locator('[name="variant"][value="pdf"]').is_checked()
                      and panel.locator('[name="variant"]').evaluate_all('el => el.map(input => input.value)') == ['pdf', 'a4', 'screen'])
                check('默认双栏、反馈区、最近8次', panel.locator('[name="columns"][value="two"]').is_checked()
                      and panel.locator('[name="historyPosition"][value="feedback"]').is_checked() and panel.locator('#historyLimit').input_value() == '8')
                preview = panel.locator('.exd-history')
                check('预览左旧右新，分数与对错整条反转', preview.locator('.exd-bar').evaluate_all(
                    "bars => bars.map(e => [+e.dataset.score, e.dataset.correct, e.querySelector('small').textContent])")
                      == [[4, '1', '✓'], [6, '1', '✓'], [2, '0', '×'], [5, '1', '✓'],
                          [8, '1', '✓'], [3, '0', '×'], [7, '1', '✓'], [9, '1', '✓']]
                      and preview.locator('.exd-dates span').all_text_contents() == ['10/02', '11/13']
                      and preview.locator('.exd-history__cap small').inner_text() == '旧 → 新'
                      and '左旧右新' in panel.inner_text())
                panel.locator('#historyLimit').fill('1')
                panel.locator('#historyLimit').dispatch_event('change')
                check('单次预览只显示最新一条和一个日期', preview.locator('.exd-bar').count() == 1
                      and preview.locator('.exd-bar').get_attribute('data-score') == '9'
                      and preview.locator('.exd-dates span').all_text_contents() == ['11/13'])
                panel.locator('#historyLimit').fill('16')
                panel.locator('#historyLimit').dispatch_event('change')
                check('16次预览仍将最新记录放在最右', preview.locator('.exd-bar').count() == 16
                      and preview.locator('.exd-bar').first.get_attribute('data-score') == '2'
                      and preview.locator('.exd-bar').last.get_attribute('data-score') == '9')
                panel.locator('#historyLimit').fill('8')
                panel.locator('#historyLimit').dispatch_event('change')
                panel.locator('.ui-dialog__panel').screenshot(path=str(shots / 'export-dialog-light.png'))
                page.evaluate("document.documentElement.dataset.theme = 'dark'")
                panel.locator('.ui-dialog__panel').screenshot(path=str(shots / 'export-dialog-dark.png'))
                page.evaluate("document.documentElement.dataset.theme = 'light'")
                panel.locator('#answers').check()
                panel.locator('#gap').fill('2')
                with page.expect_response('**/api/export') as exporting, page.expect_download() as pending:
                    panel.locator('#gap').press('Enter')
                response = exporting.value
                pdf_path = shots / 'server-plan-a4.pdf'
                pending.value.save_as(str(pdf_path))
                server_pdf = pdf_path.read_bytes()
                check('已有计划直接下载服务端 A4 PDF', pending.value.suggested_filename == f'OMRS-{session["session_id"]}-a4.pdf'
                      and response.headers['content-type'] == 'application/pdf'
                      and response.headers['content-disposition'].startswith('attachment;')
                      and response.headers['cache-control'] == 'no-store'
                      and requests[-1]['format'] == 'pdf' and requests[-1]['include_answers'] and pdf_pages(server_pdf) >= 2)
                page.wait_for_selector('#schedule-export-dialog', state='detached')
                page.click('[data-action="schedule.export"]')
                check('成功下载后记住 PDF 格式和回车提交的参数', panel.locator('[name="variant"][value="pdf"]').is_checked()
                      and panel.locator('#gap').input_value() == '2' and panel.locator('#answers').is_checked())
                panel.locator('[name="variant"][value="a4"] + span').click()
                with page.expect_download() as pending:
                    panel.locator('#gap').press('Enter')
                artifact = shots / 'review-feedback.html'
                pending.value.save_as(str(artifact))
                page.wait_for_selector('#schedule-export-dialog', state='detached')
                check('请求使用计划身份与历史参数，回车保留最后输入', requests[-1]['session_id'] == session['session_id']
                      and requests[-1]['history']['position'] == 'feedback' and requests[-1]['question_gap_lines'] == 2)
                printed = context.new_page()
                printed.set_viewport_size({'width': 1440, 'height': 4000})
                printed.goto(artifact.as_uri())
                printed.wait_for_function('window.__OMRS_RESULT && !document.getElementById("btnPrint").disabled')
                data = printed.evaluate('window.OMRS_DATA')
                records = data['answers'][0]['history']
                check('按答题时间倒序，保留零分与高分答错', [r['score'] for r in records] == [0, 4, 9, 8, 2, 7, 3, 6]
                      and not records[2]['correct'])
                check_history_order(printed, records, 'A4反馈区柱子、日期与无障碍说明均为左旧右新')
                edges = printed.evaluate('''() => {
                    const one = [{date: '2026-11-13', time: '21:00', score: 0, correct: false}];
                    const many = Array.from({length: 16}, (_, i) => ({
                        date: i < 2 ? '2026-01-01' : '2025-12-31', time: i === 0 ? '21:00' : '09:00',
                        score: i % 11, correct: i % 2 === 0,
                    }));
                    const inspect = records => {
                        const before = JSON.stringify(records);
                        Object.freeze(records); records.forEach(Object.freeze);
                        const a = OMRS_HISTORY(records), b = OMRS_HISTORY(records);
                        return {
                            stable: before === JSON.stringify(records) && a.outerHTML === b.outerHTML,
                            dates: [...a.querySelectorAll('.history-date')].map(e => e.textContent),
                            bars: [...a.querySelectorAll('g[data-date]')].map(g => [+g.dataset.score, g.dataset.correct]),
                            titles: [...a.querySelectorAll('title')].map(e => e.textContent),
                        };
                    };
                    const full = inspect(many);
                    OMRS_DATA.meta.history.scores = false;
                    OMRS_DATA.meta.history.dates = false;
                    const hidden = OMRS_HISTORY(many);
                    OMRS_DATA.meta.history.scores = true;
                    OMRS_DATA.meta.history.dates = true;
                    return {empty: OMRS_HISTORY([]) === null, one: inspect(one), full,
                        hidden: !hidden.querySelector('.history-date,.history-score') && hidden.querySelectorAll('g[data-date]').length === 16};
                }''')
                check('空历史无图，单条日期和零分保留', edges['empty'] and edges['one']['dates'] == ['11/13']
                      and edges['one']['bars'] == [[0, '0']] and edges['one']['stable'])
                check('16条跨年与同日记录保持时间顺序，重复绘图不改原数组', edges['full']['dates'] == ['2025/12/31', '2026/01/01']
                      and edges['full']['bars'] == [[i % 11, '1' if i % 2 == 0 else '0'] for i in reversed(range(16))]
                      and '09:00' in edges['full']['titles'][-2] and '21:00' in edges['full']['titles'][-1]
                      and edges['full']['stable'])
                check('隐藏日期与分数仍保留16根记录柱', edges['hidden'])
                check('没有历史的题不占位，历史仅在反馈区', printed.locator('#stage .review-history').count() == 3
                      and all(not q['history'] for q in data['questions']))
                check('图高不超过15mm，零分细条可见', printed.locator('.review-history').first.evaluate('(e) => e.getBoundingClientRect().height') <= 56.7
                      and printed.locator('[data-score="0"] rect').first.get_attribute('height') == '1.2')
                check('对错独立于分数着色，黑白有符号', printed.locator('.history-wrong[data-score="9"]').count() == 3
                      and printed.locator('.history-right[data-score="4"]').count() == 3
                      and '×' in printed.locator('.history-wrong').first.text_content())
                printed.locator('.page').first.screenshot(path=str(shots / 'export-feedback-page.png'))
                printed.locator('.q-head--history').first.screenshot(path=str(shots / 'export-history-detail.png'))
                pdf = printed.pdf(prefer_css_page_size=True, print_background=True)
                (shots / 'review-feedback.pdf').write_bytes(pdf)
                check('离线 A4 排版完整、PDF页数一致', not printed.evaluate('window.__OMRS_RESULT.errors.length')
                      and len(re.findall(rb'/Type /Page\b', pdf)) == printed.evaluate('window.__OMRS_RESULT.pages'))
                check('服务端 PDF 与 HTML 基准打印页数一致，题面和答案保留', pdf_pages(server_pdf) == pdf_pages(pdf)
                      and printed.locator('img[src^="data:image/svg+xml"]').count() == 2
                      and printed.locator('img[src^="data:image/png"]').count() >= 2
                      and printed.locator('.md-table').count() == 1 and printed.locator('.ans-text').count() == 3
                      and printed.locator('.q-head .no').all_text_contents() == ['第 1 题', '第 2 题', '第 3 题', '第 4 题'] * 2)
                printed.close()
                page.reload(wait_until='networkidle')
                page.wait_for_function('!!window.__omrs')
                page.click('#sch-tab-plans')
                page.click(f'.schd-plan[data-arg="{session["session_id"]}"]')
                page.click('[data-action="schedule.export"]')
                check('刷新恢复上次成功导出的 HTML 偏好', panel.locator('[name="variant"][value="a4"]').is_checked()
                      and panel.locator('#answers').is_checked() and panel.locator('#gap').input_value() == '2')
                panel.locator('[name="historyPosition"][value="question"] + span').click()
                panel.locator('[data-dialog-cancel]').first.click()
                page.wait_for_selector('#schedule-export-dialog', state='detached')
                page.click('[data-action="schedule.export"]')
                check('取消不覆盖上次成功设置', panel.locator('[name="historyPosition"][value="feedback"]').is_checked())
                page.route('**/api/export', lambda route: route.fulfill(status=400, content_type='application/json', body='{"msg":"合成导出失败"}'))
                panel.locator('[data-dialog-ok]').click()
                panel.locator('[role="alert"]').wait_for()
                check('失败留在面板，可修正重试', '合成导出失败' in panel.inner_text() and panel.locator('[data-dialog-ok]').is_enabled())
                page.unroute('**/api/export')
                panel.locator('[name="historyPosition"][value="question"] + span').click()
                panel.locator('[name="columns"][value="one"] + span').click()
                paper = panel.locator('.exd-paper')
                check('单栏示意只在左半页排题，提示右半页留白', paper.evaluate('''el => {
                    const content = el.querySelector('.exd-paper__text').getBoundingClientRect();
                    const width = el.clientWidth - parseFloat(getComputedStyle(el).paddingLeft) * 2;
                    return content.width / width < .5 && content.width / width > .4;
                }''') and '右半页留白' in panel.inner_text())
                for theme in ('light', 'dark'):
                    page.evaluate('(theme) => { document.documentElement.dataset.theme = theme; }', theme)
                    panel.locator('.ui-dialog__panel').screenshot(path=str(shots / f'export-single-dialog-{theme}.png'))
                page.evaluate("document.documentElement.dataset.theme = 'light'")
                panel.locator('#answers').uncheck()
                with page.expect_download() as pending:
                    panel.locator('[data-dialog-ok]').click()
                artifact = shots / 'review-question.html'
                pending.value.save_as(str(artifact))
                page.wait_for_selector('#schedule-export-dialog', state='detached')
                printed = context.new_page()
                printed.goto(artifact.as_uri())
                printed.wait_for_function('window.__OMRS_RESULT && !document.getElementById("btnPrint").disabled')
                check('切换题目区与单栏后实际导出同步', printed.locator('.page.single').count() > 0
                      and printed.evaluate('OMRS_DATA.questions[0].history.length') == 8
                      and printed.evaluate('OMRS_DATA.answers.every(a => !a.history.length && !a.blocks.length)'))
                check('单栏下载件每页仅有左栏，题图不会撑满整页', printed.locator('.page').evaluate_all('''pages => pages.every(page => {
                    const cols = page.querySelectorAll('.col');
                    const col = cols[0].getBoundingClientRect();
                    const paper = page.getBoundingClientRect();
                    return cols.length === 1 && col.right < paper.left + paper.width / 2
                        && [...page.querySelectorAll('.slice img')].every(img => img.getBoundingClientRect().right <= col.right + .03);
                })'''))
                check_history_order(printed, records, 'A4题目区实际显示左旧右新')
                printed.locator('.page').first.screenshot(path=str(shots / 'export-question-page.png'))
                printed.close()
                # 从全库入口打开同一套设置，跨入口记忆，屏幕版不污染纸面答案开关。
                page.click('.schd-top [data-arg="export"]')
                page.click('[data-action="schedule.xaddFiltered"]')
                page.click('[data-action="schedule.xexport"]')
                check('全库导出共用上次参数', panel.locator('[name="columns"][value="one"]').is_checked()
                      and panel.locator('[name="historyPosition"][value="question"]').is_checked())
                panel.locator('[name="variant"][value="screen"] + span').click()
                check('屏幕版强制答案并禁用纸面选项', panel.locator('#answers').is_checked() and panel.locator('#answers').is_disabled()
                      and panel.locator('#gap').is_disabled())
                with page.expect_download() as pending:
                    panel.locator('[data-dialog-ok]').click()
                artifact = shots / 'review-screen.html'
                pending.value.save_as(str(artifact))
                page.wait_for_selector('#schedule-export-dialog', state='detached')
                screen = context.new_page()
                screen.goto(artifact.as_uri())
                check('屏幕版离线显示同一历史图', screen.locator('.review-history').count() == 3)
                check_history_order(screen, records, '屏幕版实际显示左旧右新')
                screen.close()
                page.click('[data-action="schedule.xexport"]')
                panel.locator('[name="variant"][value="pdf"] + span').click()
                page.route('**/api/export', lambda route: route.fulfill(status=503, json={'msg': '服务端 Chromium 无法启动'}))
                panel.locator('[data-dialog-ok]').click()
                panel.locator('[role="alert"]').wait_for()
                check('PDF 失败保留单栏、选题和上次成功的 HTML 格式', 'Chromium 无法启动' in panel.inner_text()
                      and panel.locator('[name="columns"][value="one"]').is_checked()
                      and page.evaluate("JSON.parse(localStorage.getItem('omrs-export-options-v1')).variant") == 'screen')
                page.unroute('**/api/export')
                with page.expect_download() as pending:
                    panel.locator('[data-dialog-ok]').click()
                all_pdf = shots / 'server-library-a4.pdf'
                pending.value.save_as(str(all_pdf))
                panel.wait_for(state='detached')
                check('全题库导出重试后直接下载单栏 PDF，使用稳定题目身份', pdf_pages(all_pdf.read_bytes())
                      and pending.value.suggested_filename.endswith('-a4.pdf') and requests[-1]['format'] == 'pdf'
                      and requests[-1]['a4_two_columns'] is False
                      and {ref['question_id'] for ref in requests[-1]['question_refs']} == {q['question_id'] for q in questions})
                page.click('[data-action="schedule.xexport"]')
                panel.locator('[name="variant"][value="a4"] + span').click()
                panel.locator('[data-export-reset]').click()
                check('恢复默认选择 A4 PDF', panel.locator('[name="variant"][value="pdf"]').is_checked()
                      and panel.locator('[name="columns"][value="two"]').is_checked())
                panel.locator('[data-dialog-cancel]').first.click()
                panel.wait_for(state='detached')
                oversized = create_question(str(vault), '数学', '超高公式', 5, question_text=r'$$\rule{1em}{1300px}$$')
                response = context.request.post(base + '/api/export', data={'format': 'pdf', 'uids': [oversized['uid']]})
                check('PDF 排版失败返回具体错误且没有附件', response.status == 422
                      and response.json()['code'] == 'pdf_layout' and '超出 A4 栏高' in response.json()['msg']
                      and 'content-disposition' not in response.headers)
                # 手机与深浅主题实际打开面板，审核滚动、触控目标和横向溢出。
                for width in (320, 390, 1440):
                    page.set_viewport_size({'width': width, 'height': 844 if width < 760 else 1000})
                    for theme in ('light', 'dark'):
                        page.evaluate('(theme) => { document.documentElement.dataset.theme = theme; }', theme)
                        page.click('[data-action="schedule.xexport"]')
                        panel.locator('[name="variant"][value="pdf"] + span').click()
                        panel.locator('summary').click()
                        audit = panel.evaluate('''el => ({
                            overflow: el.querySelector('.ui-dialog__panel').scrollWidth > el.querySelector('.ui-dialog__panel').clientWidth + 1,
                            inline: el.querySelectorAll('[style],[onclick]').length,
                            small: [...el.querySelectorAll('button,summary,.ui-segmented__label')].filter(e => e.offsetParent && e.getBoundingClientRect().height < (innerWidth < 760 ? 39 : 27)).length,
                        })''')
                        check(f'{width}px {theme} 无横向溢出、行内样式或过小控件', not audit['overflow'] and not audit['inline'] and not audit['small'])
                        panel.locator('.ui-dialog__panel').screenshot(path=str(shots / f'export-dialog-{width}-{theme}.png'))
                        panel.locator('[data-dialog-cancel]').first.click()
                        page.wait_for_selector('#schedule-export-dialog', state='detached')
                check('页面脚本错误为零', not errors)
                context.close()
                if not os.environ.get('OMRS_TEST_CDP_URL'):
                    browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=10)
    print(f'{checks} 项通过；截图与离线文件：{shots}', flush=True)


if __name__ == '__main__':
    main()
