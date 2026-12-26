"""数据复盘主路径 E2E（assets/app/features/data）。

    python3 tests/e2e/data.py        # 全部通过退出码 0；没有 playwright 退出码 2

自建 fixture Vault（full 档）与隔离实例，不碰真实数据。覆盖：总览三态、近 4 周与到期数字和 /api/analytics 一致；
从总览下钻到对应筛选；科目展开与标记切换；题目筛选、搜索、分页与题目弹窗；刷新、导出及各自的失败提示；
首次加载失败与重试；手机布局与空库；桌面 / 平板 / 手机 × 浅 / 深审计（字号 ≤6 种且不小于 12px、
可点目标桌面 ≥28 / 手机 ≥40、除 KaTeX 外无行内样式、无横向溢出）。
"""
import importlib.util
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_spec = importlib.util.spec_from_file_location("visual_run", os.path.join(ROOT, "tests", "visual", "run.py"))
visual = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(visual)
from browser_runtime import open_app

AUDIT = """(minTarget) => {
  const root = document.getElementById('panel-data');
  const shown = [...root.querySelectorAll('*')].filter(e => e.getClientRects().length && !e.closest('.katex'));
  const txt = e => [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
  const sizes = [...new Set(shown.filter(txt).map(e => parseFloat(getComputedStyle(e).fontSize)))].sort((a, b) => a - b);
  const hit = e => e.tagName === 'BUTTON' || e.tagName === 'SELECT' || e.getAttribute('role') === 'button'
    || (e.tagName === 'A' && e.hasAttribute('href')) || e.hasAttribute('onclick') || e.hasAttribute('data-action');
  const small = shown.filter(hit).filter(e => { const r = e.getBoundingClientRect(); return r.width && r.height < minTarget; })
    .map(e => `${e.className}:${Math.round(e.getBoundingClientRect().height)}`);
  return { sizes, small, inline: [...root.querySelectorAll('[style]')].filter(e => e.getAttribute('style').trim() && !e.closest('.katex'))
             .map(e => [e.tagName, e.id, e.getAttribute('class'), e.getAttribute('style')]),
           handlers: root.querySelectorAll('[onclick]').length, overflow: document.documentElement.scrollWidth > innerWidth + 1 };
}"""
READY = "() => document.querySelector('#panel-data [data-dat-ready]')"
CARDS = {
    "overview": ["library", "weekly", "due"],
    "analysis": ["groups", "difficulty", "stability", "stages", "score", "weekday", "hour"],
    "questions": ["questions"],
}


def launch_browser(p):
    url = os.environ.get("OMRS_TEST_CDP_URL")
    return p.chromium.connect_over_cdp(url) if url else p.chromium.launch()


def wait(page, expression, timeout=6000, arg=None):
    try:
        page.wait_for_function(expression, arg=arg, timeout=timeout)
        return True
    except Exception:  # playwright TimeoutError
        return False


def http(port, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=10))


def guarded(results, name, fn):
    try:
        fn()
    except Exception as error:  # 一段出错不影响后面的段落
        results.append((f"{name}：段落执行出错", False, repr(error)[:300]))


def open_data(page, base, extra=""):
    open_app(page, base, "data")
    return wait(page, READY)


def seed_progress(vault):
    """只在临时题库写真实反馈，构造跨页击杀、休眠、复燃及降级成绩。"""
    from omrs.common import business_today
    from omrs.creation import create_question
    from omrs.feedback import process_feedback
    today = business_today()
    uids = [create_question(vault, "数学" if i % 2 else "物理", "复盘专项", 5,
                            question_text=f"复盘专项第 {i + 1} 题", answer_text="合成答案")["uid"] for i in range(14)]
    with patch("omrs.feedback.business_today", return_value=today - datetime.timedelta(days=140)):
        process_feedback(vault, [{"uid": uid, "sub_score": 9, "is_correct": True} for uid in uids])
    process_feedback(vault, [{"uid": uid, "sub_score": 9, "is_correct": True} for uid in uids[:12]])
    process_feedback(vault, [{"uid": uids[-1], "sub_score": 2, "is_correct": False}])
    struggling = create_question(vault, "物理", "跨日复习", 5, question_text="跨日复习合成题", answer_text="合成答案")["uid"]
    for days in (270, 240, 180):
        with patch("omrs.feedback.business_today", return_value=today - datetime.timedelta(days=days)):
            process_feedback(vault, [{"uid": struggling, "sub_score": 2, "is_correct": False}])



