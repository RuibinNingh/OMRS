"""数据复盘主路径 E2E（assets/app/features/data）。

    python3 tests/e2e/data.py        # 全部通过退出码 0；没有 playwright 退出码 2

自建 fixture Vault（full 档）与隔离实例，不碰真实数据。覆盖：首屏（四个核心指标与 /api/analytics 一致、分区图表齐全、标题无 emoji、
旧 loadAnalytics / renderDataCharts 全局已不存在）；「刷新」与统计快照变化时重拉；导出复盘报告（下载 .md、失败原因显示在页首）；
屡练不熟「查看」开题目弹窗、「加入展示板」开选板浮层；首次加载失败与「重试」；手机（概览两列、表格降级为卡片、无横向溢出）；
桌面 / 手机 × 浅 / 深审计（字号 ≤6 种且不小于 12px、可点目标桌面 ≥28 / 手机 ≥40、除 KaTeX 外无行内样式、无横向溢出）。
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
    "overview": ["trend", "alerts", "forecast", "cycles", "summary"],
    "mastery": ["subjects", "categories", "scatter", "mastery", "stability", "difficulty"],
    "practice": ["weekly", "score", "weekday", "hour", "label-acc", "labels"],
    "questions": ["question-status", "leeches", "struggling"],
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



def run_main(page, base, port, results):
    def check(name, ok, detail=""):
        results.append((name, bool(ok), str(detail)))
    ev = page.evaluate
    check("首屏就绪（data-dat-ready）", open_data(page, base))
    analytics = http(port, "/api/analytics")
    ov = analytics["overview"]
    vals = page.locator(".dat-kpis .dat-kpi__value").all_inner_texts()
    check("首屏四个核心指标与接口一致，其余七项仍可见",
          len(vals) == 4 and vals[1:] == [f"{round(ov['accuracy'] * 100)}%",
          f"{round((ov['total'] - ov['never_reviewed']) / ov['total'] * 100)}%", str(ov["killed"])]
          and page.locator('[data-key="summary"] .dat-kpi__value').count() == 7, vals)
    keys = ev("""Object.fromEntries([...document.querySelectorAll('.dat-pane')].map(pane => [
      pane.id.replace('dat-section-', ''), [...pane.querySelectorAll('.dat-card')].map(card => card.dataset.key)]))""")
    check("四个分区的图表与题目列表齐全", keys == CARDS, keys)
    check("平均掌握度采用已练样本，记忆预测保持独立", vals[0] == ('—' if ov['avg_mastery'] is None else f"{int(ov['avg_mastery'] * 100 + 1e-9)}%")
          and f"已练样本 {ov['mastery_sample_count']} 题" in page.locator('.dat-kpis').inner_text()
          and not page.locator('#dat-section-questions').is_visible(), vals[0])
    tabs = page.get_by_role('tablist', name='数据复盘分区')
    tabs.get_by_role('tab', name='总览').press('ArrowRight')
    check("键盘切到掌握分析，正确隐藏总览",
          page.get_by_role('tabpanel', name='掌握分析').is_visible() and not page.locator('#dat-section-overview').is_visible())
    tabs.get_by_role('tab', name='掌握分析').press('ArrowRight')
    check("练习表现有周正确率与标对时间的 24 格热力",
          page.get_by_role('tabpanel', name='练习表现').is_visible()
          and page.locator('.dat-heat__cell').count() == 24
          and page.locator('.dat-heat__axis span').all_inner_texts() == ['00:00', '06:00', '11:00', '12:00', '18:00', '23:00'])
    tabs.get_by_role('tab', name='练习表现').press('Home')
    forecast = analytics["forecast"]["days"]
    chart = page.locator('[data-key="forecast"]')
    check("14 天负荷逐日并列需复习量和预计练习量", len(forecast) == chart.locator(".dat-load__due").count() == chart.locator(".dat-load__cap").count() == 14)
    expected = [sum(i["is_killed"] and not i["is_revived"] for i in analytics["items"]),
                sum(i["is_revived"] for i in analytics["items"]), sum(i["kill_count"] for i in analytics["items"]),
                sum(i["kill_count"] > 0 for i in analytics["items"])]
    check("休眠、复燃、累计成绩与曾击杀题数分别统计", ev("[...document.querySelectorAll('[data-key=cycles] .dat-mini dd')].map(e => Number(e.textContent))") == expected, expected)
    listing = page.locator('[data-key="question-status"]')
    tabs.get_by_role('tab', name='题目明细').click()
    check("已击杀默认选中且复燃题优先", listing.locator('[data-action="data.filter"][data-arg="killed"]').get_attribute('aria-pressed') == 'true'
          and '复燃待复核' in listing.locator('tbody tr').first.inner_text())
    first_page = listing.locator('tbody tr').first.get_attribute('data-key')
    listing.get_by_role('button', name='下一页', exact=True).click()
    check("已击杀明细可翻页，超出前十题仍能查看", first_page != listing.locator('tbody tr').first.get_attribute('data-key') and '第 2 /' in listing.inner_text())
    listing.locator('[data-action="data.filter"][data-arg="revived"]').click()
    check("切换复燃筛选回到第一页，只显示待复核题", '第 1 /' in listing.inner_text()
          and all('复燃待复核' in text for text in listing.locator('tbody tr').all_inner_texts()))
    listing.locator('[data-action="data.filter"][data-arg="killed"]').click()
    page.select_option('#dat-subject', '数学')
    page.fill('#dat-search', '复盘专项')
    check("科目与搜索共同筛选，输入焦点保留", listing.locator('tbody tr').count() == 6
          and ev("document.activeElement.id === 'dat-search'") and '第 1 /' in listing.inner_text())
    tabs.get_by_role('tab', name='总览').click()
    page.get_by_role('button', name=f'复燃待复核 {expected[1]} 题').click()
    check("从预警直接查看全部复燃题，清除明细旧筛选并聚焦页签",
          ev("document.activeElement.id === 'dat-tab-questions'")
          and page.locator('#dat-subject').input_value() == '' and page.locator('#dat-search').input_value() == ''
          and listing.locator('[data-action="data.filter"][data-arg="revived"]').get_attribute('aria-pressed') == 'true'
          and listing.locator('tbody tr').count() == expected[1])
    listing.locator('[data-action="data.filter"][data-arg="killed"]').click()
    page.select_option('#dat-subject', '数学')
    page.fill('#dat-search', '复盘专项')
    uid = listing.locator('[data-action="data.detail"]').first.get_attribute('data-arg')
    listing.locator('[data-action="data.detail"]').first.click()
    check("击杀明细查看真实题目详情", wait(page, "u => document.querySelector('dialog[open] [data-qv-uid]')?.dataset.qvUid === u", arg=uid)
          and wait(page, "() => document.querySelector('dialog[open]')?.textContent.includes('复盘专项')"))
    page.get_by_role('button', name='下一题', exact=True).click()
    check("详情可在完整筛选结果内切换下一题", wait(page, "u => document.querySelector('dialog[open] [data-qv-uid]')?.dataset.qvUid !== u", arg=uid)
          and '第 2 / 6 题' in page.locator('#qv-nav-pos').inner_text())
    ev("closeModal()")
    wait(page, "() => !document.querySelector('dialog[open]')")
    page.fill('#dat-search', '无匹配结果')
    check("无匹配时显示明确空状态", wait(page, "() => document.querySelector('[data-key=\"question-status\"]')?.textContent.includes('没有符合条件的题目')"), listing.inner_text())
    page.fill('#dat-search', '')
    page.select_option('#dat-subject', '')
    check("卡片标题不带 emoji（D7）", ev("[...document.querySelectorAll('.dat-card__title')].every(e => !/\\p{Extended_Pictographic}/u.test(e.textContent))"))
    check("旧全局 loadAnalytics / renderDataCharts 已删除", ev("typeof loadAnalytics === 'undefined' && typeof renderDataCharts === 'undefined' && typeof exportReview === 'undefined'"))
    want = ev("(() => { const c = {}; DATA.items.filter(i => !i.suspended).forEach(i => (i.labels || []).forEach(l => { c[l] = (c[l] || 0) + 1; })); return Object.values(c).sort((a, b) => b - a); })()")
    got = ev("[...document.querySelectorAll('[data-key=\"labels\"] .dat-bar__val')].map(e => Number(e.textContent))")
    check("标记分布与统计快照一致（未停用题）", got == want, [got, want])
    check("三张 SVG 图都画出来（趋势、雷达、气泡）", ev("['trend','subjects','scatter'].every(k => document.querySelector(`[data-key=\"${k}\"] svg.dat-svg`))"))
    seen = []
    page.on("request", lambda r: seen.append(r.url) if "/api/analytics" in r.url else None)
    page.click('[data-action="data.refresh"]')
    wait(page, "() => !document.querySelector('[data-action=\"data.refresh\"][aria-busy]')")
    check("「刷新」重拉 /api/analytics 一次", len(seen) == 1, seen)
    ev("reloadData()")
    check("统计快照变化后（reloadData）自动重拉", wait(page, "n => true", arg=0) and page.wait_for_timeout(800) is None and len(seen) >= 2, seen)
    page.route("**/api/analytics", lambda route: route.fulfill(status=500, content_type="application/json", body='{"msg":"暂时无法统计"}'))
    page.click('[data-action="data.refresh"]')
    check("刷新失败保留原有分区、击杀数据与筛选结果", wait(page, "() => document.getElementById('data-status').textContent.includes('刷新失败')")
          and listing.is_visible() and listing.locator('[data-action="data.detail"]').count() > 0)
    page.unroute("**/api/analytics")
    page.click('[data-action="data.refresh"]')
    wait(page, "() => !document.querySelector('[data-action=\"data.refresh\"][aria-busy]')")
    with page.expect_download() as info:
        page.click('[data-action="data.export"]')
    name = info.value.suggested_filename
    check("导出复盘报告：下载 Markdown 文件并提示", name.endswith(".md") and wait(page, "() => document.body.textContent.includes('已导出')"), name)
    page.route("**/api/export-review", lambda route: route.fulfill(status=500, content_type="application/json", body='{"msg":"磁盘已满"}'))
    page.click('[data-action="data.export"]')
    check("导出失败：原因显示在页首", wait(page, "() => document.getElementById('data-status').textContent.includes('导出失败：磁盘已满')"))
    page.unroute("**/api/export-review")
    uid = ev("document.querySelector('[data-key=\"struggling\"] [data-action=\"data.view\"]')?.dataset.arg")
    page.click('[data-key="struggling"] [data-action="data.view"]')
    ok = wait(page, "u => document.querySelector('dialog[open] [data-qv-uid]')?.dataset.qvUid === u", arg=uid)
    ev("closeModal()")
    check("屡练不熟「查看」打开题目弹窗", ok, uid)
    wait(page, "() => !document.querySelector('dialog[open]:not(.is-closing)')")
    page.click('[data-key="struggling"] [data-action="data.board"]')
    check("「加入展示板」打开选板浮层", wait(page, "() => [...document.querySelectorAll('[class*=\"picker\"]')].some(e => e.offsetParent)"))
    page.keyboard.press("Escape")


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
    columns = page.locator('.dat-kpis').evaluate("el => getComputedStyle(el).gridTemplateColumns.split(' ').length")
    page.get_by_role('tab', name='掌握分析').click()
    m = page.evaluate("""() => ({stack: getComputedStyle(document.querySelector('[data-key="categories"] tbody tr')).display,
      overflow: document.documentElement.scrollWidth > innerWidth + 1 })""")
    m["kpi"] = columns
    results.append(("手机：概览两列、表格降级为卡片、无横向溢出", columns == 2 and m["stack"] != "table-row" and not m["overflow"], str(m)))
    ctx.close()


def run_empty(browser, work, results):
    vault = os.path.join(work, "empty")
    subprocess.run([sys.executable, os.path.join(ROOT, "tests/fixtures/make_vault.py"), "--out", vault, "--profile", "empty"], check=True, capture_output=True)
    proc, port = visual.start_server(ROOT, vault, os.path.join(work, "empty.log"))
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    try:
        page = ctx.new_page()
        open_data(page, f"http://127.0.0.1:{port}")
        values = page.locator('.dat-kpis .dat-kpi__value').all_inner_texts()
        results.append(("空库：无练习趋势，三项比例未知，击杀数为零", values == ['—', '—', '—', '0']
                        and '击杀率 —' in page.locator('.dat-kpis').inner_text()
                        and '近 30 天暂无练习' in page.locator('[data-key="trend"]').inner_text()
                        and not page.locator('[data-action="data.revived"]').count(), str(values)))
        page.get_by_role('tab', name='题目明细').click()
        results.append(("空库：明细明确空状态，翻页禁用且无横向溢出", page.get_by_role('button', name='下一页', exact=True).is_disabled()
                        and '没有符合条件的题目' in page.locator('[data-key="question-status"]').inner_text()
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
