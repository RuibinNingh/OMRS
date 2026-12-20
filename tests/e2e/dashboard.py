"""P6 主路径 E2E：仪表盘（assets/app/features/dashboard）与统计数据所有权（assets/app/domain/data.js）。

    python3 tests/e2e/dashboard.py        # 全部通过退出码 0；没有 playwright 退出码 2

自建 fixture Vault（full 与 empty 两档）与隔离实例，不碰真实数据；用 /api/confirm-schedule 建 Session。覆盖：
数据所有权（旧 DATA 是 store.data 的镜像、reloadData 并发合并、失败保留旧快照、详情缓存只读全局）；「今天」卡与概览的数字；
D8（「今天」是独立卡片、相邻区块之间有间距、主按钮不再通栏）；三类行动去重；低掌握 KPI 的键盘跳转与清除冲突筛选；
最薄弱科目跳题库；实际 Session 占位；最近动态与「完整时间线」；空库与首次加载失败；手机单栏与行尾按钮；桌面 / 手机 × 浅 / 深审计
（字号 ≤6 种、可点目标桌面 ≥28 / 手机 ≥40、无行内样式、无横向溢出）。
"""
import importlib.util
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_spec = importlib.util.spec_from_file_location("visual_run", os.path.join(ROOT, "tests", "visual", "run.py"))
visual = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(visual)

AUDIT = """(minTarget) => {
  const root = document.getElementById('panel-dashboard');
  const shown = [...root.querySelectorAll('*')].filter(e => e.offsetParent);
  const txt = e => [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
  const sizes = [...new Set(shown.filter(txt).map(e => parseFloat(getComputedStyle(e).fontSize)))].sort((a, b) => a - b);
  const hit = e => e.tagName === 'BUTTON' || e.tagName === 'SELECT' || e.tagName === 'SUMMARY' || e.getAttribute('role') === 'button'
    || (e.tagName === 'A' && e.hasAttribute('href')) || e.hasAttribute('onclick') || e.hasAttribute('data-action');
  const small = shown.filter(hit).filter(e => { const r = e.getBoundingClientRect(); return r.width && r.height < minTarget; })
    .map(e => `${e.className}:${Math.round(e.getBoundingClientRect().height)}`);
  return { sizes, small, inline: root.querySelectorAll('[style]').length, handlers: root.querySelectorAll('[onclick]').length,
           overflow: document.documentElement.scrollWidth > innerWidth + 1 };
}"""
READY = "() => document.querySelector('#panel-dashboard [data-dash-ready]') && window.__omrs && window.__omrs.store.get().data"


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


def home(page, base):
    page.goto(f"{base}/?t={os.urandom(3).hex()}#/dashboard", wait_until="networkidle")
    return wait(page, READY)


def run_ownership(page, base, results):
    def check(name, ok, detail=""):
        results.append((name, bool(ok), str(detail)))
    ev = page.evaluate
    check("首屏就绪（data-dash-ready）", home(page, base))
    check("旧 DATA 是 store.data 的镜像（同一对象），reloadData 是 domain 的实现",
          ev("DATA === __omrs.store.get().data && typeof reloadData === 'function' && !('demo' in window)"))
    stats = []
    page.on("request", lambda r: stats.append(r.url) if "/api/stats" in r.url else None)
    ev("Promise.all([reloadData(), reloadData(), reloadData()])")
    check("并发三次 reloadData 只发两次 /api/stats（一次进行中 + 一次补拉）", len(stats) == 2, stats)
    before = ev("DATA.total")
    page.route("**/api/stats", lambda route: route.fulfill(status=503, content_type="application/json", body='{"msg":"服务重启中"}'))
    res = ev("reloadData().then(r => ({ ok: r.ok, msg: r.error && r.error.message, total: DATA.total, same: DATA === __omrs.store.get().data }))")
    page.unroute("**/api/stats")
    check("加载失败保留上一份快照（不再换成演示数据），页面仍显示原数字",
          res == {"ok": False, "msg": "服务重启中", "total": before, "same": True}
          and ev("document.querySelector('.dsh-kpi[data-key=\"total\"] .dsh-kpi__value').textContent") == str(before), res)
    uid = ev("DATA.items[0].uid")
    ev(f"viewQ({json.dumps(uid)})")
    got = wait(page, "u => !!QUESTION_CACHE[u]", arg=uid)
    ev("closeModal()")
    check("详情缓存归 domain：QUESTION_CACHE 是只读全局，看过的题在里面", got and ev("Object.getOwnPropertyDescriptor(window, 'QUESTION_CACHE').set === undefined"))


