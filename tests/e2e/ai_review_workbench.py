"""审核工作台：MCP 整图直接框选、连续框选轮换、缩放、逐字段不采纳、就地修订、自动下一项、快捷键与侧栏偏好。

真实临时 Vault、随机端口与 Chromium；不连生产端口，不读真实错题。
"""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
if sys.path and Path(sys.path[0]).resolve() == Path(__file__).resolve().parent:
    sys.path.pop(0)
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from e2e_navigation import edit_draft, edit_operation
from browser_runtime import launch_chromium, open_app
from omrs import creation, drafts
from omrs.mcp.keys import create_key
from omrs.mcp.question_write import propose
import importlib.util

spec = importlib.util.spec_from_file_location('review_support', ROOT / 'tests/e2e/drafts.py')
support = importlib.util.module_from_spec(spec)
spec.loader.exec_module(support)


def page_photo(title):
    """合成整页练习册照片：两道题与各自解析，竖版 1200×1700。"""
    from PIL import Image, ImageDraw, ImageFont
    image = Image.new('RGB', (1200, 1700), '#f4f1ea')
    draw = ImageDraw.Draw(image)
    path = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
    font = ImageFont.truetype(path, 36) if os.path.exists(path) else ImageFont.load_default()
    draw.text((80, 60), title, fill='#222', font=font)
    for index, top in enumerate((160, 900)):
        draw.rectangle((70, top, 1130, top + 330), outline='#999', width=3)
        draw.text((90, top + 20), f'{index + 1}. Question body', fill='#111', font=font)
        draw.rectangle((70, top + 380, 1130, top + 620), outline='#c9a', width=3)
        draw.text((90, top + 400), 'Solution', fill='#733', font=font)
    out = io.BytesIO()
    image.save(out, 'JPEG', quality=85)
    return out.getvalue()


def question_file(vault, question):
    path = Path(vault, question['file_path'])
    return path if path.exists() else Path(vault, '错题', question['file_path'])


def seed(vault):
    key = create_key(vault, '工作台测试', ['omrs:read', 'draft:create', 'question:propose'])
    conv = 'workbench-conv'
    photo = drafts.add_image(vault, 'data:image/jpeg;base64,' + base64.b64encode(page_photo('Chapter 3')).decode(), conv, 'run')
    sha = photo['sha256']

    def mcp(name, blocks, category):
        return drafts.create_draft(vault, {'subject': '数学', 'category': category, 'difficulty': 4, 'source_images': [sha], 'blocks': blocks},
                                   {'conversation_id': conv, 'run_id': 'run', 'tool_call_id': name, 'source_channel': 'mcp',
                                    'source_key_id': key['key_id'], 'source_request_id': name,
                                    'content_hash': hashlib.sha256(name.encode()).hexdigest()})
    both = mcp('both', [{'section': '题目', 'kind': 'text', 'text': '求通项。'}, {'section': '题目', 'kind': 'image', 'image_sha': sha},
                        {'section': '答案', 'kind': 'image', 'image_sha': sha}], '数列')
    single = mcp('single', [{'section': '题目', 'kind': 'text', 'text': '求最小值。'}, {'section': '题目', 'kind': 'image', 'image_sha': sha, 'note': '原题照片'},
                            {'section': '答案', 'kind': 'text', 'text': '最小值为 $-1$。'}], '函数')
    questions = []
    for category, text, answer in (('三角', '已知 $\\sin\\alpha=\\frac35$，求 $\\cos\\alpha$。', '$\\frac45$'),
                                   ('几何', '正方体棱长为 2，求体对角线长。', '$2\\sqrt3$'),
                                   ('概率', '掷两枚骰子，点数和为 7 的概率。', '$\\frac16$')):
        question = creation.create_question(vault, '数学', category, 5, question_text=text, answer_text=answer)
        questions.append((question, hashlib.sha256(question_file(vault, question).read_text().encode()).hexdigest()))
    (trig, trig_hash), (geo, geo_hash), (prob, prob_hash) = questions
    ops = [propose(vault, key['key_id'], 'trig', trig['uid'], trig['question_id'], trig_hash,
                   {'answer_text': '第二象限 $\\cos\\alpha<0$，所以 $\\cos\\alpha=-\\frac45$。', 'note': 'AI 备注不应写入', 'difficulty': 6}, reason='答案符号'),
           propose(vault, key['key_id'], 'geo', geo['uid'], geo['question_id'], geo_hash, {'answer_text': '体对角线为 $2\\sqrt3$。'}, reason='补充过程'),
           propose(vault, key['key_id'], 'prob', prob['uid'], prob['question_id'], prob_hash, {'question_text': '同时掷两枚均匀骰子，求点数之和为 7 的概率。'}, reason='补全题干')]
    return {'both': both, 'single': single, 'trig': trig, 'geo': geo, 'prob': prob, 'ops': ops}