def expected(analytics):
    """直接从接口算出页面应显示的数字，不复用前端代码。"""
    items = [i for i in analytics["items"] if not i["suspended"]]
    today = analytics["forecast"]["days"][0]["date"]
    killed = [i for i in items if i["is_killed"]]
    rest = [i for i in items if not i["is_killed"]]
    return {
        "counts": [len(killed), sum(i["recall"] is not None for i in rest), sum(i["recall"] is None for i in rest)],
        "revived": sum(i["is_revived"] for i in killed),
        "trouble": sum(i["is_leech"] or (i["attempts"] >= 3 and i["mastery"] is not None and i["mastery"] < 0.4) for i in rest),
        "due": sum(i["recall"] is not None and bool(i["due_date"]) and i["due_date"] <= today for i in items),
    }


def run_main(page, base, port, results):
    def check(name, ok, detail=""):
        results.append((name, bool(ok), str(detail)))
    ev = page.evaluate
    check("首屏就绪（data-dat-ready）", open_data(page, base))
    analytics = http(port, "/api/analytics")
    want = expected(analytics)
    got = [int(t) for t in page.locator(".dat-part b").all_inner_texts()]
    check("题库进度三态与接口一致，合计等于参与复盘的题数", got == want["counts"] and sum(got) == analytics["overview"]["total"], [got, want])
    keys = ev("""Object.fromEntries([...document.querySelectorAll('.dat-pane')].map(pane => [
      pane.id.replace('dat-section-', ''), [...pane.querySelectorAll('.dat-card')].map(card => card.dataset.key)]))""")
    check("三个分区的内容齐全", keys == CARDS, keys)
    recent = analytics["accuracy"]["weekly"][-1]
    weekly = page.locator('[data-key="weekly"]')
    check("每周练习列出连续 12 周，含本周练习次数", weekly.locator("svg g title").count() == 12
          and f"练习 {recent['reviews']} 次" in weekly.locator("svg g title").last.text_content(), recent)
    forecast = analytics["forecast"]
    due = page.locator('[data-key="due"]')
    first_day = forecast["overdue"] + forecast["days"][0]["due"]
    check("未来 14 天到期把逾期算进今天，数字与清单口径一致", due.locator("svg g title").count() == 14 and want["due"] == first_day
          and f"含逾期共 {first_day} 题到期" in due.locator("svg g title").first.text_content() and f"{first_day} 题" in due.locator("dl").inner_text(), [first_day, want["due"]])
    tabs = page.get_by_role('tablist', name='数据复盘分区')
    listing = page.locator('[data-key="questions"]')
    rows = listing.locator('[data-action="data.detail"]')
    pressed = lambda: listing.locator('.dat-filters [aria-pressed="true"]').get_attribute('data-arg')
    for key in ("revived", "trouble", "due"):
        tabs.get_by_role('tab', name='总览').click()
        page.locator(f'.dat-link[data-arg="{key}"]').click()
        check(f"总览下钻「{key}」：打开题目分区对应筛选，条数一致并聚焦页签", pressed() == key and rows.count() == min(20, want[key]) and want[key] > 0
              and f" {want[key]}" in listing.locator(f'[data-action="data.filter"][data-arg="{key}"]').inner_text()
              and ev("document.activeElement.id === 'dat-tab-questions'"), [want[key], rows.count()])

    tabs.get_by_role('tab', name='总览').click()
    tabs.get_by_role('tab', name='总览').press('ArrowRight')
    check("键盘切到分析，正确隐藏总览", page.get_by_role('tabpanel', name='分析').is_visible() and not page.locator('#dat-section-overview').is_visible())
    groups = page.locator('[data-key="groups"]')
    subjects = groups.locator('[data-action="data.toggle"]')
    check("科目与接口一一对应，默认展开第一科", subjects.count() == len(analytics["subjects"])
          and [b.get_attribute('aria-expanded') for b in subjects.all()] == ['true'] + ['false'] * (subjects.count() - 1))
    name = subjects.nth(1).get_attribute('data-arg')
    subjects.nth(1).click()
    cats = {c["category"] for c in analytics["categories"] if c["subject"] == name}
    check("展开另一科列出其全部分类，再点收起", {t.strip() for t in groups.locator('.dat-row--sub .dat-row__name').all_inner_texts()} == cats, name)
    subjects.nth(1).click()
    check("再次点击收起，全部折叠", groups.locator('.dat-row--sub').count() == 0)
    groups.locator('.ui-segmented__label', has_text='标记').click()
    labels = {}
    for item in analytics["items"]:
        for label in set(item["labels"]):
            labels[label] = labels.get(label, 0) + 1
    shown = ev("""Object.fromEntries([...document.querySelectorAll('[data-key="groups"] .dat-rows > li')].map(li =>
      [li.dataset.key, Number(li.querySelector('.dat-row__n').lastChild.textContent)]))""")
    check("切到标记：题数与接口一致", shown == labels and labels, [shown, labels])
    groups.locator('.ui-segmented__label', has_text='科目').click()
    check("六张分布图都画出来，难度各段合计等于题数", page.locator('#dat-section-analysis .dat-grid svg.dat-svg').count() == 6
          and ev("[...document.querySelectorAll('[data-key=difficulty] g title')].flatMap(t => t.textContent.split('：')[1].match(/\\d+/g)).reduce((a, n) => a + Number(n), 0)") == analytics["overview"]["total"])

    tabs.get_by_role('tab', name='题目').click()
    pick = lambda key: listing.locator(f'[data-action="data.filter"][data-arg="{key}"]').click()
    pick('all')
    first = rows.first.get_attribute('data-arg')
    listing.get_by_role('button', name='下一页', exact=True).click()
    check("全部题目可翻页", first != rows.first.get_attribute('data-arg') and '第 2 /' in listing.inner_text())
    pick('killed')
    check("切换筛选回到第一页，复燃题优先", '第 2 /' not in listing.inner_text() and '复燃待复核' in rows.first.inner_text())
    page.select_option('#dat-subject', '数学')
    page.fill('#dat-search', '复盘专项')
    check("科目与搜索共同筛选，输入焦点保留", rows.count() == 6 and ev("document.activeElement.id === 'dat-search'"), rows.count())
    uid = rows.first.get_attribute('data-arg')
    rows.first.click()
    check("点整行查看真实题目详情", wait(page, "u => document.querySelector('dialog[open] [data-qv-uid]')?.dataset.qvUid === u", arg=uid)
          and wait(page, "() => document.querySelector('dialog[open]')?.textContent.includes('复盘专项')"))
    page.get_by_role('button', name='下一题', exact=True).click()
    check("详情可在完整筛选结果内切换下一题", wait(page, "u => document.querySelector('dialog[open] [data-qv-uid]')?.dataset.qvUid !== u", arg=uid)
          and '第 2 / 6 题' in page.locator('#qv-nav-pos').inner_text())
    ev("closeModal()")
    wait(page, "() => !document.querySelector('dialog[open]')")
    page.fill('#dat-search', '无匹配结果')
    check("无匹配时显示明确空状态", wait(page, "() => document.querySelector('[data-key=\"questions\"]')?.textContent.includes('没有符合条件的题目')"))
    page.fill('#dat-search', '')
    page.select_option('#dat-subject', '')
    check("卡片标题不带 emoji（D7）", ev("[...document.querySelectorAll('.dat-card__title')].every(e => !/\\p{Extended_Pictographic}/u.test(e.textContent))"))

    seen = []
    page.on("request", lambda r: seen.append(r.url) if "/api/analytics" in r.url else None)
    page.click('[data-action="data.refresh"]')
    wait(page, "() => !document.querySelector('[data-action=\"data.refresh\"][aria-busy]')")
    check("「刷新」重拉 /api/analytics 一次", len(seen) == 1, seen)
    ev("reloadData()")
    page.wait_for_timeout(800)
    check("统计快照变化后（reloadData）自动重拉", len(seen) >= 2, seen)
    page.route("**/api/analytics", lambda route: route.fulfill(status=500, content_type="application/json", body='{"msg":"暂时无法统计"}'))
    page.click('[data-action="data.refresh"]')
    check("刷新失败显示原因，保留原有分区与筛选结果", wait(page, "() => document.getElementById('data-status').textContent.includes('刷新失败')")
          and listing.is_visible() and rows.count() > 0 and pressed() == 'killed')
    page.unroute("**/api/analytics")
    page.click('[data-action="data.refresh"]')
    check("恢复后重新显示更新时间", wait(page, "() => /^\\d\\d:\\d\\d 更新$/.test(document.getElementById('data-status').textContent.trim())"))
    with page.expect_download() as info:
        page.click('[data-action="data.export"]')
    name = info.value.suggested_filename
    check("导出报告：下载 Markdown 文件并提示", name.endswith(".md") and wait(page, "() => document.body.textContent.includes('已导出')"), name)
    page.route("**/api/export-review", lambda route: route.fulfill(status=500, content_type="application/json", body='{"msg":"磁盘已满"}'))
    page.click('[data-action="data.export"]')
    check("导出失败：原因显示在页首", wait(page, "() => document.getElementById('data-status').textContent.includes('导出失败：磁盘已满')"))
    page.unroute("**/api/export-review")


