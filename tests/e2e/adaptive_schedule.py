"""在临时 Vault 和真实 Chromium 内验收今日推荐与反馈闭环。"""

import json
import os
from datetime import timedelta
from pathlib import Path
import sys
from tempfile import TemporaryDirectory, mkdtemp
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from omrs.common import business_today
from omrs.creation import create_question
from omrs.feedback import process_feedback
from tests.browser_runtime import launch_chromium, open_app
from tests.visual.run import start_server

PIPS = "#today-pips .ui-question-pips__list button"
CARDS = "#today-groups [data-card-key]"
WELCOME = "#today-tips [data-code=welcome_back]"
RESULT = "dialog[open] .fbw-result__row"
STEP = "#rec-target-count"


def fixture(vault, today):
    questions = []
    for index in range(45):
        subject, category = [("数学", "函数"), ("物理", "力学")][index % 2]
        questions.append(create_question(
            vault, subject, category, 5, question_text=f"第 {index + 1} 题，求 $x+1=2$ 的解。",
            answer_text="$x=1$"
        ))
    for ago in (22, 15, 6):
        with patch("omrs.feedback.business_today", return_value=today - timedelta(days=ago)):
            process_feedback(vault, [{"uid": questions[0]["uid"], "sub_score": 2, "is_correct": False}])
    with patch("omrs.feedback.business_today", return_value=today - timedelta(days=24)):
        process_feedback(vault, [{"uid": question["uid"], "sub_score": 8, "is_correct": True}
                                 for question in questions[1:8]])
    return questions[0]["uid"]


def http(base, path):
    with urlopen(base + path, timeout=20) as response:
        return json.load(response)


def count_request(url):
    parsed = urlsplit(url)
    query = parse_qs(parsed.query)
    if parsed.path == "/api/recommend" and query.get("due_count") == ["0"] and query.get("prof_count") == ["0"]:
        return query.get("count", [None])[0]
    return None


def expect_count(page, count):
    page.wait_for_function("""(wanted) => document.querySelector('#today-panel')?.getAttribute('aria-busy') === 'false'
                           && document.querySelectorAll('#today-groups [data-card-key]').length === wanted""",
                           arg=count)
    page.locator("#today-panel").evaluate("""async panel => {
      await Promise.all(panel.getAnimations({subtree: true})
        .filter(animation => animation.effect?.getTiming().iterations !== Infinity)
        .map(animation => animation.finished.catch(() => {})));
    }""")
    page.wait_for_function("() => !document.querySelector('#today-pips [data-leaving]')")
    categories = page.locator("#today-pips .ui-question-pips__legend li").count()
    assert page.locator(PIPS).count() == (count if categories > 1 else 0)
    if categories > 1:
        keys = page.locator(PIPS).evaluate_all("pips => pips.map(pip => pip.dataset.pipKey)")
        cards = page.locator(CARDS).evaluate_all("cards => cards.map(card => card.dataset.cardKey)")
        assert len(set(keys)) == count and set(keys) == set(cards)
        assert page.locator(PIPS).evaluate_all("pips => pips.every(pip => pip.getAttribute('aria-controls') === `today-card-${pip.dataset.pipKey}`)")


def debounce_and_race(page, check):
    requests, delayed = [], []

    def delay_first(route):
        count = count_request(route.request.url)
        if count is not None:
            requests.append(count)
        if count == "20":
            delayed.append((route, route.fetch()))
        else:
            route.continue_()

    pattern = "**/api/recommend?*"
    page.route(pattern, delay_first)
    with page.expect_request(lambda request: count_request(request.url) == "20"):
        page.fill(STEP, "20")
    with page.expect_response(lambda response: count_request(response.url) == "25"):
        # 挂起请求 20，再快速连改三次，只发送最后一次修改。
        for count in ("23", "24", "25"):
            page.fill(STEP, count)
    expect_count(page, 25)
    assert len(delayed) == 1
    route, response = delayed[0]
    with page.expect_response(lambda item: count_request(item.url) == "20"):
        route.fulfill(response=response)
    page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
    check("改题量只请求最终值，迟到的旧批次不会覆盖 25 题", requests == ["20", "25"])
    expect_count(page, 25)
    page.unroute(pattern, delay_first)