def go(page, base, route):
    """同页只改查询参数不会重新挂载，先离开再进入，模拟从助手卡片或链接打开。"""
    page.goto('about:blank')
    open_app(page, base, route)


def drag(page, start, end):
    stage = page.locator('#drf-stage-img')
    stage.scroll_into_view_if_needed()
    box = stage.bounding_box()
    page.mouse.move(box['x'] + box['width'] * start[0], box['y'] + box['height'] * start[1])
    page.mouse.down()
    page.mouse.move(box['x'] + box['width'] * end[0], box['y'] + box['height'] * end[1], steps=8)
    page.mouse.up()
    page.wait_for_timeout(150)


def run(page, base, vault, data, shots, check):
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    image_ready = """() => { const img = document.querySelector('#drf-stage-src'); return img?.complete && img.naturalWidth && img.getBoundingClientRect().height > 200; }"""

    # 1. 布局与缩放：桌面草稿原图区占满剩余高度，整页、适宽与放大三档。
    open_app(page, base, 'ai-review?draft=' + data['single']['id'])
    check('新题先给只读对照，不出现编辑控件', page.locator('.arv-focus-item').is_visible() and not page.locator('.drf-canvas').count())
    edit_draft(page, data['single']['id'])
    page.wait_for_function(image_ready)
    wrap = page.locator('.drf-canvas-wrap').bounding_box()
    image = page.locator('#drf-stage-src').bounding_box()
    check('1440×900 原图区高度不少于 420px', wrap['height'] >= 420)
    check('整页模式完整显示整张照片', image['height'] <= wrap['height'] and image['width'] <= wrap['width'] and image['height'] > 400)
    check('缩放读数在图片加载后更新', page.locator('#drf-canvas-zoom').inner_text().strip() not in ('', '0%'))
    page.locator('[data-action="ai-review.draftZoom"][data-arg="width"]').click()
    page.wait_for_timeout(100)
    check('适宽模式图片铺满原图区宽度', abs(page.locator('#drf-stage-src').bounding_box()['width'] - page.locator('.drf-canvas-wrap').evaluate('el => el.clientWidth') ) < 40)
    page.locator('[data-action="ai-review.draftZoom"][data-arg="zoom"]').click()
    page.wait_for_timeout(100)
    check('放大模式可横向滚动原图', page.locator('.drf-canvas-wrap').evaluate('el => el.scrollWidth > el.clientWidth + 100'))
    page.locator('[data-action="ai-review.draftZoom"][data-arg="fit"]').click()
    page.reload(); edit_draft(page, data['single']['id']); page.wait_for_function(image_ready)
    check('缩放偏好刷新后保留', page.locator('[data-action="ai-review.draftZoom"][data-arg="fit"]').get_attribute('aria-pressed') == 'true')
    page.screenshot(path=str(shots / 'draft-fit.png'))

    # 2. MCP 整图块：直接在图上拖动即替换为局部框。
    chips = page.locator('[data-action="ai-review.draftCanvasBlock"]')
    check('MCP 整图块显示为「整图」目标', chips.count() == 1 and '整图' in chips.first.inner_text())
    drag(page, (.08, .08), (.92, .30))
    check('拖动后整图块改为已框且正文出现裁图预览', '已框' in chips.first.inner_text()
          and page.locator('.drf-review-question canvas[data-draft-crop]').count() == 1)
    check('整图框不再拦截指针、改为人工范围', '未保存' in page.locator('.drf-detail h2').inner_text())
    # 3. 没有待框目标时拖动新增题目配图；过小的误触不新增。
    drag(page, (.5, .5), (.505, .505))
    check('误触小框不新增配图块', chips.count() == 1)
    drag(page, (.08, .55), (.92, .75))
    check('全部框好后再拖动新增一张题目配图', chips.count() == 2 and page.locator('.drf-review-question canvas[data-draft-crop]').count() == 2)
    page.locator('[data-action="ai-review.draftNewBox"][data-arg="答案"]').click()
    check('「+ 答案配图」按下后提示新增答案配图', '答案配图' in page.locator('.drf-canvas-foot [role=status]').inner_text())
    drag(page, (.08, .78), (.92, .95))
    check('新增答案配图进入答案栏', page.locator('.drf-review-answer canvas[data-draft-crop]').count() == 1)
    page.locator('[data-action="ai-review.draftCanvasBlock"]').nth(1).click()
    page.locator('body').press('Delete')
    check('Delete 删除当前选中框', '待框' in page.locator('[data-action="ai-review.draftCanvasBlock"]').nth(1).inner_text())
    page.locator('[data-action="ai-review.draftCanvasBlock"]').nth(1).click()
    drag(page, (.1, .56), (.9, .74))
    page.screenshot(path=str(shots / 'draft-cropped.png'))
    with page.expect_response('**/api/drafts/commit') as response:
        page.locator('[data-action="ai-review.draftCommit"]').click()
    done = support.api(base, '/api/drafts/item?id=' + data['single']['id'])['draft']
    boxes = [row['box'] for row in done['blocks'] if row['kind'] == 'image']
    check('入库成功且三张配图均为局部裁图', response.value.ok and done['status'] == 'done' and len(boxes) == 3
          and all(box and not (box['x'] == 0 and box['y'] == 0 and box['w'] == 1 and box['h'] == 1) for box in boxes))

    # 4. 题目、答案两个整图块：连续两次拖动依次替换。
    page.wait_for_function(f"() => document.querySelector('.drf-detail')?.dataset.draftId?.includes('{data['both']['id']}')")
    check('处理下一题时回到只读对照', page.locator('.arv-focus-item').is_visible())
    edit_draft(page, data['both']['id'])
    page.wait_for_function(image_ready)
    drag(page, (.06, .08), (.94, .30))
    drag(page, (.06, .32), (.94, .48))
    names = page.locator('[data-action="ai-review.draftCanvasBlock"]').all_inner_texts()
    check('连续两次拖动依次框出题目与答案', len(names) == 2 and all('已框' in name for name in names)
          and page.locator('.drf-review-answer canvas[data-draft-crop]').count() == 1)
    page.locator('[data-action="ai-review.draftSave"]').click()
    page.wait_for_function("() => !document.querySelector('.drf-detail h2')?.textContent.includes('未保存')")
    saved = support.api(base, '/api/drafts/item?id=' + data['both']['id'])['draft']
    question_box = next(row for row in saved['blocks'] if row['kind'] == 'image' and row['section'] == '题目')['box']
    answer_box = next(row for row in saved['blocks'] if row['kind'] == 'image' and row['section'] == '答案')['box']
    check('暂存后题目框在答案框上方且来源为人工', question_box['y'] < answer_box['y']
          and all(row['box_origin'] == 'manual' for row in saved['blocks'] if row['kind'] == 'image'))

    # 5. 正式修改：逐字段不采纳 + 保存并同意，核对正式题目文件。
    trig_op = data['ops'][0]['operation_id']
    go(page, base, 'ai-review?operation=' + trig_op)
    page.locator('.arv-pair').first.wait_for()
    check('改动直接标在原来与改成两栏', page.locator('.arv-pane').count() >= 2 and page.locator('.arv-change').count() == 0
          and '5' in page.locator('.arv-fact del').all_inner_texts())
    edit_operation(page)
    check('三个改动字段各自成卡', page.locator('.arv-change').count() == 3)
    check('整段重写的答案回退为左右对照', page.locator('.arv-change[data-field="answer_text"] .arv-diff').count() == 1)
    check('数值字段显示前后值', '5' in page.locator('.arv-change[data-field="difficulty"] .arv-scalar').inner_text())
    page.locator('[data-action="ai-review.fieldReject"][data-arg="note"]').click()
    check('不采纳后卡片标为保持原值', page.locator('.arv-change[data-field="note"]').get_attribute('data-state') == 'kept')
    approve = page.locator('[data-action="ai-review.approve"]')
    check('有本地修订时主按钮为保存并同意', '保存并' in approve.inner_text())
    before = question_file(vault, data['trig']).read_text()
    approve.click()
    page.wait_for_function(f"() => !location.hash.includes('{trig_op}')")
    after = question_file(vault, data['trig']).read_text()
    check('同意后答案与难度写入、被拒字段不写入', '-\\frac45' in after and 'AI 备注不应写入' not in after and before != after)
    check('处理后自动打开下一项', page.locator('.arv-detail h2').first.inner_text().strip() != '' and trig_op not in page.url)

    # 6. 就地修订后同意。
    geo_op = data['ops'][1]['operation_id']
    go(page, base, 'ai-review?operation=' + geo_op)
    edit_operation(page)
    page.locator('.arv-change[data-field="answer_text"] textarea').fill('人工修订：体对角线 $=\\sqrt{2^2+2^2+2^2}=2\\sqrt3$。')
    check('就地修订显示为已人工修改', page.locator('.arv-change[data-field="answer_text"]').get_attribute('data-state') == 'local')
    page.locator('[data-action="ai-review.approve"]').click()
    page.wait_for_function(f"() => !location.hash.includes('{geo_op}')")
    check('就地修订的内容写入正式题目', '人工修订：体对角线' in question_file(vault, data['geo']).read_text())

    # 7. 快捷键：R 拒绝（仍需确认），J/K 切换。
    prob_op = data['ops'][2]['operation_id']
    go(page, base, 'ai-review?operation=' + prob_op)
    page.locator('.arv-pair').first.wait_for()
    check('小幅改写的题干给出行内差异', page.locator('.arv-pane.is-result ins').count() >= 3)
    page.screenshot(path=str(shots / 'operation-diff.png'))
    page.locator('body').press('r')
    page.locator('dialog[open] [data-dialog-ok]').click()
    # 仍有待审草稿时自动打开下一项；没有下一项时留在已拒绝详情。
    page.wait_for_function(f"() => !location.hash.includes('{prob_op}') || document.querySelector('.arv-detail')?.textContent.includes('已拒绝')")
    check('R 键经确认后拒绝提案', '掷两枚骰子' in question_file(vault, data['prob']).read_text())
    go(page, base, 'ai-review')
    page.locator('[data-action="ai-review.view"][data-arg="records"]').click()
    page.wait_for_function("() => document.querySelectorAll('.arv-row').length >= 3")
    page.locator('.arv-row').first.click()
    page.locator('.arv-row[aria-current="true"]').wait_for()
    first_id = page.locator('.arv-row[aria-current="true"]').get_attribute('data-arg')
    page.locator('body').press('j')
    page.wait_for_function(f"() => document.querySelector('.arv-row[aria-current=true]')?.dataset.arg !== '{first_id}'")
    check('J 键切到下一项', True)

    check('工作台没有脚本错误', not errors)
    return errors