def run_numbers(page, base, results):
    def check(name, ok, detail=""):
        results.append((name, bool(ok), str(detail)))
    ev = page.evaluate
    home(page, base)
    want = ev("DATA.review_alert.plan")
    got = ev("""() => ({ target: Number(document.querySelector('.dsh-today__value').textContent),
      completion: document.querySelector('[data-today-completion]').textContent,
      composition: [...document.querySelectorAll('[data-today-composition] button')].map(button =>
        [button.dataset.arg, button.querySelector('span').textContent, Number.parseInt(button.querySelector('strong').textContent)]),
      progress: document.querySelector('[data-today-progress]').value,
      pips: document.querySelectorAll('.dsh-today .ui-question-pips').length })""")
    target, done, comp = want["suggested_count"], want["capacity"]["today_done"], want["composition"]
    completion = (f"今天无需新增计划 · 已完成 {done} 题" if target == 0 else
                  f"已完成 {done} 题，超出 {done - target}" if done > target else f"已完成 {done} / {target}")
    composition = [[kind, label, count] for kind, label, count in (
        ("new", "新题", comp.get("new_fresh", 0) + comp.get("new_backlog", 0)), ("review", "复习", comp.get("review", 0)),
        ("killed_review", "击杀复核", comp.get("killed_review", 0)), ("relearn", "重练", comp.get("relearn", 0)), ("early", "提前巩固", comp.get("early", 0)),
    ) if count > 0]
    expected_progress = min(100, max(0, done / target * 100)) if target else 0
    check("「今天」建议、完成、非零分项入口和有界进度均读取后端，不再显示题位点阵",
          got == {"target": target, "completion": completion, "composition": composition, "progress": expected_progress, "pips": 0}, [got, want])
    kp = ev("Object.fromEntries([...document.querySelectorAll('.dsh-kpi')].map(e => [e.dataset.key, e.querySelector('.dsh-kpi__value').textContent]))")
    data = ev("({ total: DATA.total, killed: DATA.killed, attacking: DATA.attacking, avg: DATA.avg_mastery, low: DATA.low_mastery, suspended: DATA.suspended })")
    avg = "—" if data["avg"] is None else f'{math.floor(data["avg"] * 100 + 1e-9)}%'
    check("概览六个数字与 /api/stats 的真实掌握度及低掌握计数一致",
          kp == {"total": str(data["total"]), "killed": str(data["killed"]), "attack": str(data["attacking"]),
                 "avg": avg, "low": str(data["low"]), "suspended": str(data["suspended"])}, kp)
    ev("document.fonts.ready")
    geo = ev("""() => { const t = document.querySelector('.dsh-today'), p = t.nextElementSibling,
        b = t.querySelector('.dsh-today__acts .ui-btn--primary'), cs = getComputedStyle(t);
      return { gap: Math.round(p.getBoundingClientRect().top - t.getBoundingClientRect().bottom), card: cs.borderTopWidth !== '0px' && cs.backgroundColor !== getComputedStyle(document.body).backgroundColor,
               btn: b.getBoundingClientRect().width / t.getBoundingClientRect().width }; }""")
    check("D8：「今天」是独立卡片，与后续区块间距 16px，主按钮不再通栏", geo["gap"] == 16 and geo["card"] and geo["btn"] < 0.3, geo)
    check("行动推荐图标是 SVG（不再用字符当图标）", ev("[...document.querySelectorAll('.dsh-act__icon')].every(e => e.querySelector('svg') && !e.textContent.trim())"))
    actions = ev("[...document.querySelectorAll('.dsh-act')].map(e => e.dataset.key)")
    expected = ev("""() => { const active = DATA.items.filter(i => !i.suspended && !i.archived), out = [];
      if (active.some(i => i.is_leech)) out.push('leech');
      if (active.some(i => i.mastery_semantics === 'answer-v1' && i.mastery != null && i.mastery < .4)) out.push('low_mastery');
      if (DATA.review_alert.plan.warnings.some(w => w.code === 'capacity_short')) out.push('capacity_short');
      return out; }""")
    check("行动只保留真实顽固、严格低掌握和后端容量提示，空时整块隐藏",
          actions == expected and ev("!!document.querySelector('.dsh-plan')") == bool(expected)
          and page.locator(".dsh-plan__more").count() == 0, actions)
    heat = ev("""() => { const cells = [...document.querySelectorAll('.dsh-heat__grid .dsh-heat__cell')];
      const today = new Date(), key = `${today.getFullYear()}-${String(today.getMonth()+1).padStart(2,'0')}-${String(today.getDate()).padStart(2,'0')}`;
      return [cells.length, cells.at(-1)?.dataset.level, Number(DATA.recent_activity?.[key] || 0),
              cells.some(cell => cell.dataset.level !== '0')]; }""")
    check("近 30 天热力 30 格，末格按浏览器当地日期与统计快照着色", heat[0] == 30
          and (heat[1] != "0") == (heat[2] > 0) and heat[3], heat)
    rec = wait(page, "() => document.querySelectorAll('.dsh-recent__row').length > 0")
    check("最近动态加载出行（最多 4 条，按 seq 倒序）", rec and 0 < ev("document.querySelectorAll('.dsh-recent__row').length") <= 4)


