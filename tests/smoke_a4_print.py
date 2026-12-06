"""A4 导出的真实 Chromium/PDF 回归，仅使用合成题目。"""
from pathlib import Path
import base64
import re
import tempfile
import unittest

from playwright.sync_api import sync_playwright

from omrs.boards import create_board
from omrs.creation import create_question
from omrs.exporting import _build_html, _text_to_blocks, export_board_html
from omrs.question_svg import inspect
from tests.test_question_svg import diagram
from tests.browser_runtime import launch_chromium
from tests.smoke_board_print import _tall_figure


DIAGNOSTICS = """() => ({
  overflow: [...document.querySelectorAll('.col')].flatMap(col => {
    const bottom = col.getBoundingClientRect().bottom;
    return [...col.children].filter(node => node.getBoundingClientRect().bottom > bottom + .03)
      .map(node => ({text: node.textContent.slice(0, 40), excess: node.getBoundingClientRect().bottom - bottom}));
  }),
  fonts: [...document.fonts].filter(font => font.family.includes('OMRS Print')).map(font => font.status),
  heads: [...document.querySelectorAll('.q-head .no')].map(node => node.textContent),
  options: [...document.querySelectorAll('.q-text')].map(node => node.textContent).filter(text => /^D_MARK_/.test(text)),
  katex: document.querySelectorAll('.katex').length
})"""
PLACEMENT = "JSON.stringify([...document.querySelectorAll('.col')].map(col => [...col.children].map(node => node.textContent)))"


def fixture(two_columns=True):
    questions = []
    for idx in range(1, 25):
        questions.append({
            "idx": idx, "uid": f"synthetic-{idx}", "subject": "化学", "category": "离子反应",
            "difficulty": 5, "tags": "合成打印夹具，溶液与离子方程式", "labels": [], "notes": {},
            "blocks": [{"t": "txt", "text": "请判断下列反应。" + "结合溶液性质分析实验现象。" * 8},
                       {"t": "txt", "text": r"$H^+ + OH^- = H_2O$，选择正确的离子方程式。"},
                       *[{"t": "txt", "text": f"{option}_MARK_{idx}：合成选项。"} for option in "ABCD"]],
        })
    return {"meta": {"title": "A4 打印回归", "a4_two_columns": two_columns, "question_gap_lines": 1},
            "questions": questions, "answers": [], "feedback": []}


def svg_fixture():
    data = fixture()
    raw = diagram(size=13.5)
    image = {"src": "data:image/svg+xml;base64," + base64.b64encode(raw).decode(), "svg": inspect(raw)}
    data["questions"][2]["blocks"].append({"t": "img", "img": image})
    return data