def main_path(page, base, stubborn, check):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    dashboard = http(base, "/api/recommend?due_count=0&prof_count=0")["today"]
    open_app(page, base, "schedule")
    page.locator("#today-status").wait_for()
    expected = dashboard["plan"]["suggested_count"]
    expect_count(page, expected)
    check("题位条、题卡和推荐组成同源", sum(dashboard["plan"]["composition"].values()) == expected)
    check("工作日默认10题，摘要只突出今天组成与开始入口", (dashboard["plan"]["is_weekend"] or expected == 10)
          and f"今天{expected}题" in page.locator("#today-status").inner_text()
          and "目标记忆预测" not in page.locator("#today-status").inner_text())
    check("节奏条显示14天，休息日留空柱", page.locator("#today-rhythm li").count() == 14
          and page.locator('#today-rhythm li[data-when="past"] [data-level="0"]').count() > 0
          and "休" not in page.locator("#today-rhythm").inner_text())
    page.locator("#today-why").click()
    why = page.locator("dialog.ui-drawer[open]")
    why.wait_for()
    check("解释展示练习量、积压与基础价值的实际约束", all(text in why.inner_text()
          for text in ("工作日", "新题", "积压", "配额", "计划占位", "重练名额", "科目均衡", "补位")))
    page.keyboard.press("Escape")
    why.wait_for(state="hidden")
    check("解释抽屉关闭后焦点还原", page.locator("#today-why").evaluate("el => el === document.activeElement"))
    page.locator("#today-tips > summary").click()
    page.locator(f"{WELCOME} [data-action='schedule.todayDismiss']").click()
    page.locator(WELCOME).wait_for(state="hidden")
    page.reload()
    page.locator("#today-status").wait_for()
    check("关闭欢迎回来提示后当天刷新也隐藏", page.locator(WELCOME).count() == 0)
    debounce_and_race(page, check)

    pip = page.locator(PIPS).first
    pip.focus()
    check("聚焦题位同步突出题卡", page.locator(f"{CARDS}[data-active]").count() == 1)
    target = pip.get_attribute("aria-controls")
    pip.click()
    page.locator(f"#{target} [data-preview-kind=full] .q-md").wait_for()
    check("点击题位按稳定身份展开题干且只展开一道", page.locator(f"#{target} button[aria-expanded=true]").count() == 1
          and page.locator("#today-groups [data-preview-kind=full]").count() == 1)
    page.locator("#today-tidy").click()
    tidy = page.locator("dialog.ui-drawer[open]")
    tidy.wait_for()
    check("建议整理显示顽固题和连错信息", stubborn in tidy.inner_text() and "连错 3 次" in tidy.inner_text())
    tidy.locator("[data-action='schedule.todaySuspend']").click()
    confirm = page.locator("dialog[open]:not(.ui-drawer)")
    confirm.get_by_role("button", name="停用", exact=True).click()
    tidy.get_by_text(stubborn, exact=True).wait_for(state="hidden")
    check("用户逐题停用后投影和推荐刷新", next(item for item in http(base, "/api/stats")["items"]
          if item["uid"] == stubborn)["suspended"])
    page.keyboard.press("Escape")
    tidy.wait_for(state="hidden")
    page.fill(STEP, "10")
    expect_count(page, 10)
    new_ids = {item["question_id"] for item in http(base, "/api/recommend?count=10&due_count=0&prof_count=0")["today"]["items"]
               if item["recall"] is None}
    with page.expect_response("**/api/confirm-schedule") as created:
        page.locator("#today-generate").click()
    session_id = created.value.json()["session_id"]
    check("生成正式计划并打开正确详情", created.value.ok and session_id.startswith("EXP-"))
    page.wait_for_function("session => document.querySelector('#sch-plan-detail')?.innerText.includes(session)",
                           arg=session_id)
    pending = http(base, "/api/recommend?count=10&due_count=0&prof_count=0")["today"]
    selected_ids = [item["question_id"] for item in created.value.request.post_data_json["selected"]]
    check("已有计划题占名额并从后续推荐排除", pending["plan"]["pending_in_plans"] == 10
          and any(warning["code"] == "plans_pending" for warning in pending["plan"]["warnings"])
          and set(selected_ids).isdisjoint(item["question_id"] for item in pending["items"]))
    new_index = next(index for index, question_id in enumerate(selected_ids) if question_id in new_ids)
    page.locator("[data-action='schedule.feedback']").click()
    page.locator(".fbw-q").nth(new_index).click()
    page.locator(".fbw-panel__title").wait_for()
    page.locator(".fbw-panel__title").click()
    page.keyboard.press("1")
    page.keyboard.press("9")
    with page.expect_response(lambda response: urlsplit(response.url).path == "/api/feedback") as submitted:
        page.locator("[data-action='feedback.submit']").click()
    page.locator(RESULT).wait_for()
    result = submitted.value.json()["results"][0]
    result_text = page.locator(RESULT).inner_text()
    check("首次高分答对直接击杀，结果显示下次见和动态档位",
          result["stage"] > 0 and result["next_review_date"] and "下次见" in result_text
          and "已击杀" in result_text and f"第 {result['stage']} 档" in result_text)
    check("反馈结果汇总本批练习", "击杀" in page.locator(".fbw-result__summary").inner_text())
    page.locator("dialog[open] [data-dialog-ok]").click()
    open_app(page, base, "schedule")
    arrange_tab = page.locator("#sch-tab-arrange")
    if arrange_tab.get_attribute("aria-selected") != "true":
        arrange_tab.click()
    page.wait_for_function("() => document.querySelector('#today-tips')?.textContent.includes('已有计划')")
    check("反馈后可回到今日推荐继续安排", page.locator("#today-status").is_visible())
    check("主路径无页面脚本错误", not errors)