def run_navigation(page, base, port, results):
    def check(name, ok, detail=""):
        results.append((name, bool(ok), str(detail)))
    ev = page.evaluate
    home(page, base)
    subject, count, expected = ev("""() => { const b = document.querySelector('.dsh-weak__row'), subject = b.dataset.arg;
      return [subject, b.querySelector('.dsh-weak__count').textContent,
        DATA.items.filter(i => i.subject === subject && !i.suspended && !i.archived && i.mastery_semantics === 'answer-v1'
          && i.mastery != null && i.mastery < .4).map(i => i.uid).sort()]; }""")
    page.click(".dsh-weak__row")
    ok = wait(page, "() => location.hash === '#/questions' && document.querySelector('.qlb-total')")
    shown = ev("[...document.querySelectorAll('#panel-questions [data-q-row]')].map(e => e.dataset.qRow).sort()")
    chips = ev("[...document.querySelectorAll('.qlb-chip')].map(e => e.dataset.arg)")
    check("最薄弱科目显示没掌握题数，点击只显示该科目严格低于40%的已练在用题",
          ok and shown == expected and count == f"没掌握 {len(expected)} 道"
          and sorted(chips) == ["lowMastery|", "subject|"] and ev("document.getElementById('qlb-sort').value") == "mastery-asc", [subject, count, shown])
    pref_keys = ["omrs-q-view", "omrs-qb-density", "omrs-qb-columns"]
    prefs_before = ev("keys => Object.fromEntries(keys.map(k => [k, localStorage.getItem(k)]))", pref_keys)
    ev("""() => {
      localStorage.setItem('omrs-q-view', 'gallery'); localStorage.setItem('omrs-qb-density', 'compact');
      localStorage.setItem('omrs-qb-columns', JSON.stringify(['select', 'main', 'mastery', 'actions']));
    }""")
    home(page, base)
    wait(page, "() => typeof questionsLoadPreset === 'function'")
    ev("""() => questionsLoadPreset({ 'q-search': '一定不命中', 'q-filter-subj': '仪表盘稳定科目',
      'q-filter-tag': '已击杀', 'q-filter-due': 'after', 'q-filter-suspended': 'suspended',
      'q-filter-mastery-min': '80', 'q-filter-mastery-max': '100', 'q-filter-entry-date': 'custom',
      'q-filter-entry-date-from': '2000-01-01', 'q-filter-entry-date-to': '2000-01-02' })""")
    wait(page, "() => location.hash === '#/questions' && document.querySelector('.qlb-gallery')")
    ev("__omrs.router.go('dashboard')")
    wait(page, "() => location.hash === '#/dashboard' && document.querySelector('[data-action=\"dashboard.lowMastery\"]')")
    expected = ev("DATA.items.filter(i => !i.suspended && !i.archived && i.mastery_semantics === 'answer-v1' && i.mastery != null && i.mastery < .4).map(i => i.uid).sort()")
    low_button = page.locator('[data-action="dashboard.lowMastery"]')
    low_button.focus()
    focused = ev("document.activeElement?.dataset.action === 'dashboard.lowMastery'")
    low_button.press("Enter")
    ok = wait(page, "() => location.hash === '#/questions' && document.querySelector('.qlb-gallery')")
    low = ev("""() => ({ uids: [...document.querySelectorAll('#panel-questions [data-q-row]')].map(e => e.dataset.qRow).sort(),
      chips: [...document.querySelectorAll('.qlb-chip')].map(e => e.dataset.arg), sort: document.getElementById('qlb-sort').value,
      density: document.querySelector('.qlb-gallery').dataset.density, view: document.querySelector('[data-action=\"questions.view\"][data-arg=\"gallery\"]').getAttribute('aria-pressed'),
      columns: JSON.parse(localStorage.getItem('omrs-qb-columns')) })""")
    check("没掌握 KPI 可键盘激活，清除状态／日期／范围等冲突，仅保留严格低掌握筛选",
          focused and ok and low["uids"] == expected and low["chips"] == ["lowMastery|"]
          and low["sort"] == "mastery-asc", low)
    check("仪表盘跳转保留题库视图、密度和列偏好", low["view"] == "true" and low["density"] == "compact"
          and low["columns"] == ["select", "main", "mastery", "actions"], low)
    ev("saved => Object.entries(saved).forEach(([k,v]) => v == null ? localStorage.removeItem(k) : localStorage.setItem(k,v))", prefs_before)
    home(page, base)
    page.locator(".dsh-today__acts .ui-btn--primary").click()
    check("「开始」→ 复习调度的「安排」视图",
          wait(page, "() => location.hash === '#/schedule' && typeof SCH_VIEW !== 'undefined' && SCH_VIEW === 'arrange'"))
    uids = [i["uid"] for i in http(port, "/api/stats")["items"] if not i.get("suspended")][:3]
    before = http(port, "/api/stats")["review_alert"]["plan"]
    http(port, "/api/confirm-schedule", {"selected": [{"uid": u, "source": "due"} for u in uids], "persist": True})
    home(page, base)
    after = ev("DATA.review_alert.plan")
    check("实际建 Session 后建议仍读后端占位结果，不重复添加待反馈行动",
          after["pending_in_plans"] >= len(uids) and after["suggested_count"] <= before["suggested_count"]
          and ev("Number(document.querySelector('.dsh-today__value').textContent)") == after["suggested_count"]
          and page.locator('.dsh-act[data-key="pending_feedback"]').count() == 0, after)
    page.locator('.dsh-today__acts .ui-btn--primary').click()
    check("有真实待录计划时主按钮继续该计划的反馈录入",
          wait(page, "() => location.hash === '#/feedback' && document.querySelector('#panel-feedback')?.textContent.includes('反馈')"))
    home(page, base)
    wait(page, "() => document.querySelectorAll('.dsh-recent__row').length > 0")
    page.click('.dsh-recent .dsh-recent__row >> nth=0')  # 行本身不可点：点了不跳转
    page.get_by_role("button", name="完整时间线", exact=True).click()
    check("「完整时间线」→ 历史记录", wait(page, "() => location.hash === '#/history'"))
    home(page, base)
    ev("__omrs.emit('ledger:tz')")
    check("Ledger 时区变化（bus 'ledger:tz'）后最近动态仍在", wait(page, "() => document.querySelectorAll('.dsh-recent__row').length > 0"))