def audit(browser, base, data, shots, check):
    for theme in ('light', 'dark'):
        for width, height in ((390, 844), (1024, 768), (1440, 900)):
            context = browser.new_context(viewport={'width': width, 'height': height}, color_scheme=theme)
            page = context.new_page()
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            open_app(page, base, 'ai-review?draft=' + data['both']['id'])
            edit_draft(page, data['both']['id'])
            page.locator('.drf-crop-targets').wait_for()
            page.evaluate('theme => document.documentElement.dataset.theme = theme', theme)
            page.wait_for_timeout(300)
            tiny = page.evaluate("""() => [...document.querySelectorAll('.drf-canvas button, .arv-bar button, .arv-bar select')]
              .filter(el => el.checkVisibility() && el.getBoundingClientRect().height < 28).length""")
            inline = page.evaluate("""() => [...document.querySelectorAll('#panel-ai-review *')]
              .filter(el => !el.closest('.katex') && (el.getAttribute('style') || '').trim()).length""")
            check(f'{theme} {width}px 草稿工作台无横向溢出、过小目标、行内样式与脚本错误',
                  not page.evaluate('document.documentElement.scrollWidth > innerWidth + 1') and not tiny and not inline and not errors)
            page.screenshot(path=str(shots / f'audit-{theme}-{width}.png'))
            context.close()