def run_error(browser, base, results):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    ctx.add_init_script(path=os.path.join(ROOT, "tests/e2e/p8_test_modules.js"))
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/api/analytics", lambda route: route.fulfill(status=500, content_type="application/json", body='{"msg":"统计出错"}'))
    open_data(page, base)
    shown = wait(page, "() => document.querySelector('#panel-data .dat-state')?.textContent.includes('统计出错')")
    page.unroute("**/api/analytics")
    page.click('#panel-data .dat-state [data-action="data.refresh"]')
    results.append(("首次加载失败：显示原因与「重试」，恢复后点它回到正常", shown and wait(page, READY), ""))
    results.append(("错态：页面脚本错误为 0", not errors, "; ".join(errors[:3])))
    ctx.close()


def run_mobile(browser, base, results):
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    ctx.add_init_script(path=os.path.join(ROOT, "tests/e2e/p8_test_modules.js"))
    page = ctx.new_page()
    open_data(page, base)
    top = lambda selector: page.locator(selector).bounding_box()
    stacked = top('[data-key="due"]')["y"] >= top('[data-key="weekly"]')["y"] + top('[data-key="weekly"]')["height"]
    page.get_by_role('tab', name='题目').click()
    m = page.evaluate("""() => ({ height: document.querySelector('button.dat-q').getBoundingClientRect().height,
      overflow: document.documentElement.scrollWidth > innerWidth + 1, head: getComputedStyle(document.querySelector('.dat-q--head')).display })""")
    results.append(("手机：图表纵排，每题不超过两行高，无横向溢出", stacked and m["height"] <= 80 and m["head"] == "none" and not m["overflow"], str([stacked, m])))
    ctx.close()