def run_insights(page, base, port, results):
    def check(name, ok, detail=""):
        results.append((name, bool(ok), str(detail)))

    home(page, base)
    stats = http(port, "/api/stats")
    day, activity = next((key, row) for key, row in reversed(list(stats["daily_activity"].items())) if row["count"])
    page.locator(f'[data-action="dashboard.day"][data-arg="{day}"]').click()
    check("点击活动日期显示该业务日真实次数、对错与科目",
          f'{activity["count"]} 次练习' in page.locator('.dsh-day-detail').inner_text()
          and f'{activity["correct"]} 对' in page.locator('.dsh-day-detail').inner_text())
    page.locator('[data-action="dashboard.dayQuestions"]').click()
    page.locator('.ui-drawer .dsh-detail-list').wait_for()
    check("日期清单展示真实稳定身份且最多5题",
          page.locator('.ui-drawer [data-action="dashboard.question"]').count() == len(activity["questions"]))
    page.locator('.ui-drawer [data-action="dashboard.question"]').first.click()
    page.locator('#modal .qv').wait_for()
    check("日期清单可以打开真实题目详情", page.locator('#modal').is_visible())
    page.keyboard.press('Escape')
    page.locator('#modal').wait_for(state='detached')
    page.keyboard.press('Escape')
    page.locator('.ui-drawer').wait_for(state='detached')
    empty_day = next(key for key, row in stats["daily_activity"].items() if not row["count"])
    page.locator(f'[data-action="dashboard.day"][data-arg="{empty_day}"]').click()
    check("零练习日期有明确空态且不显示别日题目入口",
          '当天暂无练习记录' in page.locator('.dsh-day-detail').inner_text()
          and page.locator('[data-action="dashboard.dayQuestions"]').count() == 0)

    subject = '仪表盘薄弱科目'
    page.locator(f'[data-action="dashboard.subject"][data-arg="{subject}"]').click()
    row = page.locator('[data-action="dashboard.category"]').first
    category = row.locator('span').first.inner_text()
    expected = sorted(item['uid'] for item in stats['items'] if item.get('subject') == subject
                      and item.get('category') == category and not item.get('suspended')
                      and item.get('mastery') is not None and item['mastery'] < .4)
    row.press('Enter')
    wait(page, "() => location.hash === '#/questions' && document.querySelector('[data-q-row]')")
    shown = page.evaluate("[...document.querySelectorAll('#panel-questions [data-q-row]')].map(e=>e.dataset.qRow).sort()")
    check("分类键盘入口同时限定科目与分类，严格低掌握且清除冲突筛选", shown == expected, [shown, expected])

    home(page, base)
    button = page.locator('[data-action="dashboard.composition"]').first
    kind = button.get_attribute('data-arg')
    recommended = http(port, '/api/recommend?due_count=0&prof_count=0')['today']['items']
    expected = [item for item in recommended if ('new' if item['kind'] in ('new_fresh', 'new_backlog') else item['kind']) == kind]
    page.route('**/api/recommend?*', lambda route: route.fulfill(status=500, content_type='application/json', body='{"msg":"临时不可读"}'))
    button.click()
    page.locator('.ui-drawer [data-action="dashboard.retryRecommendation"]').wait_for()
    check("建议读取失败显示原因并提供重试", '临时不可读' in page.locator('.ui-drawer').inner_text())
    page.unroute('**/api/recommend?*')
    page.locator('[data-action="dashboard.retryRecommendation"]').click()
    page.locator('.ui-drawer .dsh-detail-list').wait_for()
    check("新增建议重试读取实际推荐，按真实kind合并新题，无伪造分项完成数",
          page.locator('.ui-drawer [data-action="dashboard.question"]').count() == len(expected))
    page.locator('.ui-drawer [data-action="dashboard.openReview"]').click()
    check("建议清单可进入真实今日推荐", wait(page, "location.hash === '#/schedule'"))
    home(page, base)
    point = next(row for row in stats['forecast']['days'] if row['date'] > stats['review_alert']['plan']['date'])
    page.locator(f'[data-action="dashboard.forecastDay"][data-arg="{point["date"]}"]').click()
    check("未来负荷为明天起7日，详情取共享预测的到期数与独立容量",
          page.locator('[data-action="dashboard.forecastDay"]').count() == 7
          and point['date'] in page.locator('#dsh-forecast-detail').inner_text()
          and f'旧题 {point["due"]} 题' in page.locator('#dsh-forecast-detail').inner_text())
    page.locator('.dsh-recent details summary').first.click()
    page.evaluate("__omrs.store.set({data:{...__omrs.store.get().data}})")
    check("统计刷新保留最近成果的展开状态", page.locator('.dsh-recent details').first.get_attribute('open') is not None)


