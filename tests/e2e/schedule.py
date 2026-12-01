"""P6 主路径 E2E：复习调度（assets/app/features/schedule）与 Session 所有权（assets/app/domain/sessions.js）。

    python3 tests/e2e/schedule.py        # 全部通过退出码 0；没有 playwright 退出码 2

自建 fixture Vault 与隔离实例，用 /api/confirm-schedule 建 Session。覆盖：标签栏（点击、←/→/Home/End、待完成计数）；
「已有计划」筛选、搜索、详情、预览、录入结果、导出屏幕版、后开的详情不被旧响应覆盖；删除（确认期间不重复请求、取消保留、
业务错误保留、成功移除并刷新）；刷新失败与重试；全题库导出的来处与返回；入口（生成计划后打开它、schedule:open-plan 事件、空推荐「查看已有计划」）；
旧 SESSIONS 是 domain 快照的镜像；手机列表 / 详情切换；桌面 / 手机 × 浅 / 深审计（只审本页原生部分 #sch-app）。
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_spec = importlib.util.spec_from_file_location("visual_run", os.path.join(ROOT, "tests", "visual", "run.py"))
visual = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(visual)

AUDIT = """(minTarget) => {
  const root = document.getElementById('sch-app');
  const shown = [...root.querySelectorAll('*')].filter(e => e.offsetParent);
  const txt = e => [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
  const sizes = [...new Set(shown.filter(txt).map(e => parseFloat(getComputedStyle(e).fontSize)))].sort((a, b) => a - b);
  const hit = e => ['BUTTON', 'SELECT', 'INPUT', 'SUMMARY'].includes(e.tagName) || e.hasAttribute('data-action');
  const small = shown.filter(hit).filter(e => { const r = e.getBoundingClientRect(); return r.width && r.height < minTarget && e.type !== 'checkbox' && !e.classList.contains('ui-segmented__input'); })
    .map(e => `${e.tagName}.${e.className}:${Math.round(e.getBoundingClientRect().height)}`);
  const over = shown.filter(e => e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflowX === 'visible')
    .map(e => `${e.tagName}.${e.className}:${e.clientWidth}/${e.scrollWidth}`);
  return { sizes, small, inline: root.querySelectorAll('[style]').length, handlers: root.querySelectorAll('[onclick]').length, over,
           overflow: document.documentElement.scrollWidth > innerWidth + 1 };
}"""
READY = "() => document.querySelector('#sch-tab-plans') && typeof REC_LOADING !== 'undefined' && !REC_LOADING"


def http(port, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=10))


def make_session(port, uids):
    before = {s["session_id"] for s in http(port, "/api/sessions")["sessions"]}
    http(port, "/api/confirm-schedule", {"selected": [{"uid": u, "source": "due"} for u in uids], "persist": True})
    return [s for s in http(port, "/api/sessions")["sessions"] if s["session_id"] not in before][0]["session_id"]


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


def open_schedule(page, base):
    page.goto(f"{base}/?t={os.urandom(3).hex()}#/schedule", wait_until="networkidle")
    return wait(page, READY)


def plans(page):
    page.click("#sch-tab-plans")
    return wait(page, "() => !document.getElementById('recommend-panel-v2') && document.getElementById('sch-plans')")


def wait_for_new_plan(page, session_id, count):
    return wait(page, """({id, count}) => {
        const detail = document.getElementById('sch-plan-detail');
        return document.getElementById('sch-tab-plans')?.getAttribute('aria-selected') === 'true'
            && document.getElementById('sch-plan-filter')?.value === 'active'
            && detail?.querySelector('[data-sid]')?.dataset.sid === id
            && detail.querySelectorAll('.schd-q').length === count;
    }""", arg={"id": session_id, "count": count}, timeout=10000)


def run_main(page, base, port, sids, results):
    def check(name, ok, detail=""):
        results.append((name, bool(ok), str(detail)))
    ev = page.evaluate
    check("首屏：默认「安排复习」，旧推荐区可见、「已有计划」未渲染", open_schedule(page, base)
          and ev("!!document.getElementById('recommend-panel-v2')?.offsetParent && !document.getElementById('sch-plans') && !document.getElementById('export-panel')"))
    check("待完成计数 = 未结束的 Session 数；旧 SESSIONS 是 domain 快照的镜像",
          ev("document.querySelector('.schd-count').textContent") == f"待完成 {len(sids)}" and ev("Array.isArray(SESSIONS) && SESSIONS.length") == len(sids))
    page.focus("#sch-tab-arrange")
    page.keyboard.press("ArrowRight")
    k1 = wait(page, "() => document.getElementById('sch-tab-plans')?.getAttribute('aria-selected') === 'true' && document.activeElement.id === 'sch-tab-plans'")
    page.keyboard.press("Home")
    k2 = wait(page, "() => SCH_VIEW === 'arrange' && document.activeElement.id === 'sch-tab-arrange'")
    check("标签页键盘：→ 到「已有计划」，Home 回「安排复习」，焦点跟随", k1 and k2)
    plans(page)
    check("「已有计划」列出待完成计划", ev("document.querySelectorAll('.schd-plan').length") == len(sids))
    page.select_option("#sch-plan-filter", "completed")
    empty_ok = wait(page, "() => !document.querySelector('.schd-plan') && document.querySelector('#sch-plans .ui-empty')")
    page.select_option("#sch-plan-filter", "all")
    page.fill("#sch-plan-search", sids[1][-6:])
    one = wait(page, "() => document.querySelectorAll('.schd-plan').length === 1")
    page.fill("#sch-plan-search", "")
    check("筛选「已完成」为空状态；「全部」+ 搜索编号只剩一条", empty_ok and one)
    # 后开的详情不被先发的旧响应覆盖
    def slow(route):
        time.sleep(1.2)
        route.continue_()
    page.route(f"**/api/session?id={sids[0]}", slow)
    page.click(f'.schd-plan[data-arg="{sids[0]}"]')
    page.click(f'.schd-plan[data-arg="{sids[1]}"]')
    wait(page, "id => document.getElementById('sch-plan-detail').textContent.includes(id)", arg=sids[1])
    page.wait_for_timeout(1600)
    sid = ev("document.querySelector('#sch-plan-detail [data-sid]')?.dataset.sid")
    page.unroute(f"**/api/session?id={sids[0]}")
    check("后开的计划详情不被先发的旧响应覆盖", sid == sids[1], [sid, sids])
    page.click(f'.schd-plan[data-arg="{sids[0]}"]')
    wait(page, "() => document.querySelectorAll('#sch-plan-detail .schd-q').length > 0")
    n = ev("document.querySelectorAll('#sch-plan-detail .schd-q').length")
    check("详情：题目行数与计划一致，显示「已录 0 与原计划题数」", n == 3 and "已录 0 · 待录 3" in ev("document.getElementById('sch-plan-detail').textContent"), n)
    page.click('#sch-plan-detail [data-action="schedule.preview"] >> nth=0')
    ok = wait(page, "() => document.querySelector('dialog[open] [data-qv-uid]')")
    ev("closeModal()")
    wait(page, "() => !document.querySelector('dialog[open]:not(.is-closing)')")
    check("「预览」打开题目弹窗", ok)
    page.click('[data-action="schedule.export"]')
    page.click('#schedule-export-dialog [name="variant"][value="screen"] + span')
    ev("__omrs.emit('sessions')")
    kept = ev("[document.getElementById('answers').checked, document.querySelector('input[name=variant]:checked').value]")
    check("导出参数面板在页面重绘后保留", kept == [True, "screen"], kept)
    with page.expect_download() as info:
        page.click('#schedule-export-dialog [data-dialog-ok]')
    wait(page, "() => !document.getElementById('schedule-export-dialog')")
    check("导出屏幕版：下载 HTML", info.value.suggested_filename.endswith(".html"), info.value.suggested_filename)
    page.click('[data-action="schedule.feedback"]')
    check("「录入结果」→ 反馈录入并选中该计划", wait(page, "id => location.hash === '#/feedback' && ACTIVE_FB_SESSION === id", arg=sids[0]))


def run_delete(page, base, port, sids, results):
    def check(name, ok, detail=""):
        results.append((name, bool(ok), str(detail)))
    ev = page.evaluate
    open_schedule(page, base)
    plans(page)
    page.click(f'.schd-plan[data-arg="{sids[1]}"]')
    wait(page, "() => document.querySelector('#sch-plan-detail .schd-q')")
    posts = []
    page.on("request", lambda r: posts.append(r.url) if "/api/session/delete" in r.url else None)
    page.click('[data-action="schedule.remove"]')
    wait(page, "() => document.querySelector('dialog[open] [data-dialog-cancel]')")
    busy = ev("document.querySelector('[data-action=\"schedule.remove\"]').disabled")
    page.click("dialog[open] [data-dialog-cancel]")
    wait(page, "() => !document.querySelector('dialog[open]:not(.is-closing)')")
    check("删除确认期间按钮置忙；取消后不发请求、计划保留", busy and not posts and ev("document.querySelectorAll('.schd-plan').length") == len(sids))
    page.route("**/api/session/delete", lambda r: r.fulfill(content_type="application/json", body='{"status":"error","deleted":false}'))
    page.click('[data-action="schedule.remove"]')
    page.click("dialog[open] [data-dialog-ok]")
    err = wait(page, "() => document.body.textContent.includes('删除失败') && !document.querySelector('[data-action=\"schedule.remove\"]').disabled")
    page.unroute("**/api/session/delete")
    check("删除业务错误：提示失败，计划保留、按钮恢复可用", err and ev("document.querySelectorAll('.schd-plan').length") == len(sids))
    page.click('[data-action="schedule.remove"]')
    page.click("dialog[open] [data-dialog-ok]")
    gone = wait(page, "id => !document.querySelector(`.schd-plan[data-arg=\"${id}\"]`) && !SESSIONS.some(s => s.session_id === id)", arg=sids[1])
    check("删除成功：列表与旧 SESSIONS 都去掉该计划，详情回到空状态，服务端也没有了",
          gone and ev("!!document.querySelector('#sch-plan-detail .ui-empty')") and sids[1] not in [s["session_id"] for s in http(port, "/api/sessions")["sessions"]],
          ev("[document.querySelectorAll('.schd-plan').length, SESSIONS.map(s => s.session_id), document.getElementById('sch-plan-detail').textContent.slice(0, 60)]"))
    wait(page, "() => !document.querySelector('[data-action=\"schedule.remove\"]')")
    page.route("**/api/sessions?include_unavailable=1", lambda r: r.fulfill(status=503, content_type="application/json", body='{"msg":"测试离线"}'))
    page.click('[data-action="schedule.refresh"] >> nth=0')
    failed = wait(page, "() => document.getElementById('sch-session-status').textContent.includes('计划加载失败：测试离线')")
    kept = ev("document.querySelectorAll('.schd-plan').length")
    page.unroute("**/api/sessions?include_unavailable=1")
    page.click('#sch-session-status [data-action="schedule.refresh"]')
    check("刷新失败显示原因与「重试」、列表保留；重试后状态行清空", failed and kept >= 1 and wait(page, "() => !document.getElementById('sch-session-status').textContent.trim()"), kept)


def run_legacy(page, base, results):
    def check(name, ok, detail=""):
        results.append((name, bool(ok), str(detail)))
    ev = page.evaluate
    open_schedule(page, base)
    plans(page)
    page.click('.schd-top [data-action="schedule.view"][data-arg="export"]')
    e1 = wait(page, "() => document.getElementById('export-panel') && SCH_EXPORT_RETURN === 'plans' && !document.getElementById('sch-plans')")
    page.click('#export-panel [data-action="schedule.view"][data-arg="back"]')
    check("全题库导出：记住来处，「返回」回到「已有计划」", e1 and wait(page, "() => document.getElementById('sch-tab-plans')?.getAttribute('aria-selected') === 'true' && document.getElementById('sch-plans') && !document.getElementById('export-panel')"))
    page.click("#sch-tab-arrange")
    wait(page, "() => !REC_LOADING && REC_DATA_V2 && REC_DATA_V2.length")
    page.fill("#rec-target-count", "1")
    page.click("#rec-suggest")
    with page.expect_response("**/api/confirm-schedule") as created:
        page.click("#rec-confirm")
    sid = created.value.json()["session_id"]
    check("单题生成正式计划并自动打开正确详情", created.value.ok and sid.startswith("EXP-") and wait_for_new_plan(page, sid, 1), sid)
    ev("window.__omrs.router.go('dashboard')")
    ev(f"window.__omrs.router.go('schedule'); window.__omrs.emit('schedule:open-plan', {json.dumps(sid)})")
    check("schedule:open-plan：从别的页切过来并打开该计划",
          wait(page, "id => location.hash === '#/schedule' && document.getElementById('sch-plan-detail').textContent.includes(id)", arg=sid))
    page.route("**/api/recommend?*", lambda r: r.fulfill(content_type="application/json", body='{"due":[],"proficiency":[]}'))
    page.click("#sch-tab-arrange")
    shown = wait(page, "() => !REC_LOADING && document.getElementById('rec-unified-list-v2').textContent.includes('查看已有计划')")
    page.unroute("**/api/recommend?*")
    manual = page.locator("#rec-manual-pick")
    if not manual.evaluate("el => el.open"):
        manual.locator(":scope > summary").click()
    page.get_by_role("button", name="查看已有计划", exact=True).click()
    check("从别的工作区切回「安排复习」会重拉推荐；空推荐「查看已有计划」切到计划", shown and wait(page, "() => document.getElementById('sch-tab-plans')?.getAttribute('aria-selected') === 'true'"))



def run_arrange(page, base, port, results):
    def check(name, ok, detail=""):
        results.append((name, bool(ok), str(detail)))
    ev = page.evaluate
    page.add_init_script("try{localStorage.removeItem('omrs-schedule-view')}catch(e){}")
    open_schedule(page, base)
    check("手动挑题默认折叠、空选择不渲染底栏", ev("!document.querySelector('#rec-manual-pick').open && !document.querySelector('#rec-selection-bar-v2')"))
    n = ev("REC_DATA_V2.length")
    check("安排复习原生渲染：候选行数 = 可安排题数，摘要一致", ev("document.querySelectorAll('.schd-cand').length") == n
          and ev("document.getElementById('rec-summary-v2').textContent") == f"当前显示 {n} 题 · 可安排 {n} 题", n)
    page.fill("#rec-target-count", "10")
    page.wait_for_function("() => document.querySelectorAll('#today-groups [data-card-key]').length === 10")
    page.click("#rec-suggest")
    sel = ev("document.getElementById('rec-selected-count-v2').textContent")
    subject = ev("document.querySelector('#rec-subject-v2 option:nth-child(2)').value")
    page.select_option("#rec-subject-v2", subject)
    kept = ev("document.getElementById('rec-selected-count-v2').textContent")
    chip = ev("document.getElementById('rec-filter-chips').textContent")
    page.get_by_role("button", name="清除筛选", exact=True).first.click()
    check("按建议选择 10 题；换科目不丢选择、出现可移除的筛选 chip；清除筛选恢复", sel == "已选 10 题" and kept == sel and f"科目 {subject}" in chip
          and ev("document.querySelectorAll('.schd-cand').length") == n, [sel, kept, chip])
    page.click("#rec-view-gallery")
    g = wait(page, "() => document.querySelector('.schd-cands[data-view=\"gallery\"] .schd-cand__preview .q-md')")
    ev("__omrs.emit('schedule:render')")
    same = ev("!!document.querySelector('.schd-cand__preview .q-md')")
    check("画廊：题面懒加载进挂载点，重绘后题面不丢（data-morph=skip）", g and same)
    page.click("#rec-view-list")
    posts = []
    page.on("request", lambda r: posts.append(r.url) if "/api/confirm-schedule" in r.url else None)
    before = len(http(port, "/api/sessions")["sessions"])
    with page.expect_response("**/api/confirm-schedule") as created:
        ev("(() => { const b = document.getElementById('rec-confirm'); b.click(); b.click(); })()")
    sid = created.value.json()["session_id"]
    made = created.value.ok and wait_for_new_plan(page, sid, 10)
    page.click("#sch-tab-arrange")
    cleared = wait(page, """() => !document.querySelector('#rec-selection-bar-v2')
        && !document.querySelector('#rec-confirm')""")
    check("十题生成计划：双击只提交一次，自动打开新计划并清空选题",
          made and cleared and len(posts) == 1 and len(http(port, "/api/sessions")["sessions"]) == before + 1,
          {"session_id": sid, "opened": made, "cleared": cleared, "requests": len(posts)})


def run_export(page, base, port, results):
    def check(name, ok, detail=""):
        results.append((name, bool(ok), str(detail)))
    ev = page.evaluate
    open_schedule(page, base)
    page.click('.schd-top [data-action="schedule.view"][data-arg="export"]')
    wait(page, "() => document.getElementById('export-summary')")
    total = len([i for i in http(port, "/api/stats")["items"] if not i.get("suspended")])
    check("全题库导出原生渲染：默认筛出全部未停用题", ev("document.getElementById('export-summary').textContent") == f"已筛出 {total} 题，已选择 0 题。")
    page.click('[data-action="schedule.xexport"]')
    check("没选题就导出：页内提示「请选择至少 1 道题」", wait(page, "() => document.getElementById('export-status').textContent.includes('请选择至少 1 道题')"))
    subject = ev("document.querySelector('#pick-subject option:nth-child(2)').value")
    page.select_option("#pick-subject", subject)
    n = ev("document.querySelectorAll('.schd-xpick .schd-xrow').length")
    page.click('[data-action="schedule.xaddFiltered"]')
    page.select_option("#pick-subject", "")
    m = ev("document.querySelectorAll('.schd-xsel .schd-xrow').length")
    page.click('.schd-xpick .schd-xrow:not(.is-selected) [data-action="schedule.xtoggle"] >> nth=0')
    check("按科目「选择当前筛选」加入该科目全部题；逐题「加入」追加到末尾", m == n and ev("document.querySelectorAll('.schd-xsel .schd-xrow').length") == n + 1, [subject, n, m])
    page.click("#export-view-gallery")
    page.locator(".schd-xgrid").scroll_into_view_if_needed()
    check("画廊式：题面懒加载进卡片", wait(page, "() => document.querySelector('.schd-xcard__preview .q-md')"))
    page.click("#export-view-flat")
    page.click('[data-action="schedule.xexport"]')
    page.click('[name="variant"][value="screen"] + span')
    screen = ev("[document.getElementById('answers').checked, document.getElementById('answers').disabled, document.getElementById('gap').disabled]")
    with page.expect_download() as info:
        page.click('#schedule-export-dialog [data-dialog-ok]')
    wait(page, "() => !document.getElementById('schedule-export-dialog')")
    ok = info.value.suggested_filename
    check("屏幕版：面板强制附带答案、禁用留白；确认后下载并显示结果", screen == [True, True, True] and ok.endswith(".html")
          and wait(page, "() => document.getElementById('export-status').textContent.includes('已导出')"), [screen, ok])
    page.click('[data-action="schedule.xexport"]')
    page.click('[name="variant"][value="a4"] + span')
    page.fill("#gap", "2")
    page.click('[name="columns"][value="one"] + span')
    with page.expect_download() as info:
        page.click('#schedule-export-dialog [data-dialog-ok]')
    wait(page, "() => !document.getElementById('schedule-export-dialog')")
    check("A4：面板选择单栏后导出，文件名带 a4", "a4" in info.value.suggested_filename, info.value.suggested_filename)
    with tempfile.TemporaryDirectory(prefix="omrs-schedule-a4-") as output:
        path = os.path.join(output, "a4.html")
        info.value.save_as(path)
        printed = page.context.new_page()
        try:
            printed.goto("file://" + path)
            printed.wait_for_function("window.__OMRS_RESULT?.errors?.length || !document.getElementById('btnPrint').disabled")
            layout = printed.evaluate("window.__OMRS_RESULT")
            overflow = printed.evaluate("""() => [...document.querySelectorAll('.col')].some(col =>
                [...col.children].some(node => node.getBoundingClientRect().bottom > col.getBoundingClientRect().bottom + .03))""")
            pdf = printed.pdf(prefer_css_page_size=True)
            check("下载的 A4 离线打开：字体就绪、无栏底溢出、PDF 页数一致",
                  not layout["errors"] and not overflow and not printed.locator("#btnPrint").is_disabled()
                  and len(re.findall(rb"/Type /Page\b", pdf)) == layout["pages"], layout)
        finally:
            printed.close()
    page.route("**/api/export", lambda r: r.fulfill(status=400, content_type="application/json", body='{"msg":"题目不存在"}'))
    page.click('[data-action="schedule.xexport"]')
    page.click('#schedule-export-dialog [data-dialog-ok]')
    check("导出失败：面板显示原因并保留参数", wait(page, "() => document.querySelector('#schedule-export-dialog [role=alert]')?.textContent.includes('题目不存在')"))
    page.click('#schedule-export-dialog [data-dialog-cancel] >> nth=0')
    wait(page, "() => !document.getElementById('schedule-export-dialog')")
    page.unroute("**/api/export")
    page.click('[data-action="schedule.xremoveFiltered"]')
    check("「移除当前筛选」（未筛选时 = 全部）清空已选", ev("document.querySelectorAll('.schd-xsel .schd-xrow').length") == 0)

def run_pause(page, base, port, results):
    """真实页面暂停、刷新续存、部分进度、冲突与恢复；截图只写临时目录。"""
    def check(name, ok):
        results.append((name, bool(ok), ''))
    occupied = {uid for session in http(port, '/api/sessions')['sessions'] if session['status'] == 'active'
                for uid in session['uids']}
    uids = [q['uid'] for q in http(port, '/api/stats')['items'] if not q.get('suspended') and q['uid'] not in occupied][:2]
    sid = make_session(port, uids)
    other = None
    shots = tempfile.mkdtemp(prefix='omrs-schedule-pause-shots-')
    print('暂停调度截图：' + shots)
    try:
        http(port, '/api/feedback', {'session_id': sid, 'feedbacks': [{'uid': uids[0], 'is_correct': True, 'sub_score': 5}]})
        open_schedule(page, base)
        plans(page)
        page.select_option('#sch-plan-filter', 'active')
        page.click(f'.schd-plan[data-arg="{sid}"]')
        page.get_by_role('button', name='暂停调度', exact=True).wait_for()
        page.screenshot(path=os.path.join(shots, 'active-desktop.png'), full_page=True)
        page.route('**/api/session/pause', lambda r: r.fulfill(status=503, content_type='application/json', body='{"msg":"暂停测试离线"}'))
        page.get_by_role('button', name='暂停调度', exact=True).click()
        check('暂停请求失败保留原计划与进度，按钮恢复', wait(page, "() => document.body.textContent.includes('暂停失败') && !document.querySelector('[data-action=\"schedule.pause\"]').disabled")
              and http(port, '/api/session?id=' + sid)['status'] == 'active')
        page.unroute('**/api/session/pause')
        pending = []
        page.route('**/api/session/pause', lambda route: pending.append(route))
        page.get_by_role('button', name='暂停调度', exact=True).click()
        wait(page, "() => document.querySelector('[data-action=\"schedule.pause\"]').disabled")
        page.evaluate("document.querySelector('[data-action=\"schedule.pause\"]').click()")
        check('暂停请求期间按钮置忙，重复点击只提交一次', len(pending) == 1)
        pending[0].continue_()
        page.get_by_role('button', name='恢复调度', exact=True).wait_for()
        page.unroute('**/api/session/pause')
        check('暂停后移入已暂停筛选，保留部分反馈并禁用录入、允许导出',
              page.input_value('#sch-plan-filter') == 'paused'
              and '已录 1 · 待录 1' in page.locator('#sch-plan-detail').inner_text()
              and page.locator('[data-action="schedule.feedback"]').is_disabled()
              and page.locator('[data-action="schedule.export"]').first.is_enabled())
        page.screenshot(path=os.path.join(shots, 'paused-desktop.png'), full_page=True)
        page.reload(wait_until='networkidle')
        plans(page)
        page.select_option('#sch-plan-filter', 'paused')
        page.click(f'.schd-plan[data-arg="{sid}"]')
        page.get_by_role('button', name='恢复调度', exact=True).wait_for()
        check('刷新后暂停状态和已录入进度仍保留', '已录 1 · 待录 1' in page.locator('#sch-plan-detail').inner_text())
        other = make_session(port, uids[1:])
        page.get_by_role('button', name='恢复调度', exact=True).click()
        check('恢复占用冲突时保留暂停状态并提示关联计划', wait(page, "() => document.body.textContent.includes('恢复失败') && !document.querySelector('[data-action=\"schedule.pause\"]').disabled")
              and http(port, '/api/session?id=' + sid)['status'] == 'paused')
        http(port, '/api/session/delete', {'session_id': other})
        other = None
        page.get_by_role('button', name='恢复调度', exact=True).click()
        page.get_by_role('button', name='暂停调度', exact=True).wait_for()
        wait(page, "() => !document.querySelector('[data-action=\"schedule.pause\"]').disabled && !document.querySelector('[data-action=\"schedule.feedback\"]').disabled")
        check('恢复后返回待完成并可继续录入，原进度不变', page.input_value('#sch-plan-filter') == 'active'
              and page.locator('[data-action="schedule.feedback"]').is_enabled()
              and '已录 1 · 待录 1' in page.locator('#sch-plan-detail').inner_text())
        page.set_viewport_size({'width': 390, 'height': 844})
        page.get_by_role('button', name='暂停调度', exact=True).click()
        page.get_by_role('button', name='恢复调度', exact=True).wait_for()
        page.screenshot(path=os.path.join(shots, 'paused-mobile.png'), full_page=True)
        check('手机暂停详情及恢复按钮可见，无横向溢出', page.get_by_role('button', name='恢复调度', exact=True).is_visible()
              and not page.evaluate('document.documentElement.scrollWidth > innerWidth + 1'))
        page.evaluate("window.__omrs.router.go('feedback')")
        page.locator('#fb-session-picker').wait_for()
        page.select_option('#fb-session-picker', sid)
        check('反馈页显示暂停恢复提示并隐藏提交按钮', wait(page, """() =>
            document.querySelector('.fbw-bar__info')?.textContent.includes('计划已暂停，恢复后可继续录入')
            && !document.querySelector('[data-action="feedback.submit"]')"""))
        page.evaluate("window.__omrs.router.go('schedule')")
        page.get_by_role('button', name='恢复调度', exact=True).wait_for()
        page.get_by_role('button', name='恢复调度', exact=True).click()
        page.get_by_role('button', name='暂停调度', exact=True).wait_for()
    finally:
        page.unroute('**/api/session/pause')
        page.set_viewport_size({'width': 1440, 'height': 900})
        if other:
            http(port, '/api/session/delete', {'session_id': other})
        http(port, '/api/session/delete', {'session_id': sid})


def run_mobile(browser, base, results):
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    ctx.add_init_script(path=os.path.join(ROOT, "tests/e2e/p8_test_modules.js"))
    page = ctx.new_page()
    open_schedule(page, base)
    plans(page)
    list_only = page.evaluate("() => !!document.querySelector('.schd-list').offsetParent && !document.getElementById('sch-plan-detail').offsetParent")
    page.click(".schd-plan >> nth=0")
    detail = wait(page, "() => !document.querySelector('.schd-list').offsetParent && document.querySelector('#sch-plan-detail .schd-q')")
    page.click('[data-action="schedule.back"]')
    back = wait(page, "() => document.querySelector('.schd-list').offsetParent")
    results.append(("手机：先列表，点计划进详情，「返回计划列表」回来；无横向溢出", list_only and detail and back
                    and not page.evaluate("document.documentElement.scrollWidth > innerWidth + 1"), ""))
    ctx.close()


def main():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("跳过：没有安装 playwright")
        return 2
    work = tempfile.mkdtemp(prefix="omrs-e2e-schedule-")
    subprocess.run([sys.executable, os.path.join(ROOT, "tests", "fixtures", "make_vault.py"), "--out", os.path.join(work, "full")], check=True, capture_output=True)
    proc, port = visual.start_server(ROOT, os.path.join(work, "full"), os.path.join(work, "full.log"))
    base = f"http://127.0.0.1:{port}"
    uids = [i["uid"] for i in http(port, "/api/stats")["items"] if not i.get("suspended")]
    sids = [make_session(port, uids[0:3]), make_session(port, uids[3:5])]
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
            guarded(results, "主路径", lambda: run_main(page, base, port, sids, results))
            guarded(results, "删除与刷新", lambda: run_delete(page, base, port, sids, results))
            guarded(results, "旧入口", lambda: run_legacy(page, base, results))
            guarded(results, "安排复习", lambda: run_arrange(page, base, port, results))
            guarded(results, "全题库导出", lambda: run_export(page, base, port, results))
            guarded(results, "暂停与恢复", lambda: run_pause(page, base, port, results))
            results.append(("桌面：页面脚本错误为 0", not errors, "; ".join(errors[:3])))
            ctx.close()
            guarded(results, "手机", lambda: run_mobile(browser, base, results))
            for theme in ("light", "dark"):
                for label, size, target in (("桌面", (1440, 900), 28), ("手机", (390, 844), 40)):
                    c = browser.new_context(viewport={"width": size[0], "height": size[1]})
                    c.add_init_script(path=os.path.join(ROOT, "tests/e2e/p8_test_modules.js"))
                    c.add_init_script(f"try{{localStorage.setItem('omrs-theme','{theme}')}}catch(e){{}}")
                    pg = c.new_page()
                    open_schedule(pg, base)
                    b = pg.evaluate(AUDIT, target)
                    pg.click('.schd-top [data-action="schedule.view"][data-arg="export"]')
                    wait(pg, "() => document.getElementById('export-summary')")
                    pg.click('[data-action="schedule.xaddFiltered"]')
                    c2 = pg.evaluate(AUDIT, target)
                    ok2 = len(c2["sizes"]) <= 6 and min(c2["sizes"]) >= 12 and not c2["small"] and not c2["inline"] and not c2["handlers"] and not c2["over"] and not c2["overflow"]
                    results.append((f"审计「全题库导出」{label} · {'浅色' if theme == 'light' else '深色'}：字号 ≤6 且 ≥12px、可点目标 ≥{target}、无行内样式与 onclick、无溢出", ok2, str(c2)))
                    pg.click('#export-panel [data-action="schedule.view"][data-arg="back"]')
                    ok = len(b["sizes"]) <= 6 and min(b["sizes"]) >= 12 and not b["small"] and not b["inline"] and not b["handlers"] and not b["over"] and not b["overflow"]
                    results.append((f"审计「安排复习」{label} · {'浅色' if theme == 'light' else '深色'}：字号 ≤6 且 ≥12px、可点目标 ≥{target}、无行内样式与 onclick、无溢出", ok, str(b)))
                    plans(pg)
                    pg.click(".schd-plan >> nth=0")
                    wait(pg, "() => document.querySelector('#sch-plan-detail .schd-q')")
                    a = pg.evaluate(AUDIT, target)
                    ok = len(a["sizes"]) <= 6 and min(a["sizes"]) >= 12 and not a["small"] and not a["inline"] and not a["handlers"] and not a["over"] and not a["overflow"]
                    results.append((f"审计 {label} · {'浅色' if theme == 'light' else '深色'}：字号 ≤6 且 ≥12px、可点目标 ≥{target}、无行内样式与 onclick、无溢出", ok, str(a)))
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
    print(f"E2E schedule：{len(results) - len(failed)} 通过 / {len(failed)} 失败")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
