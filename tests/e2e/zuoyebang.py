"""临时 Vault + 真实页面 + 真实 Chromium 渲染；仅替换作业帮及模型网络边界。"""
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from browser_runtime import launch_chromium, open_app
from tests.zuoyebang_fixtures import png
from zuoyebang_paper import candidate_count, select_candidate, selected, tool_menu, more_menu, verify_paper, verify_wide_preview, wait_entry
from zuoyebang_mobile import verify_mobile

SERVER = r'''
import http.server,json,sys,time
from unittest.mock import patch
from omrs import ai_assist
from omrs.server import OMRSHandler
from omrs.zuoyebang import service_config,jobs
from omrs.zuoyebang.html import candidate_html
from tests.zuoyebang_gateway import SyntheticGateway, KEY
from tests.zuoyebang_fixtures import candidates,data_url,png,svg
vault,port=sys.argv[1:]
gateway = SyntheticGateway().__enter__()
gateway.account['observations']['events'] = [{'event':'login','kind':'ok','at':time.time()}]
source=candidates()
source.append(dict(source[2],location_index=1))
source[2]['location_index']=0
question_url='https://img.cdnjtzy.com/synthetic-question.png'
answer_url='https://new-answer-images.example/synthetic-answer.svg'
source[0]['question']['content']=source[0]['question']['content'].replace(data_url(),question_url)
source[0]['answer'][0]['content']=source[0]['answer'][0]['content'].replace(data_url('formula'),answer_url)
gateway.responses['/api/v1/search']=(200,{'status':'ok','result':{'data':{'answers':{'mainPageInfo':[json.dumps(source)],'locs':['5@5@5@75@410@75@410@5','5@85@5@155@410@155@410@85','5@165@5@235@410@235@410@165']}}}}, {})
image_sources={question_url:png(),answer_url:svg()}
# 仅替代远程附图下载；地址校验、本地化和真实 Chromium 渲染照常执行。
jobs.candidate_html=lambda candidate:candidate_html(candidate,fetcher=image_sources.__getitem__)
service_config.save(vault, {'api_key':KEY})
original=ai_assist.extract_region
answer_attempts=0
def extract(vault,image,role='question',judge=True,**kwargs):
    global answer_attempts
    time.sleep(2 if role=='answer' else .8)
    if role=='answer':
        answer_attempts+=1
        if answer_attempts==1: raise TimeoutError('模拟答案首次超时')
    reply={'convertible':role=='answer','reason':'纯文字与公式，可完整转录' if role=='answer' else '题目依赖几何位置关系，保留整图',
           'text':'由中线及勾股定理，$AD=4$，面积 $S=12$。完整原解析。' if role=='answer' else ''}
    with patch.object(ai_assist,'_call_model',return_value=json.dumps(reply,ensure_ascii=False)):
        return original(vault,image,role=role,judge=judge)
ai_assist.extract_region=extract
ai_assist.recognize_question=lambda *args,**kwargs: {'subject':'数学','category':'平面几何','difficulty':5,'knowledge_tags':['勾股定理']}
class Handler(OMRSHandler):
    vault_path=vault
    def log_message(self,*args): pass
http.server.ThreadingHTTPServer(('127.0.0.1',int(port)),Handler).serve_forever()
'''

def drafts_of(context, base):
    return context.request.get(base + '/api/drafts/list?status=pending').json()['drafts']


AUDIT = '''() => {
 const root=document.querySelector('#panel-zuoyebang');
 const shown=[...root.querySelectorAll('*')].filter(el=>el.offsetParent);
 return {inline:shown.filter(el=>!el.closest('.katex')&&(el.getAttribute('style')||'').trim()).length,
 handlers:shown.filter(el=>[...el.attributes].some(a=>/^on/i.test(a.name))).length,
 overflow:document.documentElement.scrollWidth>innerWidth+1,
 small:shown.filter(el=>el.matches('button,summary')).filter(el=>el.getBoundingClientRect().height<28).map(el=>el.textContent)};
}'''