def run_empty(browser, work, results):
    vault = os.path.join(work, "empty")
    subprocess.run([sys.executable, os.path.join(ROOT, "tests/fixtures/make_vault.py"), "--out", vault, "--profile", "empty"], check=True, capture_output=True)
    proc, port = visual.start_server(ROOT, vault, os.path.join(work, "empty.log"))
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    try:
        page = ctx.new_page()
        open_data(page, f"http://127.0.0.1:{port}")
        text = page.locator('#dat-section-overview').inner_text()
        results.append(("空库：总览说明原因，不出现下钻入口与无效数值", '题库里还没有题目' in text and '近 12 周没有练习' in text
                        and not page.locator('.dat-link').count() and 'NaN' not in text, text))
        page.get_by_role('tab', name='分析').click()
        results.append(("空库：分析各图给出空状态", page.locator('#dat-section-analysis .ui-empty').count() == 7 and not page.locator('#dat-section-analysis svg.dat-svg').count(), ''))
        page.get_by_role('tab', name='题目').click()
        results.append(("空库：题目清单明确空状态且无横向溢出", '没有符合条件的题目' in page.locator('[data-key="questions"]').inner_text()
                        and not page.evaluate('document.documentElement.scrollWidth > innerWidth + 1'), ''))
    finally:
        ctx.close()
        proc.terminate()
        proc.wait(timeout=10)