def run_empty_and_error(browser, base_empty, results):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    ctx.add_init_script(path=os.path.join(ROOT, "tests/e2e/p8_test_modules.js"))
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    home(page, base_empty)
    t = page.evaluate("[document.querySelector('.dsh-today__unit').textContent, document.querySelectorAll('.dsh-act').length, !!document.querySelector('.dsh-plan'), !!document.querySelector('[data-key=\"weak\"] .ui-empty')]")
    page.locator(".dsh-today__acts .ui-btn--primary").click()
    results.append(("空库：「题库还是空的」、行动整块隐藏、最薄弱科目是空状态；今天主按钮 → 录入题目",
                    t == ["题库还是空的", 0, False, True] and wait(page, "() => location.hash === '#/create'"), str(t)))
    page.route("**/api/stats", lambda route: route.fulfill(status=500, content_type="application/json", body='{"msg":"磁盘不可读"}'))
    page.goto(f"{base_empty}/?e=1#/dashboard", wait_until="networkidle")
    shown = wait(page, "() => document.querySelector('.dsh-today--error') && document.querySelector('.dsh-today--error').textContent.includes('磁盘不可读')")
    page.unroute("**/api/stats")
    page.click('[data-action="dashboard.retry"]')
    results.append(("首次加载失败：「今天」位置显示原因与「重新加载」，恢复后点它回到正常",
                    shown and wait(page, "() => !document.querySelector('.dsh-today--error') && document.querySelector('.dsh-today__unit')"), ""))
    results.append(("空库与错态：页面脚本错误为 0", not errors, "; ".join(errors[:3])))
    ctx.close()