def screenshots(browser, base, out, check):
    for theme in ("light", "dark"):
        context = browser.new_context(color_scheme=theme, reduced_motion="reduce")
        context.add_init_script(f"localStorage.setItem('omrs-theme', '{theme}')")
        page = context.new_page()
        for width in (320, 390, 1024, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            open_app(page, base, "schedule")
            page.locator("#today-status").wait_for()
            assert page.locator("html").get_attribute("data-theme") == theme
            page.fill(STEP, "30")
            expect_count(page, 30)
            state = page.locator("#today-panel").evaluate("""panel => ({
              overflow: document.documentElement.scrollWidth > innerWidth + 1 || panel.scrollWidth > panel.clientWidth + 1,
              animations: panel.getAnimations({subtree: true}).length
            })""")
            check(f"{width}px {theme} 无横向溢出且减少动效生效", not state["overflow"] and not state["animations"])
            check(f"{width}px {theme} 节奏条保留业务日且窄屏只看今后7天",
                  page.locator("#today-rhythm li:visible").count() == (7 if width <= 760 else 14))
            page.screenshot(path=str(out / f"adaptive-schedule-{theme}-{width}.png"), full_page=True)
        context.close()


def main():
    from playwright.sync_api import sync_playwright

    configured_out = os.environ.get("OMRS_E2E_SHOTS")
    out = Path(configured_out or mkdtemp(prefix="omrs-adaptive-schedule-shots-"))
    out.mkdir(parents=True, exist_ok=True)
    names = []

    def check(name, result):
        assert result, name
        names.append(name)
        print(f"通过 {name}", flush=True)

    with TemporaryDirectory(prefix="omrs-adaptive-schedule-e2e-") as tmp:
        vault = str(Path(tmp) / "vault")
        stubborn = fixture(vault, business_today())
        server, port = start_server(str(ROOT), vault, str(out / "server.log"))
        base = f"http://127.0.0.1:{port}"
        try:
            with sync_playwright() as playwright:
                browser = launch_chromium(playwright)
                context = browser.new_context(viewport={"width": 1440, "height": 900})
                main_path(context.new_page(), base, stubborn, check)
                context.close()
                screenshots(browser, base, out, check)
        finally:
            server.terminate()
            server.wait(timeout=10)
    print(f"E2E adaptive_schedule：{len(names)} 项通过，证据 {out}")


if __name__ == "__main__":
    main()