def main():
    from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
    output = Path(os.environ.get('OMRS_E2E_SHOTS') or os.environ.get('OMRS_ZYB_SHOTS')
                  or tempfile.mkdtemp(prefix='omrs-zuoyebang-e2e-shots-'))
    output.mkdir(parents=True, exist_ok=True)
    results = []
    def check(name, condition):
        results.append({'name': name, 'ok': bool(condition)})
        print(('PASS ' if condition else 'FAIL ') + name, flush=True)
        if not condition: raise AssertionError(name)
    with tempfile.TemporaryDirectory(prefix='omrs-zyb-e2e-') as temporary:
        vault = Path(temporary) / 'vault'; vault.mkdir()
        photo = Path(temporary) / 'photo.webp'
        with Image.open(io.BytesIO(png())) as image: image.save(photo, 'WEBP')

        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        base = f'http://127.0.0.1:{port}'
        env = dict(os.environ); env.pop('OMRS_SYSTEMD_SERVICE', None); env.pop('OMRS_BOXDETECT_CONTROL', None)
        log = open(output / 'server.log', 'w')
        server = subprocess.Popen([sys.executable, '-u', '-c', SERVER, str(vault), str(port)], cwd=ROOT, env=env, stdout=log, stderr=log, stdin=subprocess.DEVNULL)
        try:
            for _ in range(100):
                try:
                    urllib.request.urlopen(base + '/api/auth/session', timeout=1).close(); break
                except OSError: time.sleep(.1)
            with sync_playwright() as playwright:
                browser = launch_chromium(playwright, args=['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'])
                context = browser.new_context(viewport={'width': 1440, 'height': 1000}, permissions=['camera'])
                page = context.new_page(); errors = []; page.on('pageerror', lambda error: errors.append(str(error))); page.on('console', lambda msg: print('BROWSER '+msg.text,flush=True) if msg.type=='error' else None)
                open_app(page, base, 'zuoyebang')
                if errors: raise AssertionError(errors)
                page.get_by_role('button', name='作业帮服务 · 已连接', exact=True).wait_for()
                check('导航新增作业帮并移除AI草稿按钮', page.locator('#create-flow [data-stage="drafts"]').count() == 0)
                check('服务初始收为单行入口', page.locator('#zyb-account-panel').count() == 0 and page.locator('#zyb-account').evaluate('(el)=>el.getBoundingClientRect().height') <= 40)
                page.get_by_role('button', name='作业帮服务 · 已连接', exact=True).click()
                check('网关状态显示有效账号签名且不再导入扫码', '账号：有效；签名：有效' in page.locator('#zyb-account').inner_text() and page.locator('#zyb-profile, [data-action="zuoyebang.zybLogin"]').count() == 0)
                check('客户端不提供网关管理链接', not page.locator('#zyb-account-panel a').count())
                page.get_by_role('button', name='会话有效期记录', exact=True).click()
                check('有效期记录子页显示网关观察并获得焦点', '扫码登录' in page.locator('#zyb-account-panel').inner_text() and page.get_by_role('button', name='返回服务菜单', exact=True).evaluate('(el)=>el===document.activeElement'))
                page.get_by_role('button', name='返回服务菜单', exact=True).click()
                check('返回菜单恢复记录入口焦点', page.get_by_role('button', name='会话有效期记录', exact=True).evaluate('(el)=>el===document.activeElement'))
                page.keyboard.press('Escape')
                check('Escape关闭服务菜单并恢复焦点', page.locator('#zyb-account-panel').count() == 0 and page.get_by_role('button', name='作业帮服务 · 已连接', exact=True).evaluate('(el)=>el===document.activeElement'))
                page.get_by_role('button', name='作业帮服务 · 已连接', exact=True).click()
                page.get_by_role('heading', name='试卷原图', exact=True).click()
                check('点击外部关闭服务菜单', page.locator('#zyb-account-panel').count() == 0)
                page.get_by_role('button', name='摄像头', exact=True).click()
                page.get_by_role('button', name='打开摄像头', exact=True).click()
                page.wait_for_function("() => document.querySelector('#zyb-video').srcObject?.active")
                page.evaluate("() => window.zybTestTrack=document.querySelector('#zyb-video').srcObject.getVideoTracks()[0]")
                page.evaluate("window.__omrs.router.go('create')")
                check('离开独立页面关闭真实MediaStream', page.evaluate("() => window.zybTestTrack.readyState==='ended'"))
                check('录入页不再显示作业帮工作区', page.locator('[data-stage=zuoyebang]').count() == 0)
                page.evaluate("window.__omrs.router.go('zuoyebang')")
                page.get_by_role('button', name='打开摄像头', exact=True).click()
                page.wait_for_function("() => document.querySelector('#zyb-video').readyState>=2 && document.querySelector('#zyb-video').videoWidth>0")
                dimensions = page.locator('#zyb-video').evaluate('(el)=>[el.videoWidth,el.videoHeight]')
                page.evaluate("() => window.zybTestTrack=document.querySelector('#zyb-video').srcObject.getVideoTracks()[0]")
                page.get_by_role('button', name='拍照搜题', exact=True).click()
                page.locator('.zyb-result-head[data-selected]').wait_for(timeout=60000)
                page.wait_for_function("() => document.querySelector('.zyb-source-image')?.naturalWidth>0")
                check('拍照直接搜题并保留原始分辨率照片', page.locator('.zyb-source-image').evaluate('(el)=>[el.naturalWidth,el.naturalHeight]') == dimensions)
                check('拍照后关闭摄像头并自动打开首题第一个结果', page.evaluate("() => window.zybTestTrack.readyState==='ended'") and page.locator('.zyb-result-head[data-selected]').count() == 1 and page.locator('.zyb-workspace').get_attribute('data-stage') == 'result')
                check('有结果后取图入口收进页头「换图」与「记录」', page.locator('#zyb-upload').is_hidden() and page.locator('#zyb-toolbar').get_by_role('button', name='换图', exact=True).is_visible()
                      and page.locator('#zyb-toolbar').get_by_role('button', name='记录', exact=True).is_visible() and page.locator('.zyb-intro').is_hidden())
                first_search = page.evaluate("() => JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace')).search_id")
                tool_menu(page, 'source', '拍照')
                page.wait_for_function("() => document.querySelector('#zyb-video').srcObject?.active")
                page.evaluate("() => window.zybTestTrack=document.querySelector('#zyb-video').srcObject.getVideoTracks()[0]")
                page.get_by_role('button', name='关闭摄像头', exact=True).click()
                check('页头重拍可关闭摄像头并保留已搜原图', page.evaluate("() => window.zybTestTrack.readyState==='ended'") and page.locator('#zyb-paper-image').is_visible() and page.locator('#zyb-camera-source').is_hidden())
                saved_search = "() => JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace')).search_id"
                page.evaluate('''data => {
                  window.zybClipboardFile = new File([new Uint8Array(data)], 'pasted.png', {type:'image/png'});
                  const transfer = new DataTransfer(); transfer.items.add(window.zybClipboardFile);
                  document.querySelector('[data-action="zuoyebang.zybPaste"]').dispatchEvent(new ClipboardEvent('paste', {clipboardData:transfer,bubbles:true,cancelable:true}));
                }''', list(png()))
                page.wait_for_function("(old) => { const s = JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace')); return s.search_id && s.search_id !== old && s.render_id; }", arg=first_search, timeout=60000)
                pasted_search = page.evaluate(saved_search)
                check('粘贴图片切上传模式并直接搜题、打开首题结果', page.locator('[data-action="zuoyebang.zybSource"][data-arg="upload"]').get_attribute('aria-pressed') == 'true' and page.locator('.zyb-result-head[data-selected]').count() == 1)
                page.evaluate("() => Object.defineProperty(navigator,'clipboard',{configurable:true,value:{read:async()=>{throw new Error('denied')}}})")
                tool_menu(page, 'source', '粘贴图片')
                page.wait_for_function("() => document.querySelector('#zyb-status').textContent.includes('Ctrl / ⌘ + V')")
                check('剪贴板拒绝时保留当前搜索并提供键盘粘贴', page.evaluate(saved_search) == pasted_search and page.locator('.zyb-result-head[data-selected]').count() == 1)
                page.evaluate("() => Object.defineProperty(navigator,'clipboard',{configurable:true,value:{read:()=>new Promise(resolve=>window.zybClipboardResolve=resolve)}})")
                tool_menu(page, 'source', '粘贴图片')
                tool_menu(page, 'source', '拍照')
                page.wait_for_function("() => document.querySelector('#zyb-video').srcObject?.active")
                page.evaluate("() => window.zybClipboardResolve([{types:['image/png'],getType:async()=>window.zybClipboardFile}])")
                page.wait_for_timeout(300)
                check('迟到剪贴板不打断已切换的拍照模式', page.locator('[data-action="zuoyebang.zybSource"][data-arg="camera"]').get_attribute('aria-pressed') == 'true' and page.evaluate(saved_search) == pasted_search)
                page.get_by_role('button', name='关闭摄像头', exact=True).click()
                page.evaluate("() => Object.defineProperty(navigator,'clipboard',{configurable:true,value:{read:async()=>[{types:['image/png'],getType:async()=>window.zybClipboardFile}]}})")
                tool_menu(page, 'source', '粘贴图片')
                page.wait_for_function("(old) => { const s = JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace')); return s.search_id && s.search_id !== old && s.render_id; }", arg=pasted_search, timeout=60000)
                check('粘贴按钮读取图片后切上传模式并直接搜题', page.locator('[data-action="zuoyebang.zybSource"][data-arg="upload"]').get_attribute('aria-pressed') == 'true')
                page.evaluate("() => delete navigator.clipboard")
                clip_search = page.evaluate(saved_search)
                page.evaluate('''() => {
                  const original = window.fetch;
                  window.fetch = async (...args) => {
                    const response = await original(...args);
                    if (new URL(args[0], location.href).pathname === '/api/zuoyebang/jobs' && !window.zybDelayedJob) {
                      window.zybDelayedJob = true;
                      await new Promise(resolve => setTimeout(resolve, 1200));
                    }
                    return response;
                  };
                }''')
                page.locator('#zyb-image').set_input_files(str(photo))
                page.wait_for_function('() => window.zybDelayedJob === true')
                page.evaluate("() => window.__omrs.router.go('questions')")
                page.wait_for_selector('#panel-questions.active')
                page.evaluate("() => window.__omrs.router.go('zuoyebang')")
                page.wait_for_selector('#panel-zuoyebang.active')
                page.wait_for_function("(old) => { const s = JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace')); return s.search_id && s.search_id !== old; }", arg=clip_search, timeout=60000)
                page.locator('.zyb-result-head[data-selected]').wait_for(timeout=60000)
                webp_search = context.request.get(base + '/api/zuoyebang/record?id=' + page.evaluate(saved_search)).json()['record']
                check('选图后自动搜题，任务响应迟到新挂载仍恢复后台搜题', webp_search['kind'] == 'search')
                check('WebP原图通过专用分块上传完成搜题', 'webp' in json.dumps(webp_search['image']))
                check('结果头用序号切换，按位置保留三个结果且默认第一个', candidate_count(page) == 3 and page.locator('[data-action="zuoyebang.zybSelect"][aria-pressed="true"]').get_attribute('data-arg') == '0'
                      and '录入默认用结果 1' in page.locator('#zyb-candidates').inner_text())
                check('返回结果后自动选择第一条且不再提供页内原图入库', selected(page) == '0' and page.locator('[data-action="zuoyebang.zybKeep"]').count() == 0)
                check('多题搜题不自动加入录入', not context.request.get(base + '/api/entry/items').json()['items'])
                page.wait_for_function("() => document.querySelector('#zyb-rendered-image')?.naturalWidth===1080", timeout=60000)
                check('预览图片来自真实后端1080渲染', page.locator('#zyb-rendered-image').get_attribute('src').startswith('/api/zuoyebang/image'))
                check('点选候选自动生成预览且没有额外渲染按钮', page.get_by_role('button', name='渲染所选题目', exact=True).count() == 0)
                render_id = page.evaluate("() => JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace')).render_id")
                record = context.request.get(base + '/api/zuoyebang/record?id=' + render_id).json()['record']
                check('任意域名的题目与答案附图均经本地化并完整渲染', record['source_images'] == 2 and all(record['images'][role]['images'] == 1 for role in ('question', 'answer')))
                answer_png = context.request.get(base + record['images']['answer']['url']).body()
                with Image.open(io.BytesIO(answer_png)) as image:
                    red = sum(1 for r, g, b in image.convert('RGB').getdata() if r > 120 and g < 80 and b < 80)
                check('SVG公式附图实际绘入后端长图并经鉴权图片接口显示', red > 100)
                layout = page.evaluate('''() => {
                  const width = selector => document.querySelector(selector).getBoundingClientRect().width;
                  return {workspace:width('.zyb-workspace'),host:width('#panel-zuoyebang'),left:width('.zyb-source'),right:width('.zyb-review'),editor:width('#zyb-confirm')};
                }''')
                check('原图在左、结果栏在右且更宽，录入条位于结果栏内', layout['left'] < layout['right'] and layout['editor'] < layout['right'])
                check('工作区铺满可用宽度不留整体右侧空白', abs(layout['workspace'] - layout['host']) < 1)
                verify_wide_preview(page, output, check)
                # 独立标签页避免跨断点的滚动恢复干扰真实滚轮验收。
                snapshot = page.evaluate("() => sessionStorage.getItem('omrs-zuoyebang-workspace')")
                for width in (1440, 1161, 1160, 390):
                    scroll_page = context.new_page()
                    scroll_page.set_viewport_size({'width': width, 'height': 900})
                    scroll_page.add_init_script("sessionStorage.setItem('omrs-zuoyebang-workspace', " + json.dumps(snapshot) + ");")
                    open_app(scroll_page, base, 'zuoyebang')
                    scroll_page.wait_for_function("() => document.querySelector('#zyb-rendered-image')?.naturalWidth===1080")
                    # 桌面两栏各自滚动：滚轮放在结果栏页头（避开长图自身的滚动框）；窄屏为文档滚动。
                    anchor = scroll_page.locator('.zyb-qnav' if width > 1160 else '.zyb-workspace').bounding_box()
                    scroll_page.mouse.move(anchor['x'] + 2, anchor['y'] + 20 if width > 1160 else 450)
                    fits = scroll_page.evaluate('''() => [...document.querySelectorAll('.zyb-source,.zyb-review')].every(el => el.scrollHeight <= el.clientHeight + 1)
                      && document.scrollingElement.scrollHeight <= innerHeight + 1''')
                    scroll_page.mouse.wheel(0, 600)
                    try:
                        if fits:
                            raise PlaywrightTimeoutError('一屏放得下，无需滚动')
                        scroll_page.wait_for_function('''() => document.scrollingElement.scrollTop > 20
                          || document.querySelector('.zyb-review').scrollTop > 20''', timeout=3000)
                        scrolled = True
                    except PlaywrightTimeoutError:
                        if not fits:
                            scroll_page.screenshot(path=str(output / f'scroll-failed-{width}.png'))
                        scrolled = False
                    check(f'{width}px真实滚轮可以向下浏览工作区（或一屏即可看全）', scrolled or fits)
                    scroll_page.mouse.wheel(0, 20000)
                    scroll_page.wait_for_function('''() => {
                      const r = document.querySelector('[data-action="zuoyebang.zybSubmit"]').getBoundingClientRect();
                      return r.top >= 0 && r.bottom <= innerHeight;
                    }''')
                    check(f'{width}px滚到底部可见加入录入按钮', True)
                    scroll_page.screenshot(path=str(output / f'scroll-bottom-{width}.png'))
                    scroll_page.close()
                page.bring_to_front()
                # 1161px 时结果栏较窄，题目与答案改为标签切换。
                page.set_viewport_size({'width': 1161, 'height': 1000})
                check('结果栏较窄时用题目／答案标签切换', page.locator('.zyb-preview-tabs').is_visible() and page.locator('.zyb-preview-card:visible').count() == 1)
                page.get_by_role('button', name='答案与解析', exact=True).click()
                page.wait_for_function("() => document.querySelector('#zyb-rendered-image')?.naturalHeight>3000")
                image_url = page.locator('#zyb-rendered-image').get_attribute('src')
                raw = context.request.get(base + image_url).body()
                with Image.open(io.BytesIO(raw)) as image:
                    check('答案单张长图宽1080且覆盖长正文', image.width == 1080 and image.height > 3000)
                    image.save(output / 'answer.png')
                more_menu(page, '原始尺寸 100%')
                check('100%只改变显示比例不改变原图', page.locator('#zyb-rendered-image').evaluate('(el)=>el.getBoundingClientRect().width') == 1080)
                more_menu(page, '适应宽度')
                more_menu(page, '查看答案 HTML')
                check('HTML含原答案末尾且图片已本地化', '解析末尾' in page.locator('.zyb-code').inner_text() and '[已本地化' in page.locator('.zyb-code').inner_text())
                more_menu(page, '答案改回图片')
                page.locator('.zyb-preview-card.is-current .zyb-viewport').evaluate('(el)=>el.scrollTop=el.scrollHeight')
                page.locator('#zyb-preview').screenshot(path=str(output / 'answer-tail.png'))
                page.locator('#zyb-rendered-image').click()
                check('点长图放大复用已生成图片', page.locator('.ui-image-viewer img').get_attribute('src') == image_url)
                page.get_by_role('button', name='关闭预览', exact=True).click()
                more_menu(page, '渲染记录与来源')
                check('渲染记录抽屉显示来源、排版与指纹', all(text in page.locator('.ui-drawer .zyb-log').inner_text() for text in ('来源', '手机宽度排版', '图片指纹')))
                page.keyboard.press('Escape')
                page.wait_for_function("() => !document.querySelector('.ui-drawer[open]')")
                page.locator('#zyb-toolbar').get_by_role('button', name='记录', exact=True).click()
                check('桌面「记录」打开搜索与录入记录抽屉', page.locator('.ui-drawer [data-action="zuoyebang.zybHistory"]').count() > 0)
                page.keyboard.press('Escape')
                page.wait_for_function("() => !document.querySelector('.ui-drawer[open]')")
                page.get_by_role('button', name='题目', exact=True).click()
                page.set_viewport_size({'width': 1440, 'height': 1000})
                page.evaluate('''() => {
                  const original = window.fetch; window.zybRenderRequests = [];
                  window.fetch = async (...args) => {
                    const payload = args[1]?.body ? JSON.parse(args[1].body) : {};
                    const tracked = new URL(args[0],location.href).pathname === '/api/zuoyebang/jobs' && payload.type === 'render';
                    if (tracked) window.zybRenderRequests.push(payload.candidate_index);
                    const response = await original(...args);
                    if (tracked && payload.candidate_index === 1) await new Promise(resolve=>setTimeout(resolve,700));
                    return response;
                  };
                }''')
                select_candidate(page, 1)
                select_candidate(page, 2)
                select_candidate(page, 0)
                page.wait_for_function("() => {const s=JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace'));return s.selected===0 && s.render_id && !s.job}", timeout=60000)
                check('快速切换串行处理且最终选择复用已有渲染', page.evaluate('() => window.zybRenderRequests') == [1] and selected(page) == '0')
                latest_id = page.evaluate("() => JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace')).render_id")
                latest = context.request.get(base + '/api/zuoyebang/record?id=' + latest_id).json()['record']
                check('快速切换最终恢复正确题目预览', latest['candidate']['index'] == 0 and latest['source_images'] == 2)
                check('页面没有页内识别窗口和入库表单', page.locator('.zyb-recognition, [data-zyb-field], [data-action="zuoyebang.zybCommit"]').count() == 0)
                page.locator('[data-change="zuoyebang.zybCheck"][data-arg="loc:0"]').check()
                select_candidate(page, 1)
                page.wait_for_function("() => {const s=JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace'));return s.selected===1 && s.render_id && !s.job}", timeout=60000)
                page.locator('[data-change="zuoyebang.zybCheck"][data-arg="loc:1"]').check()
                check('勾选两题后按钮显示数量', page.get_by_role('button', name='加入录入（2）', exact=True).is_enabled())
                with page.expect_request('**/api/entry/submit') as submitted:
                    page.get_by_role('button', name='加入录入（2）', exact=True).click()
                check('查看第二候选后仍只提交选中的题目位置', submitted.value.post_data_json['items'] == [{'location': 0}, {'location': 1}])
                page.wait_for_function("() => document.querySelector('#zyb-status').textContent.includes('已加入录入 2 道')")
                items = wait_entry(context, base, 2)
                check('后台两项完成且各建一份待审核草稿', all(item['status'] == 'done' and item['draft_id'] for item in items))
                first_draft = context.request.get(base + '/api/drafts/item?id=' + next(item for item in items if item['location'] == 0)['draft_id']).json()['draft']
                check('草稿使用首个候选并附原图截图', first_draft['source_channel'] == 'entry' and first_draft['status'] == 'review'
                      and first_draft['entry']['candidate_index'] == 0 and first_draft['entry']['crop_sha'] == first_draft['source_images'][0]['sha256'])
                check('已加入的题勾选框锁定并提示去审核中心', page.locator('[data-change="zuoyebang.zybCheck"][data-arg="loc:0"]').is_disabled()
                      and page.get_by_role('button', name='去审核中心', exact=True).is_visible())
                again = context.request.post(base + '/api/entry/submit', data={'search_id': page.evaluate(saved_search), 'items': [{'location': 0}]}).json()
                check('同一题重复提交不重复生成', again['created'] == 0 and len(drafts_of(context, base)) == 2)
                page.locator('.zyb-preview-card.is-current .zyb-viewport').evaluate('(el)=>el.scrollTop=0')
                for theme in ('light', 'dark'):
                    for width in (1440, 1024, 390, 320):
                        page.evaluate('(theme)=>document.documentElement.dataset.theme=theme', theme)
                        page.set_viewport_size({'width': width, 'height': 1000})
                        page.add_style_tag(content='*,*::before,*::after{animation:none!important;transition:none!important;scroll-behavior:auto!important}')
                        page.evaluate('() => document.fonts.ready')
                        page.locator('#zyb-account').scroll_into_view_if_needed()
                        audit = page.evaluate(AUDIT)
                        check(f'{theme}/{width}无横溢、行内样式和过小目标', not audit['overflow'] and not audit['inline'] and not audit['handlers'] and not audit['small'])
                        if width > 760:
                            page.get_by_role('button', name='作业帮服务 · 已连接', exact=True).click()
                        else:
                            check(f'{theme}/{width}手机页头隐藏服务圆点，入口在「更多」里', page.locator('.zyb-account-trigger').is_hidden())
                            tool_menu(page, 'more', '作业帮服务')
                        page.get_by_role('button', name='会话有效期记录', exact=True).click()
                        panel = page.locator('#zyb-account-panel').bounding_box()
                        check(f'{theme}/{width}账号记录菜单在视口内', panel['x'] >= 0 and panel['x'] + panel['width'] <= width + 1 and not page.evaluate(AUDIT)['overflow'])
                        page.screenshot(path=str(output / f'menu-{theme}-{width}.png'), full_page=True)
                        page.keyboard.press('Escape')
                        page.screenshot(path=str(output / f'{theme}-{width}.png'), full_page=True)
                page.set_viewport_size({'width': 1440, 'height': 1000})
                select_candidate(page, 0)
                page.wait_for_function("() => JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace')).selected===0")
                select_candidate(page, 1)
                page.wait_for_function("() => JSON.parse(sessionStorage.getItem('omrs-zuoyebang-workspace')).selected===1")
                check('切候选绑定新选择且没有入库回执', selected(page) == '1' and page.locator('.zyb-result').count() == 0)
                page.wait_for_function("() => document.querySelector('#zyb-rendered-image')?.naturalWidth===1080", timeout=60000)
                more_menu(page, '查看答案 HTML')
                check('新候选答案没有混入上一题解析', '候选二答案' in page.locator('.zyb-code').inner_text() and '三角形' not in page.locator('.zyb-code').inner_text())
                def fail_render(route):
                    if route.request.post_data_json.get('type') == 'render':
                        route.fulfill(status=503, json={'error': '模拟渲染暂不可用'})
                    else: route.continue_()
                page.route('**/api/zuoyebang/jobs', fail_render)
                select_candidate(page, 2)
                page.get_by_role('button', name='重试渲染', exact=True).wait_for()
                check('渲染失败保留候选并清空旧题预览', candidate_count(page) == 3 and page.locator('#zyb-rendered-image').count() == 0 and selected(page) == '2')
                page.unroute('**/api/zuoyebang/jobs', fail_render)
                page.get_by_role('button', name='重试渲染', exact=True).click()
                page.wait_for_function("() => document.querySelector('#zyb-rendered-image')?.naturalWidth===1080", timeout=60000)
                check('失败可重试所选候选并恢复自动预览', selected(page) == '2')
                verify_paper(page, context, base, photo, output, check, latest_id)
                check('作业帮页不创建正式题目', not [p for p in (vault / '错题').rglob('*.md') if '.omrs' not in p.parts])
                check('页内入库接口已移除', context.request.post(base + '/api/zuoyebang/commit', data={}).status == 404)
                verify_mobile(page, context, base, vault, output, check)
                page.evaluate("() => window.__omrs.router.go('ai-review?type=draft')")
                page.wait_for_selector('#panel-ai-review.active')
                check('审核中心可访问自动录入草稿', page.locator('#panel-ai-review.active').count() == 1)
                check('浏览器没有脚本错误', not errors)
                log_text = '\n'.join(path.read_text() for path in (vault / '错题' / '.omrs' / 'zuoyebang').rglob('record.json'))
                check('来源任务与渲染记录不含凭据及Cookie', 'synthetic-account' not in log_text and 'synthetic-gateway-call-key' not in log_text and 'Cookie' not in log_text)
                check('不迁移或生成OMRS旧账号会话', not (vault / '错题' / '.omrs' / 'zuoyebang' / 'session.json').exists())
                response = context.request.post(base + '/api/zuoyebang/service', headers={'Origin': 'https://evil.example'}, data={'clear_api_key': True})
                check('新写接口继承OMRS来源校验', response.status == 403)
                context.close()
                if not os.environ.get('OMRS_TEST_CDP_URL'): browser.close()
            (output / 'checks.json').write_text(json.dumps(results, ensure_ascii=False, indent=2))
            print(f'{len(results)}/{len(results)} 项通过；产物 {output}', flush=True)
        finally:
            server.terminate(); server.wait(timeout=10); log.close()


if __name__ == '__main__': main()