def main():
    from playwright.sync_api import sync_playwright
    shots = Path(os.environ.get('OMRS_E2E_SHOTS') or tempfile.mkdtemp(prefix='omrs-review-workbench-'))
    shots.mkdir(parents=True, exist_ok=True)
    checks = []

    def check(name, passed):
        checks.append({'name': name, 'passed': bool(passed)})
        print(('PASS ' if passed else 'FAIL ') + name, flush=True)
        assert passed, name

    with tempfile.TemporaryDirectory(prefix='omrs-workbench-vault-') as vault:
        subprocess.run([sys.executable, str(ROOT / 'tests/fixtures/make_vault.py'), '--out', vault, '--profile', 'empty'],
                       check=True, stdout=subprocess.DEVNULL)
        data = seed(vault)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        base = f'http://127.0.0.1:{port}'
        env = os.environ.copy()
        env.pop('OMRS_SYSTEMD_SERVICE', None)
        env.pop('OMRS_BOXDETECT_CONTROL', None)
        with (shots / 'server.log').open('w') as log:
            proc = subprocess.Popen([sys.executable, '-c', support.SERVER, vault, str(port)], cwd=ROOT, env=env, stdout=log, stderr=log)
            try:
                for _ in range(100):
                    try:
                        support.api(base, '/api/status')
                        break
                    except OSError:
                        time.sleep(.1)
                with sync_playwright() as playwright:
                    browser = launch_chromium(playwright)
                    context = browser.new_context(viewport={'width': 1440, 'height': 900})
                    page = context.new_page()
                    try:
                        run(page, base, vault, data, shots, check)
                    finally:
                        page.screenshot(path=str(shots / 'final.png'))
                        context.close()
                    audit(browser, base, data, shots, check)
                    browser.close()
            finally:
                proc.terminate()
                proc.wait(timeout=15)
                (shots / 'checks.json').write_text(json.dumps(checks, ensure_ascii=False, indent=2))
    print(f'{len(checks)}/{len(checks)} 审核工作台检查通过；截图：{shots}')


if __name__ == '__main__':
    main()