def run_mobile(browser, base, results):
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    ctx.add_init_script(path=os.path.join(ROOT, "tests/e2e/p8_test_modules.js"))
    page = ctx.new_page()
    home(page, base)
    m = page.evaluate("""() => { const t = document.querySelector('.dsh-today'), g = getComputedStyle(t).gridTemplateColumns.split(' ').length,
        b = [...t.querySelectorAll('.dsh-today__acts .ui-btn')].map(x => Math.round(x.getBoundingClientRect().height)),
        k = getComputedStyle(document.querySelector('.dsh-kpis__list')).gridTemplateColumns.split(' ').length;
      return { cols: g, btn: b, kpi: k, overflow: document.documentElement.scrollWidth > innerWidth + 1 }; }""")
    results.append(("手机：「今天」单栏、按钮 40px、概览两列、无横向溢出",
                    m["cols"] == 1 and m["btn"] and all(h == 40 for h in m["btn"]) and m["kpi"] == 2 and not m["overflow"], str(m)))
    actions = page.evaluate("""() => [...document.querySelectorAll('.dsh-act')].map(row => {
      const r = row.getBoundingClientRect(), body = row.querySelector('.dsh-act__body').getBoundingClientRect(),
        button = row.querySelector('.dsh-act__acts .ui-btn').getBoundingClientRect();
      return { key: row.dataset.key, row: { left:r.left, right:r.right, top:r.top, bottom:r.bottom, width:r.width },
        body: { left:body.left, right:body.right }, button: { left:button.left, right:button.right, top:button.top,
          bottom:button.bottom, width:button.width, height:button.height } };
    })""")
    results.append(("手机：行动按钮保留在行尾、40px可点，不堆叠成整宽按钮",
                    bool(actions) and all(a["button"]["left"] >= a["body"]["right"]
                    and a["button"]["right"] <= a["row"]["right"] + 1
                    and a["button"]["width"] < a["row"]["width"] * .6
                    and a["button"]["height"] >= 40
                    and a["button"]["top"] >= a["row"]["top"]
                    and a["button"]["bottom"] <= a["row"]["bottom"] + 1 for a in actions), str(actions)))
    ctx.close()