def main():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("跳过：没有安装 playwright")
        return 2
    work = tempfile.mkdtemp(prefix="omrs-e2e-data-")
    subprocess.run([sys.executable, os.path.join(ROOT, "tests", "fixtures", "make_vault.py"), "--out", os.path.join(work, "full")], check=True, capture_output=True)
    seed_progress(os.path.join(work, "full"))
    proc, port = visual.start_server(ROOT, os.path.join(work, "full"), os.path.join(work, "full.log"))
    base = f"http://127.0.0.1:{port}"
    results = []
    try:
        with sync_playwright() as p:
            browser = launch_browser(p)
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
            ctx.add_init_script(path=os.path.join(ROOT, "tests/e2e/p8_test_modules.js"))
            page = ctx.new_page()
            page.set_default_timeout(8000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            guarded(results, "主路径", lambda: run_main(page, base, port, results))
            results.append(("桌面：页面脚本错误为 0", not errors, "; ".join(errors[:3])))
            ctx.close()
            guarded(results, "错态", lambda: run_error(browser, base, results))
            guarded(results, "手机", lambda: run_mobile(browser, base, results))
            guarded(results, "空库", lambda: run_empty(browser, work, results))
            for theme in ("light", "dark"):
                for size in ((1440, 900), (1024, 768), (390, 844), (320, 700)):
                    target = 40 if size[0] <= 760 else 28
                    c = browser.new_context(viewport={"width": size[0], "height": size[1]}, has_touch=target == 40)
                    c.add_init_script(path=os.path.join(ROOT, "tests/e2e/p8_test_modules.js"))
                    c.add_init_script(f"try{{localStorage.setItem('omrs-theme','{theme}')}}catch(e){{}}")
                    pg = c.new_page()
                    open_data(pg, base)
                    shots = os.environ.get("OMRS_DATA_SHOTS")
                    for section in CARDS:
                        pg.locator(f'#dat-tab-{section}').click()
                        pg.locator(f'#dat-section-{section}').wait_for()
                        a = pg.evaluate(AUDIT, target)
                        ok = len(a["sizes"]) <= 6 and min(a["sizes"]) >= 12 and not a["small"] and not a["inline"] and not a["handlers"] and not a["overflow"]
                        results.append((f"审计 {size[0]}px · {theme} · {section}：字号、点击尺寸、行内样式与溢出", ok, str(a)))
                    if shots and size[0] in (1440, 390):
                        os.makedirs(shots, exist_ok=True)
                        for section in CARDS:
                            pg.locator(f'#dat-tab-{section}').click()
                            pg.mouse.move(size[0] - 1, 0)
                            pg.screenshot(path=os.path.join(shots, f"data-{theme}-{size[0]}-{section}.png"), full_page=True)
                    c.close()
            if not os.environ.get("OMRS_TEST_CDP_URL"):
                browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        shutil.rmtree(work, ignore_errors=True)
    failed = [r for r in results if not r[1]]
    for name, ok, detail in results:
        print(("  ok    " if ok else "  FAIL  ") + name + ("" if ok or not detail else f"（{detail}）"))
    print(f"E2E data：{len(results) - len(failed)} 通过 / {len(failed)} 失败")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