class A4PrintSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runtime = sync_playwright().start()
        cls.browser = launch_chromium(cls.runtime)

    @classmethod
    def tearDownClass(cls):
        # CDP 模式只关闭自己创建的上下文。
        cls.runtime.stop()

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(prefix="omrs-a4-test-")
        self.context = self.browser.new_context(viewport={"width": 1000, "height": 1000})
        self.page = self.context.new_page()
        self.errors, self.network = [], []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.on("request", lambda req: self.network.append(req.url) if req.url.startswith(("http:", "https:")) else None)

    def tearDown(self):
        self.context.close()
        self.folder.cleanup()

    def load(self, data):
        # 显式 screen 模拟会让 Chromium 连 PDF 也采用屏幕的工具栏/页间距。
        # 清除上个子用例的模拟，恢复浏览器正常的打印媒体切换。
        self.page.emulate_media(media=None)
        path = Path(self.folder.name) / "export.html"
        path.write_text(_build_html(data, "a4"), encoding="utf-8")
        self.page.goto(path.as_uri())
        self.page.wait_for_function("window.__OMRS_RESULT?.errors?.length || !document.getElementById('btnPrint').disabled")

    def assert_complete(self):
        result = self.page.evaluate("window.__OMRS_RESULT")
        diag = self.page.evaluate(DIAGNOSTICS)
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["warnings"], [])
        self.assertEqual(diag["overflow"], [])
        self.assertEqual(diag["heads"], [f"第 {idx} 题" for idx in range(1, 25)])
        self.assertEqual(diag["options"], [f"D_MARK_{idx}：合成选项。" for idx in range(1, 25)])
        self.assertGreater(diag["katex"], 0)
        self.assertIn("loaded", diag["fonts"])
        self.assertNotIn("error", diag["fonts"])
        self.assertEqual(self.errors, [])
        self.assertEqual(self.network, [])
        return result["pages"]

    def test_double_column_offline_pdf_and_print_metric_change(self):
        self.check_column_mode(True)

    def test_single_column_offline_pdf_and_print_metric_change(self):
        self.check_column_mode(False)

    def test_single_column_keeps_double_column_width_and_right_side_blank(self):
        """单栏只占双栏的左栏，题图和反馈也不能伸进右半页。"""
        self.load(fixture())
        column_width = self.page.locator('.col').first.evaluate('el => el.getBoundingClientRect().width')
        data = fixture(False)
        image = {"src": "data:image/png;base64," + base64.b64encode(_tall_figure(height=2400)).decode()}
        data['questions'][0]['blocks'].append({'t': 'img', 'img': image})
        data['answers'] = [{'idx': 1, 'uid': 'synthetic-1', 'notes': {},
                            'blocks': [{'t': 'txt', 'text': '核对答案与解析。'}, {'t': 'img', 'img': image}]}]
        self.load(data)
        for media in ('screen', 'print'):
            with self.subTest(media=media):
                self.page.emulate_media(media=media)
                self.page.wait_for_function("document.documentElement.dataset.omrsLayoutReady === 'ready'")
                self.assertEqual(self.page.evaluate('window.__OMRS_RESULT.errors'), [])
                pages = self.page.locator('.page.single')
                self.assertGreater(pages.count(), 1)
                self.assertEqual(self.page.locator('.col').count(), pages.count())
                geometry = pages.evaluate_all('''pages => pages.map(page => {
                    const inner = page.querySelector('.page-inner').getBoundingClientRect();
                    const col = page.querySelector('.col').getBoundingClientRect();
                    return {width: col.width, left: col.left - inner.left, blank: inner.right - col.right,
                        contentRight: Math.max(...[...page.querySelectorAll('.col > *, .slice img')]
                            .map(el => el.getBoundingClientRect().right - col.left))};
                })''')
                for item in geometry:
                    self.assertAlmostEqual(item['width'], column_width, delta=.03)
                    self.assertAlmostEqual(item['left'], 0, delta=.03)
                    self.assertGreater(item['blank'], column_width)
                    self.assertLessEqual(item['contentRight'], column_width + .03)
                self.assertEqual(self.page.evaluate(DIAGNOSTICS)['overflow'], [])
                self.assertEqual(self.page.locator('.q-head .no').all_text_contents(),
                                 [f'第 {idx} 题' for idx in range(1, 25)] + ['第 1 题'])
                self.assertEqual(self.page.locator('.ans-text').inner_text(), '核对答案与解析。')
        pdf = self.page.pdf(prefer_css_page_size=True, print_background=True)
        self.assertEqual(len(re.findall(rb'/Type /Page\b', pdf)), self.page.evaluate('window.__OMRS_RESULT.pages'))
        self.assertEqual(self.errors, [])
        self.assertEqual(self.network, [])

    def check_column_mode(self, two_columns):
        self.load(fixture(two_columns))
        initial = self.assert_complete()
        pdf = self.page.pdf(prefer_css_page_size=True, print_background=True)
        self.assertEqual(len(re.findall(rb"/Type /Page\b", pdf)), initial)
        self.assertEqual(self.assert_complete(), initial)
        placement = self.page.evaluate(PLACEMENT)
        self.page.add_style_tag(content="@media print{.q-head .meta{line-height:34px}.q-head .tags{line-height:30px}}")
        self.page.emulate_media(media="print")
        self.page.wait_for_function("old => " + PLACEMENT + " !== old", arg=placement)
        # 额外行高必须触发重新分页，所有 D 选项仍保留并且没有栏底溢出。
        printed = self.assert_complete()
        self.assertGreaterEqual(printed, initial)
        pdf = self.page.pdf(prefer_css_page_size=True)
        self.assertEqual(len(re.findall(rb"/Type /Page\b", pdf)), printed)
        self.page.emulate_media(media="screen")
        self.page.wait_for_function("old => " + PLACEMENT + " === old", arg=placement)
        self.assertEqual(self.assert_complete(), initial)


    def test_resize_revalidates_changed_geometry(self):
        self.load(fixture())
        initial = self.assert_complete()
        placement = self.page.evaluate(PLACEMENT)
        self.page.add_style_tag(content=".q-head .meta{line-height:40px}.q-head .tags{line-height:35px}")
        self.page.set_viewport_size({"width": 780, "height": 900})
        self.page.wait_for_function("old => " + PLACEMENT + " !== old", arg=placement)
        self.assertGreaterEqual(self.assert_complete(), initial)

    def test_svg_keeps_its_layout_width_when_print_view_is_scaled(self):
        self.load(svg_fixture())
        pages = self.assert_complete()
        placement = self.page.evaluate(PLACEMENT)
        image = self.page.locator(".slice img")
        self.page.add_style_tag(content="@media print { html { zoom: .8; } }")
        self.page.evaluate("window.__beforePrintLayout = window.__OMRS_RESULT")
        self.page.emulate_media(media="print")
        self.page.wait_for_function("window.__OMRS_RESULT !== window.__beforePrintLayout")
        self.assertEqual(self.assert_complete(), pages)
        self.assertEqual(self.page.evaluate(PLACEMENT), placement)
        self.assertEqual(image.count(), 1)
        self.assertAlmostEqual(image.evaluate("img => parseFloat(getComputedStyle(img).width)"), 90 * 96 / 25.4, delta=.05)
        self.assertAlmostEqual(image.evaluate("img => img.getBoundingClientRect().width"), .8 * 90 * 96 / 25.4, delta=.05)
        pdf = self.page.pdf(prefer_css_page_size=True)
        self.assertEqual(len(re.findall(rb"/Type /Page\b", pdf)), pages)
        self.page.emulate_media(media="screen")
        self.assertEqual(self.assert_complete(), pages)

    def test_svg_reports_a_genuinely_narrow_column(self):
        self.load(svg_fixture())
        self.page.add_style_tag(content="@media print { .col { width: 260px; } }")
        self.page.emulate_media(media="print")
        self.page.wait_for_function("window.__OMRS_RESULT.errors.length")
        self.assertIn("当前栏宽下过小", self.page.evaluate("window.__OMRS_RESULT.errors[0]"))
        self.assertTrue(self.page.locator("#btnPrint").is_disabled())
        self.assertEqual(self.page.locator(".page").count(), 0)

    def test_tables_keep_every_column_visible_in_screen_and_print(self):
        """多列表格不能把末列挤成零宽、逐字换行后撑高整表。"""
        headers = ["时刻", "A 球位移 $s_A$", "B 球净下降位移 $s_B$",
                   "相对追回距离 $s_A-s_B$", "B 球状态", "说明"]
        rows = [[f"${n}t$", f"${n*n}h$", "$h$" if n % 2 else "$0$",
                 f"${n*n-n%2}h$", "落地、反弹" if n % 2 else "最高点", "合成数据"]
                for n in range(9)]
        for mode in ("a4-double", "a4-single", "board"):
            for columns in range(1, 7):
                with self.subTest(mode=mode, columns=columns):
                    source = "\n".join("| " + " | ".join(row[:columns]) + " |"
                                       for row in [headers, ["---"] * len(headers), *rows])
                    if mode == "board":
                        with tempfile.TemporaryDirectory(prefix="omrs-table-vault-") as vault:
                            question = create_question(vault, subject="物理", category="合成测试", difficulty=5,
                                                       question_text=source, answer_text=source)
                            board = create_board(vault, "表格回归", [question["uid"]])
                            html = export_board_html(vault, board["id"], include_answers=True)
                        path = Path(self.folder.name) / "board.html"
                        path.write_bytes(html)
                        self.page.emulate_media(media=None)
                        self.page.goto(path.as_uri())
                        self.page.wait_for_function("document.documentElement.dataset.omrsLayoutReady === '1'")
                        self.assertEqual(self.page.evaluate("window.OMRS_LAYOUT.warnings"), [])
                    else:
                        data = fixture(mode == "a4-double")
                        question = {**data["questions"][0], "blocks": _text_to_blocks(self.folder.name, source)}
                        data.update(questions=[question], answers=[question])
                        self.load(data)
                        self.assertEqual(self.page.evaluate("window.__OMRS_RESULT.errors"), [])
                    for media in ("screen", "print"):
                        self.page.emulate_media(media=media)
                        tables = self.page.evaluate("""() => [...document.querySelectorAll('.md-table')].map(table => {
                          const wrap = table.parentElement.getBoundingClientRect();
                          return {height: table.getBoundingClientRect().height,
                            rows: [...table.rows].map(row => [...row.cells].map(cell => {
                              const r = cell.getBoundingClientRect();
                              return {width: r.width, clipped: r.left < wrap.left - 1 || r.right > wrap.right + 1,
                                overflow: cell.scrollWidth > cell.clientWidth + 1};
                            }))};
                        })""")
                        self.assertEqual(len(tables), 2, media)
                        for table in tables:
                            self.assertLess(table["height"], 300, (media, table))
                            self.assertEqual(len(table["rows"]), 10)
                            for cells in table["rows"]:
                                self.assertEqual(len(cells), columns)
                                for cell in cells:
                                    self.assertGreater(cell["width"], 20, (media, cell))
                                    self.assertFalse(cell["clipped"] or cell["overflow"], (media, cell))
                    self.assertEqual(self.errors, [])
                    self.assertEqual(self.network, [])

    def test_oversized_formula_reports_failure_instead_of_clipping(self):
        data = fixture()
        data["questions"][0]["blocks"] = [{"t": "txt", "text": r"$$\rule{1em}{1300px}$$"}]
        self.load(data)
        result = self.page.evaluate("window.__OMRS_RESULT")
        self.assertEqual(result["pages"], 0)
        self.assertIn("超出 A4 栏高", result["errors"][0])
        self.assertTrue(self.page.locator("#btnPrint").is_disabled())
        self.assertEqual(self.page.locator(".page").count(), 0)
        self.page.emulate_media(media="print")
        self.assertTrue(self.page.locator(".layout-error").is_visible())

    def test_history_remains_complete_across_columns_and_print_media(self):
        records = [{"date": f"2026-11-{28 - i:02}", "score": i % 11, "correct": i % 3 != 0} for i in range(16)]
        for two_columns, count in ((True, 8), (True, 16), (False, 16)):
            with self.subTest(two_columns=two_columns, count=count):
                data = fixture(two_columns)
                data["meta"]["history"] = {"position": "question", "scores": True, "dates": True}
                for question in data["questions"]:
                    question["history"] = records[:count]
                self.load(data)
                self.assert_complete()
                for media in ("screen", "print"):
                    self.page.emulate_media(media=media)
                    shapes = self.page.evaluate("""() => [...document.querySelectorAll('#stage .review-history')].map(e => {
                      const box = e.getBoundingClientRect(), col = e.closest('.col').getBoundingClientRect();
                      const chart = e.querySelector('svg').getBoundingClientRect();
                      return { height: box.height, bars: e.querySelectorAll('rect').length,
                        bottom: box.bottom <= col.bottom + .03, right: chart.right <= col.right + .03,
                        readable: chart.width >= Number(e.querySelector('svg').getAttribute('width')) - 1 };
                    })""")
                    self.assertEqual(len(shapes), 24)
                    for shape in shapes:
                        self.assertEqual(shape['bars'], count)
                        self.assertLessEqual(shape['height'], 56.7)
                        self.assertTrue(shape['bottom'] and shape['right'] and shape['readable'], shape)
                pdf = self.page.pdf(prefer_css_page_size=True, print_background=False)
                self.assertEqual(len(re.findall(rb'/Type /Page\b', pdf)), self.page.evaluate('window.__OMRS_RESULT.pages'))
                self.assertEqual(self.errors, [])
                self.assertEqual(self.network, [])

    def test_feedback_history_without_answers_and_hidden_labels(self):
        data = fixture()
        data['questions'] = data['questions'][:2]
        data['meta']['history'] = {'position': 'feedback', 'scores': False, 'dates': False}
        data['answers'] = [{'idx': 1, 'uid': 'synthetic-1', 'blocks': [], 'notes': {},
                            'history': [{'date': '2026-11-13', 'score': 0, 'correct': False}]}]
        self.load(data)
        self.assertEqual(self.page.evaluate('window.__OMRS_RESULT.errors'), [])
        self.assertEqual(self.page.locator('#stage .review-history').count(), 1)
        self.assertIn('二、反馈区', self.page.locator('#stage').inner_text())
        self.assertEqual(self.page.locator('.history-date,.history-score,.ans-empty').count(), 0)
        self.assertEqual(self.page.locator('.history-verdict').text_content(), '×')

    def test_keyboard_print_while_loading_shows_pending_message(self):
        self.page.add_init_script("window.requestAnimationFrame = callback => window.__resumeFrame = callback")
        path = Path(self.folder.name) / "loading.html"
        path.write_text(_build_html(fixture(), "a4"), encoding="utf-8")
        self.page.goto(path.as_uri())
        self.assertTrue(self.page.locator("#btnPrint").is_disabled())
        self.page.emulate_media(media="print")
        self.page.wait_for_function("document.body.classList.contains('print-pending')", polling=50)
        text = self.page.evaluate("getComputedStyle(document.body, '::before').content")
        self.assertIn("等待页面排版完成", text)
        self.assertEqual(self.page.locator(".page:visible").count(), 0)


if __name__ == "__main__":
    unittest.main()
