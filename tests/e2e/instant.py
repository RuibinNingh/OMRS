"""P3 主路径 E2E：即时练习（assets/app/features/instant）。

    python3 tests/e2e/instant.py        # 全部通过退出码 0；没有 playwright 退出码 2

自建 fixture Vault（tests/fixtures/make_vault.py）与隔离实例，不碰真实数据。覆盖：加载 → 翻答案 → 判定 → 打分 → 提交；
判定不重建题面（挂载点与 KaTeX 节点都是原来那个）、焦点与滚动不丢；纯键盘；旧入口（仪表盘「专练」、INSTANT_QUEUE、标记变更）；
空、错、离开再回来；桌面 / 手机 × 浅 / 深的审计：页面自身（不含题面 qview 子树）字号 ≤6 种、小于 28px 的可点目标为 0。
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
from browser_runtime import open_app
_spec = importlib.util.spec_from_file_location("visual_run", os.path.join(ROOT, "tests", "visual", "run.py"))
visual = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(visual)

AUDIT = """async () => {
  // 先等有限次的入场动画结束（缩放中的按钮会被量小）；无限循环的加载动画不等
  await Promise.all(document.getAnimations().filter(a => a.effect?.getTiming().iterations !== Infinity).map(a => a.finished.catch(() => {})));
  const root = document.getElementById('panel-instant');
  const shown = [...root.querySelectorAll('*')].filter(e => e.offsetParent && !e.closest('[data-qv-host]'));
  const txt = e => [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
  const sizes = [...new Set(shown.filter(txt).map(e => parseFloat(getComputedStyle(e).fontSize)))];
  const hit = e => e.tagName === 'BUTTON' || e.tagName === 'SELECT' || e.getAttribute('role') === 'button'
    || (e.tagName === 'A' && e.hasAttribute('href')) || e.hasAttribute('onclick') || e.hasAttribute('data-action');
  const small = [...root.querySelectorAll('*')].filter(e => e.offsetParent && hit(e))
    .filter(e => { const r = e.getBoundingClientRect(); return r.width && r.height < 28; }).map(e => e.className);
  return { sizes: sizes.length, small, overflow: document.documentElement.scrollWidth > innerWidth + 1 };
}"""
READY = "() => document.querySelector('#panel-instant .inst') && window.__omrs && window.__omrs.store.get().data"
CARD = "() => document.querySelector('#panel-instant [data-qv-host] [data-qv-uid]')"


def launch_browser(p):
    url = os.environ.get("OMRS_TEST_CDP_URL")
    return p.chromium.connect_over_cdp(url) if url else p.chromium.launch()


def wait(page, expression, timeout=6000):
    try:
        page.wait_for_function(expression, timeout=timeout)
        return True
    except Exception:  # playwright TimeoutError
        return False


def load(page):
    page.click('#panel-instant .inst-bar [data-action="instant.load"]')
    return wait(page, CARD)


def audit_states(page, tag, results):
    bad = []
    page.goto(page.url.split("#")[0] + "#/instant", wait_until="networkidle")
    wait(page, READY)
    states = {"空": page.evaluate(AUDIT)}
    load(page)
    states["已加载"] = page.evaluate(AUDIT)
    page.keyboard.press("Space")
    wait(page, "() => document.querySelector('.inst-grade')")
    states["已翻答案"] = page.evaluate(AUDIT)
    page.keyboard.press("1")
    states["已判定"] = page.evaluate(AUDIT)
    for name, a in states.items():
        if a["sizes"] > 6 or a["small"] or a["overflow"]:
            bad.append(f"{name}:{a}")
    results.append((f"{tag}：四种状态字号 ≤6、小目标 0、无横向溢出", not bad, "; ".join(bad[:2])))


def run_desktop(page, base, results):
    def check(name, ok, detail=""):
        results.append((name, bool(ok), str(detail)))
    ev = page.evaluate
    open_app(page, base, "instant")
    wait(page, READY)
    check("首次进入是空状态，全页只有一个「加载推荐」",
          ev("!!document.querySelector('#panel-instant .ui-empty')") and page.get_by_role("button", name="加载推荐", exact=True).count() == 1)
    page.fill("#instant-count", "40")
    page.dispatch_event("#instant-count", "change")
    ok = load(page)
    n = ev("document.querySelectorAll('.inst-q').length")
    check("加载推荐：队列与题卡出现；旧 INSTANT_QUEUE 只读兼容", ok and n > 5 and ev("INSTANT_QUEUE.length") == n, f"queue={n}")
    ev("""async () => { for (const [i, b] of [...document.querySelectorAll('.inst-q')].entries()) { b.click();
      await new Promise(r => setTimeout(r, 60)); if (document.querySelector('[data-qv-host] .katex')) return i; } return -1; }""")
    page.keyboard.press("Space")
    check("空格翻答案：出现判定区与答案", wait(page, "() => document.querySelector('.inst-grade') && document.querySelector('[data-qv-host] .q-answer-md')"))
    probe = ev("""async () => {
      const main = document.querySelector('.inst-main'); main.scrollTop = main.scrollHeight;
      const host = document.querySelector('[data-qv-host]'); const kx = [...host.querySelectorAll('.katex')];
      const top = main.scrollTop; const btn = document.querySelector('.inst-verdict__btn--no'); btn.focus(); btn.click();
      await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
      return { host: host === document.querySelector('[data-qv-host]'), katex: kx.length, kept: kx.filter(k => k.isConnected).length,
               focus: document.activeElement === btn, scroll: Math.abs(main.scrollTop - top) <= 1, pressed: btn.getAttribute('aria-pressed') };
    }""")
    check("判定不重建题面：挂载点与 KaTeX 节点复用，焦点与滚动保留",
          probe["host"] and probe["katex"] > 0 and probe["kept"] == probe["katex"] and probe["focus"] and probe["scroll"] and probe["pressed"] == "true", probe)
    page.focus(".inst-score__input")
    page.keyboard.press("ArrowRight")
    check("拖分数滑杆：分值更新，滑杆仍有焦点", ev("[document.querySelector('.inst-score__value').textContent, document.activeElement.className]")
          == ["5", "inst-score__input"])
    page.click(".inst-card__title")
    page.keyboard.press("8")
    before = ev("document.querySelector('.inst-q[aria-current]').dataset.arg")
    page.keyboard.press("j")
    after_j = ev("document.querySelector('.inst-q[aria-current]').dataset.arg")
    page.keyboard.press("k")
    page.keyboard.press("Enter")
    after_enter = ev("document.querySelector('.inst-q[aria-current]').dataset.arg")
    page.keyboard.press("2")
    verdict2 = ev("document.querySelector('.inst-verdict__btn--no').getAttribute('aria-pressed')")
    check("键盘：数字打分、J / K 切题、Enter 下一道未判定、2 判错",
          ev("document.querySelector('.inst-q.is-no[data-arg=\"%s\"]') !== null" % before) and int(after_j) == int(before) + 1
          and after_enter != before and verdict2 == "true", f"{before}->{after_j}->{after_enter}")
    page.keyboard.press("e")
    opened = wait(page, "() => document.getElementById('md-editor')?.open === true")
    page.keyboard.press("Escape")
    wait(page, "() => !document.getElementById('md-editor')")
    check("E 打开当前题的 Markdown 编辑器", opened)
    with page.expect_response(lambda r: r.url.endswith("/api/feedback") and r.request.method == "POST") as fb:
        page.keyboard.press("Control+Enter")
    wait(page, "() => document.querySelectorAll('.inst-res__row').length === 2")
    state = ev("""[document.querySelectorAll('.inst-res__row.is-ok').length, document.querySelectorAll('.inst-q.is-submitted').length,
      document.querySelector('.inst-actions [data-action=\"instant.submit\"]').disabled]""")
    check("⌘/Ctrl+Enter 提交：写入 2 条、结果列表出现、已提交的题锁定", fb.value.status == 200 and state == [2, 2, True], state)
    page.click(f'.inst-q[data-arg="{before}"]')
    locked = ev("[document.querySelector('.inst-verdict__btn--ok').disabled, !!document.querySelector('.inst-grade__note')]")
    check("已提交的题不能改判", locked == [True, True], locked)
    page.click('.inst-q.is-open')
    page.keyboard.press("Space")
    page.keyboard.press("1")
    page.click('#panel-instant .inst-bar [data-action="instant.load"]')
    asked = wait(page, "() => document.querySelector('dialog[open]')")
    page.keyboard.press("Escape")
    check("有未提交判定时重新取题先确认，取消则队列不动",
          asked and wait(page, "() => !document.querySelector('dialog[open]')") and ev("document.querySelectorAll('.inst-q.is-ok').length") == 1)
    page.click('a.tab[data-tab="dashboard"]')
    page.click('a.tab[data-tab="instant"]')
    check("离开再回来：队列与判定都还在", ev("document.querySelectorAll('.inst-q').length") == n and ev("document.querySelectorAll('.inst-q.is-submitted').length") == 2)
    return n


def run_legacy_entries(page, base, results):
    def check(name, ok, detail=""):
        results.append((name, bool(ok), str(detail)))
    ev = page.evaluate
    open_app(page, base + "?fresh=1", "dashboard")   # 整页重载：从干净的页面状态开始
    page.wait_for_selector('#panel-dashboard [data-action="dashboard.run"]')
    more = page.locator('#panel-dashboard [data-action="dashboard.more"]')
    if more.count():
        more.click()
    btn = page.locator('#panel-dashboard [data-action="dashboard.run"]', has_text="专练").first
    subject = (btn.text_content() or "").replace("专练", "").strip()
    btn.click()
    wait(page, CARD)
    page.locator('[data-action="instant.settings"]').click()
    got = ev("[location.hash, document.getElementById('instant-subject').value, INSTANT_QUEUE.every(i => i.subject === document.getElementById('instant-subject').value)]")
    check("仪表盘「专练 某科目」：切到 #/instant、带预设取题、队列全是该科目", got == ["#/instant", subject, True], got)
    ev("(window.__omrs.router.go('instant'), instLoadPractice({'inst-subject': '不存在的科目'}))")
    empty = wait(page, "() => document.querySelector('#panel-instant .ui-empty') && document.body.textContent.includes('当前筛选下没有可练的题')")
    with page.expect_response(lambda response: '/api/recommend?' in response.url):
        page.click('#panel-instant [data-action="instant.clear"]')
    check("筛选无结果显示空状态，「清空筛选并重新取题」可恢复", empty and wait(page, CARD))
    page.locator('[data-action="instant.settings"]').click()
    name = ev("document.querySelector('.inst-lblf')?.dataset.arg")
    page.click(f'.inst-lblf[data-arg="{name}"]')
    with page.expect_response(lambda response: '/api/recommend?' in response.url) as rec_resp:
        page.click('#panel-instant .inst-bar [data-action="instant.load"]')
    wait(page, CARD)
    page.locator('[data-action="instant.settings"]').click()
    batch = rec_resp.value.json()["today"]["items"]
    actual = ev("INSTANT_QUEUE.map(item => item.question_id)")
    check("标记筛选后的即时练习按今日推荐执行顺序生成",
          ev(f"document.querySelector('.inst-lblf[data-arg=\"{name}\"]').getAttribute('aria-pressed')") == "true"
          and bool(batch) and all(name in (item.get("labels") or []) for item in batch)
          and actual == [item["question_id"] for item in batch], name)
    page.evaluate("""async () => { await fetch('/api/label/save', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: 'E2E新标记', color: '#2f6fde' }) }); await (await import(new URL('domain/labels/index.js', document.querySelector('script[type=\"module\"][src*=\"/app/main.js\"]').src).href)).loadLabels(); return 0; }""")
    check("标记定义变了：经 bus 的 labels 事件重绘筛选芯片", wait(page, "() => !!document.querySelector('.inst-lblf[data-arg=\"E2E新标记\"]')"))
    page.route("**/api/recommend*", lambda route: route.fulfill(status=500, content_type="application/json", body='{"status":"error","msg":"模拟故障"}'))
    with page.expect_response(lambda response: '/api/recommend?' in response.url):
        page.click('#panel-instant .inst-bar [data-action="instant.load"]')
    load_err = 0
    err = wait(page, "() => document.querySelector('#panel-instant .inst-state[data-key=\"error\"]') && document.querySelector('#panel-instant .inst-state')?.textContent.includes('模拟故障')")
    page.unroute("**/api/recommend*")
    if err:
        page.click('#panel-instant .inst-state [data-action="instant.load"]')
    check("接口出错显示错误状态与原因，「重试」恢复", load_err == 0 and err and wait(page, CARD))


def run_mobile(browser, base, results):
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    ctx.add_init_script(path=os.path.join(ROOT, "tests/e2e/p8_test_modules.js"))
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    open_app(page, base, "instant")
    wait(page, READY)
    load(page)
    page.keyboard.press("Space")
    wait(page, "() => document.querySelector('.inst-grade')")
    m = page.evaluate("""() => { const q = document.querySelector('.inst-queue__list'), card = document.querySelector('.inst-card');
      return { hidden: !q.offsetParent, toggle: !!document.querySelector('[data-action="instant.queue"]').offsetParent,
               verdict: [...document.querySelectorAll('.inst-verdict__btn')].map(b => Math.round(b.getBoundingClientRect().height)),
               overflow: document.documentElement.scrollWidth > innerWidth + 1 }; }""")
    results.append(("手机：队列收进抽屉，判定按钮 40px，无横向溢出",
                     m["hidden"] and m["toggle"] and m["verdict"] == [40, 40] and not m["overflow"], str(m)))
    results.append(("手机：页面脚本错误为 0", not errors, "; ".join(errors[:3])))
    ctx.close()


def run_retry_and_label_match(browser, base, vault, results):
    """经真实推荐与反馈接口验证截断前筛选、响应丢失及新一轮作答。"""
    from omrs.ledger import connect
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    try:
        for name in ("回归A", "回归B"):
            assert page.request.post(base + "/api/label/save", data={"name": name}).ok
        questions = []
        for labels in (["回归A"], ["回归A", "回归B"]):
            response = page.request.post(base + "/api/create", data={"subject": "回归科目", "category": "回归",
                "difficulty": 5, "question_text": "合成重试题目", "answer_text": "合成答案", "labels": labels})
            assert response.ok, response.text()
            questions.append(response.json())
        open_app(page, base, "instant")
        page.locator('[data-action="instant.label"][data-arg="回归A"]').wait_for()
        page.select_option("#instant-subject", "回归科目")
        page.fill("#instant-count", "1")
        page.dispatch_event("#instant-count", "change")
        for name in ("回归A", "回归B"):
            page.locator(f'[data-action="instant.label"][data-arg="{name}"]').click()
        page.select_option("#instant-label-mode", "all")
        page.locator('.inst-bar [data-action="instant.load"]').click()
        page.locator('[data-qv-host] [data-qv-uid]').wait_for()
        actual = page.locator('[data-qv-host]').get_attribute("data-uid")
        results.append(("全部标记在题数截断前匹配：取到排序靠后的A+B题", actual == questions[1]["uid"], actual))
        page.locator('[data-action="instant.settings"]').click()
        for name in ("回归A", "回归B"):
            page.locator(f'[data-action="instant.label"][data-arg="{name}"]').click()
        page.locator('.inst-bar [data-action="instant.load"]').click()
        page.wait_for_function("uid => document.querySelector('[data-qv-host]')?.dataset.uid === uid", arg=questions[0]["uid"])
        page.locator(".inst-card__title").click()
        page.keyboard.press("Space")
        page.locator(".inst-verdict__btn--ok").click()
        committed = []
        def lose_response(route):
            accepted = route.fetch()
            committed.append((route.request.post_data_json, accepted.json()))
            route.abort("connectionfailed")
        page.route("**/api/feedback", lose_response)
        page.locator('[data-action="instant.submit"]').click()
        page.get_by_text("提交失败：", exact=False).wait_for()
        page.unroute("**/api/feedback", lose_response)
        page.locator(".inst-verdict__btn--no").click()
        page.locator(".inst-card__title").click()
        page.keyboard.press("0")
        with page.expect_response(lambda response: response.url.endswith("/api/feedback")) as retry:
            page.locator('[data-action="instant.submit"]').click()
        page.locator(".inst-q.is-submitted").wait_for()
        result = retry.value.json()["results"][0]
        with connect(vault) as db:
            row = db.execute("SELECT attempts,stability,kill_count,revive_stage FROM mastery_projection WHERE question_id=?", (result["question_id"],)).fetchone()
        results.append(("丢响应后重试复用原回执，Attempts仅一次且只击杀一次", bool(result.get("reused")) and tuple(row) == (1, 20.561, 1, 2), str(dict(row))))
        results.append(("重试后页面恢复服务端原判定和8分", page.locator(".inst-verdict__btn--ok").get_attribute("aria-pressed") == "true" and page.locator(".inst-score__value").inner_text() == "8", ""))
        first_round = committed[0][0]["practice_round_id"]
        page.locator('.inst-bar [data-action="instant.load"]').click()
        page.wait_for_function("() => !!document.querySelector('[data-qv-host]') && !document.querySelector('.inst-q.is-submitted')")
        page.locator(".inst-card__title").click()
        page.keyboard.press("Space")
        page.locator(".inst-verdict__btn--ok").click()
        with page.expect_request(lambda request: request.url.endswith("/api/feedback")) as next_request:
            page.locator('[data-action="instant.submit"]').click()
        page.locator(".inst-q.is-submitted").wait_for()
        results.append(("重新取题产生独立轮次，可以提交新作答", next_request.value.post_data_json["practice_round_id"] != first_round, ""))
    finally:
        ctx.close()


def seed_weak_subject(vault):
    from datetime import timedelta
    from unittest.mock import patch

    from omrs.common import business_today
    from omrs.creation import create_question
    from omrs.feedback import process_feedback

    uids = [create_question(vault, "即时练习专项", "专项", 4,
                            question_text=f"跨日回忆题 {i}", answer_text="答案")["uid"] for i in range(3)]
    with patch("omrs.feedback.business_today", return_value=business_today() - timedelta(days=160)):
        process_feedback(vault, [{"uid": uid, "sub_score": 2, "is_correct": False} for uid in uids])


def main():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("跳过：没有安装 playwright")
        return 2
    work = tempfile.mkdtemp(prefix="omrs-e2e-instant-")
    vault = os.path.join(work, "vault")
    subprocess.run([sys.executable, os.path.join(ROOT, "tests", "fixtures", "make_vault.py"), "--out", vault],
                   check=True, capture_output=True)
    seed_weak_subject(vault)
    proc, port = visual.start_server(ROOT, vault, os.path.join(work, "server.log"))
    base = f"http://127.0.0.1:{port}"
    results = []
    try:
        with sync_playwright() as p:
            browser = launch_browser(p)
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            ctx.add_init_script(path=os.path.join(ROOT, "tests/e2e/p8_test_modules.js"))
            page = ctx.new_page()
            page.set_default_timeout(8000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            run_desktop(page, base, results)
            run_legacy_entries(page, base, results)
            results.append(("桌面：页面脚本错误为 0", not errors, "; ".join(errors[:3])))
            ctx.close()
            run_mobile(browser, base, results)
            for theme in ("light", "dark"):
                for label, size in (("桌面", (1440, 900)), ("手机", (390, 844))):
                    c = browser.new_context(viewport={"width": size[0], "height": size[1]})
                    c.add_init_script(path=os.path.join(ROOT, "tests/e2e/p8_test_modules.js"))
                    c.add_init_script(f"try{{localStorage.setItem('omrs-theme','{theme}')}}catch(e){{}}")
                    pg = c.new_page()
                    open_app(pg, base, "instant")
                    audit_states(pg, f"审计 {label} · {'浅色' if theme == 'light' else '深色'}", results)
                    c.close()
            run_retry_and_label_match(browser, base, vault, results)
            if not os.environ.get("OMRS_TEST_CDP_URL"):
                browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        shutil.rmtree(work, ignore_errors=True)
    failed = [r for r in results if not r[1]]
    for name, ok, detail in results:
        print(("  ok    " if ok else "  FAIL  ") + name + ("" if ok or not detail else f"（{detail}）"))
    print(f"E2E instant：{len(results) - len(failed)} 通过 / {len(failed)} 失败")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
