"""在独立 Chromium 测工作台布局与拖拽。只给初始图返回合成点线，其余走真实临时服务。"""
import json
import math
import os
from pathlib import Path
import statistics
import sys
import tempfile

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests'), str(ROOT / 'tests/visual')]
import run as visual
from browser_runtime import app_url, launch_chromium
from omrs import problems


def dataset(size):
    count = size // 5
    ps = [dict(id=f'PRB-{i}', title=f'第{i}个问题的长标题', revision=1, question_count=5) for i in range(count)]
    qs = [dict(question_id=f'OP-{i}', uid=f'Q-{i:03}', problem_count=2 if i % 4 == 0 else 1,
               available=True, subject='数学', category='函数') for i in range(size - count)]
    links = [[f'PRB-{i // 4}', f'OP-{i}'] for i in range(len(qs))]
    links.extend([f'PRB-{(i // 4 + 1) % count}', f'OP-{i}'] for i in range(0, len(qs), 4))
    return dict(status='ok', problems=ps, questions=qs, links=links, center='', depth=0, total=count, truncated=False)


OBSERVE = """
window.framesMs = []; window.tasks = [];
const observer = new PerformanceObserver(list => {
  for (const e of list.getEntries()) tasks.push([e.startTime, e.duration]);
});
observer.observe({type:'longtask', buffered:true});
let prior;
function frame(t) {
  if (prior) framesMs.push([prior, t-prior]);
  prior=t; requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
new MutationObserver(() => {
  const sim = document.querySelector('.prb-surface')?.dataset.sim;
  if (sim === 'placing') window.arranging ??= performance.now();
  if (sim === 'idle') window.firstIdle ??= performance.now();
}).observe(document, {subtree:true, attributes:true, attributeFilter:['data-sim']});
"""


def measure(browser, base, size):
    page = browser.new_page(viewport={'width': 1440, 'height': 900})
    page.set_default_timeout(20000)
    errors = []
    page.on('pageerror', lambda exc: errors.append(str(exc)))
    page.route('**/api/problems/graph?light=1', lambda route: route.fulfill(json=dataset(size)))
    page.add_init_script(OBSERVE)
    page.goto(app_url(base, 'problems'), wait_until='domcontentloaded')
    surface = page.locator('.prb-surface')
    result = {'nodes': size}
    if size == 2500:
        page.wait_for_selector('.prb-surface[data-sim="placing"]')
        page.locator('[data-prb="zoomIn"]').click()
        page.locator('[data-prb-field="query"]').fill('查找测试')
        result['responsive'] = page.evaluate("""() =>
            document.querySelector('.prb-surface').dataset.sim === 'placing'
            && document.querySelector('.prb-zoom output').value === '125%'
            && document.querySelector('.prb-results')?.textContent.includes('正在搜索')""")
        assert result['responsive'], '大图布局中仍应响应缩放和搜索'
        page.locator('.prb-result').first.wait_for()
        page.keyboard.press('Escape')
    page.wait_for_selector('.prb-surface[data-sim="idle"]')
    result.update(surface.evaluate("""s => ({method:s.dataset.layout, layout_ms:Number(s.dataset.duration),
        settled_ms:Math.round(firstIdle-arranging)})"""))
    assert result['method'] == 'worker'
    if size == 2500:
        page.locator('[data-prb="zoomFit"]').click()
    page.evaluate('new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))')
    result['visible_labels'] = surface.locator('.prb-pn span:visible').count()
    assert result['visible_labels'] > 1, '密集图仍应显示部分问题标题'
    x, y, node = surface.evaluate("""s => {
      const box = s.getBoundingClientRect();
      const dx = box.x + box.width / 2, dy = box.y + box.height / 2;
      return [...s.querySelectorAll('.prb-pn span:not([hidden])')].map(span => {
        const b = span.parentElement.getBoundingClientRect();
        return [b.x + b.width / 2, b.y + b.height / 2, span.parentElement.dataset.node];
      }).sort((a,b) => Math.hypot(a[0]-dx,a[1]-dy) - Math.hypot(b[0]-dx,b[1]-dy))[0];
    }""")
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 10, y + 5)
    page.wait_for_selector(f'.prb-surface.is-moving [data-node="{node}"][data-emphasis="selected"]')
    start = page.evaluate('performance.now()')
    for i in range(1, 97):
        page.mouse.move(x + 130 * math.sin(i / 20), y + 80 * math.sin(i / 11))
    page.mouse.up()
    end = page.evaluate('performance.now()')
    page.wait_for_selector('.prb-surface[data-sim="idle"]')
    frames, tasks, layout_tasks = page.evaluate("""([start,end]) => [
        framesMs.filter(([t])=>t>=start && t<end).map(([,d])=>d),
        tasks.filter(([t])=>t>=start && t<end).map(([,d])=>d),
        tasks.filter(([t])=>t>=arranging && t<firstIdle).map(([,d])=>d)
    ]""", [start, end])
    frames.sort()
    assert len(frames) >= 40 and not errors, (len(frames), errors)
    result.update(drag_frames=len(frames), drag_p50_ms=round(statistics.median(frames), 1),
                  drag_p95_ms=round(frames[math.ceil(0.95 * len(frames)) - 1], 1),
                  layout_long_tasks=layout_tasks, drag_long_tasks=tasks)
    print(json.dumps(result, ensure_ascii=False), flush=True)
    page.close()
    if size == 600:
        assert result['drag_p95_ms'] <= 33, result


def main():
    with tempfile.TemporaryDirectory(prefix='omrs-atlas-bench-') as vault, sync_playwright() as pw:
        problems.execute(vault, 'create_problem', {'title': '查找测试', 'request_id': 'benchmark'})
        proc, port = visual.start_server(str(ROOT), vault, str(Path(vault) / 'benchmark.log'))
        try:
            browser = launch_chromium(pw)
            for size in (100, 600, 2500):
                measure(browser, f'http://127.0.0.1:{port}', size)
            if not os.environ.get('OMRS_TEST_CDP_URL'):
                browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == '__main__':
    main()