def seed_review_actions(vault):
    from datetime import timedelta
    from unittest.mock import patch

    from omrs.common import business_today
    from omrs.creation import create_question
    from omrs.feedback import process_feedback

    today = business_today()
    def add(subject, category, i):
        return create_question(vault, subject, category, 4,
                               question_text=f"仪表盘合成题 {i}", answer_text="答案")["uid"]
    weak = [add("仪表盘薄弱科目", "跨日练习", i) for i in range(5)]
    strong = [add("仪表盘稳定科目", "已复习", i) for i in range(5)]
    for i in range(3):
        add("仪表盘薄弱科目", "等待首练", i)
    for days in (300, 270, 240):
        with patch("omrs.feedback.business_today", return_value=today - timedelta(days=days)):
            process_feedback(vault, [{"uid": uid, "sub_score": 2, "is_correct": False} for uid in weak])
    # 28 天窗口没有周末记录时，周末容量为零，无法验证下钻；补足真实周末练习样本。
    with patch("omrs.feedback.business_today", return_value=today - timedelta(days=today.weekday() + 1)):
        process_feedback(vault, [{"uid": uid, "sub_score": 9, "is_correct": True} for uid in strong])
    process_feedback(vault, [{"uid": uid, "sub_score": 9, "is_correct": True} for uid in strong])


def main():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("跳过：没有安装 playwright")
        return 2
    work = tempfile.mkdtemp(prefix="omrs-e2e-dashboard-")
    make = os.path.join(ROOT, "tests", "fixtures", "make_vault.py")
    subprocess.run([sys.executable, make, "--out", os.path.join(work, "full")], check=True, capture_output=True)
    subprocess.run([sys.executable, make, "--out", os.path.join(work, "empty"), "--profile", "empty"], check=True, capture_output=True)
    seed_review_actions(os.path.join(work, "full"))
    proc, port = visual.start_server(ROOT, os.path.join(work, "full"), os.path.join(work, "full.log"))
    proc2, port2 = visual.start_server(ROOT, os.path.join(work, "empty"), os.path.join(work, "empty.log"))
    base, base_empty = f"http://127.0.0.1:{port}", f"http://127.0.0.1:{port2}"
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
            guarded(results, "数据所有权", lambda: run_ownership(page, base, results))
            guarded(results, "数字与版式", lambda: run_numbers(page, base, results))
            guarded(results, "仪表盘下钻", lambda: run_insights(page, base, port, results))
            guarded(results, "跳转", lambda: run_navigation(page, base, port, results))
            results.append(("桌面：页面脚本错误为 0", not errors, "; ".join(errors[:3])))
            ctx.close()
            guarded(results, "空库与错态", lambda: run_empty_and_error(browser, base_empty, results))
            guarded(results, "手机", lambda: run_mobile(browser, base, results))
            for theme in ("light", "dark"):
                for label, size, target in (("桌面", (1440, 900), 28), ("手机", (390, 844), 40)):
                    c = browser.new_context(viewport={"width": size[0], "height": size[1]})
                    c.add_init_script(path=os.path.join(ROOT, "tests/e2e/p8_test_modules.js"))
                    c.add_init_script(f"try{{localStorage.setItem('omrs-theme','{theme}')}}catch(e){{}}")
                    pg = c.new_page()
                    home(pg, base)
                    wait(pg, "() => document.querySelectorAll('.dsh-recent__row').length > 0")
                    a = pg.evaluate(AUDIT, target)
                    evidence = os.environ.get('OMRS_E2E_SHOTS')
                    if evidence:
                        os.makedirs(evidence, exist_ok=True)
                        pg.screenshot(path=os.path.join(evidence, f'dashboard-{theme}-{label}.png'), full_page=True)
                    ok = len(a["sizes"]) <= 6 and not a["small"] and not a["inline"] and not a["handlers"] and not a["overflow"]
                    results.append((f"审计 {label} · {'浅色' if theme == 'light' else '深色'}：字号 ≤6、可点目标 ≥{target}、无行内样式与 onclick、无横向溢出", ok, str(a)))
                    c.close()
            if not os.environ.get("OMRS_TEST_CDP_URL"):
                browser.close()
    finally:
        for pr in (proc, proc2):
            pr.terminate()
            pr.wait(timeout=10)
        shutil.rmtree(work, ignore_errors=True)
    failed = [r for r in results if not r[1]]
    for name, ok, detail in results:
        print(("  ok    " if ok else "  FAIL  ") + name + ("" if ok or not detail else f"（{detail}）"))
    print(f"E2E dashboard：{len(results) - len(failed)} 通过 / {len(failed)} 失败")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
