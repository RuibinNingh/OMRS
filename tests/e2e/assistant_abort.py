"""真实浏览器停止测试：本机假模型扣住响应头，Vault 和 HTTP 端口均隔离。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from assistant import api, make_vault  # noqa: E402
from browser_runtime import launch_chromium, open_app  # noqa: E402
from fixtures.make_vault import free_port  # noqa: E402
from omrs.agent.store import AgentStore  # noqa: E402
from omrs.common import save_config  # noqa: E402
from tests.test_drafts import make_png  # noqa: E402

FIRST = "停在首包"
NEXT = "停止后还能继续"
WRITE = "把三角函数1的答案改成中止前已经写入"


class Provider(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        last = payload["messages"][-1]
        text = last["content"]
        if isinstance(text, list):
            text = text[0]["text"]
        tool_id = last.get("tool_call_id")
        if last["role"] == "tool":
            assert json.loads(text).get("ok") is not False, text
        if text == FIRST or tool_id == "call_write":
            ready = self.server.first_waiting if text == FIRST else self.server.after_write_waiting
            ready.set()
            self.server.release.wait(25)
            return
        if text == WRITE:
            call = ("call_load", "load_tools", {"groups": ["改题"]})
        elif tool_id == "call_load":
            call = ("call_read", "get_question_content", {"uid": "三角函数1", "section": "答案"})
        elif tool_id == "call_read":
            call = ("call_write", "update_question_section",
                    {"uid": "三角函数1", "section": "答案", "content": "中止前已经写入"})
        else:
            call = None
        if call:
            call_id, name, arguments = call
            assert name in {tool["function"]["name"] for tool in payload["tools"]}
            delta = {"tool_calls": [{"index": 0, "id": call_id, "function": {
                "name": name, "arguments": json.dumps(arguments, ensure_ascii=False),
            }}]}
            finish = "tool_calls"
        else:
            delta, finish = {"content": "已收到下一条消息。"}, "stop"
        frame = {"choices": [{"delta": delta, "finish_reason": finish}]}
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(f"data: {json.dumps(frame)}\n\n".encode())


def exercise(page, base, vault, provider):
    conversation = page.request.post(base + "/api/agent/conversation/create", data={}).json()["conversation"]["id"]
    mode = page.request.post(base + "/api/agent/permission-mode", data={"conversation_id": conversation, "mode": "danger"})
    assert mode.ok, mode.text()
    open_app(page, base, "assistant")
    editor = page.locator("#ast-input")
    send = page.locator('[data-action="assistant.send"]')
    stop = page.locator('[data-action="assistant.stop"]')
    turn = page.locator(".ast-turn").last

    def say(text):
        editor.fill(text)
        send.click()

    def stopped(started, *, writes, calls):
        turn.locator(".ast-foot").get_by_text("已中止", exact=True).wait_for(timeout=2000)
        elapsed = time.monotonic() - started
        assert elapsed < 2, f"页面停止耗时 {elapsed:.3f}s"
        assert send.is_enabled() and not provider.release.is_set()
        run_id = turn.get_attribute("data-key").removeprefix("run-")
        result = api(base, f"/api/agent/events?run={run_id}")
        events = result["events"]
        assert result["done"] and [e["type"] for e in events].count("run.aborting") == 1
        assert events[-1]["type"] == "run.end"
        assert events[-1]["data"]["reason"] == "aborted"
        assert events[-1]["data"]["stats"]["writes"] == writes
        assert events[-1]["data"]["stats"]["calls"] == calls
        abort_at = next(i for i, e in enumerate(events) if e["type"] == "run.aborting")
        assert not any(e["type"] in ("tool.call", "tool.running", "round.start") for e in events[abort_at + 1:])
        stored = AgentStore(vault).run(run_id)
        assert stored["reason"] == "aborted" and stored["stats"] == events[-1]["data"]["stats"]
        assert page.request.post(base + "/api/agent/abort", data={"run_id": run_id}).status == 409
        print(f"页面显示已中止 {elapsed:.3f}s，已落盘写入 {writes} 条")
        return stored["stats"]["commits"]

    pending = []
    page.route("**/api/agent/abort", lambda route: pending.append(route))
    say(FIRST)
    assert provider.first_waiting.wait(5), "假模型未收到请求"
    editor.fill(NEXT)
    page.set_input_files("#ast-image-picker", {"name": "test.png", "mimeType": "image/png", "buffer": make_png(12, 12)})
    page.locator(".ast-attachment").wait_for()
    with page.expect_request("**/api/agent/abort"):
        stop.click()
    turn.locator(".ast-process__label").filter(has_text="正在停止…").wait_for()
    assert stop.is_disabled() and send.is_disabled()
    page.set_viewport_size({"width": 320, "height": 780})
    page.wait_for_function("""() => {
        const stop = document.querySelector('.ast-stop').getBoundingClientRect();
        const send = document.querySelector('.ast-send').getBoundingClientRect();
        return document.documentElement.scrollWidth <= innerWidth + 1
            && stop.left >= 0 && stop.right <= send.left && send.right <= innerWidth;
    }""", timeout=5000)
    page.set_viewport_size({"width": 1440, "height": 900})
    editor.press("Enter")
    assert editor.input_value() == NEXT and page.locator(".ast-attachment").count() == 1
    pending.pop().fulfill(status=503, json={"msg": "合成停止失败"})
    page.wait_for_function("() => !document.querySelector('.ast-stop').disabled")
    assert editor.input_value() == NEXT and send.is_enabled()

    started = time.monotonic()
    with page.expect_request("**/api/agent/abort"):
        stop.click()
    pending.pop().continue_()
    assert stopped(started, writes=0, calls=0) == []
    assert editor.input_value() == NEXT and page.locator(".ast-attachment").count() == 1
    send.click()
    turn.get_by_text("已收到下一条消息。", exact=True).wait_for()
    page.wait_for_function("() => !document.querySelector('.ast-turn.is-live')")
    page.unroute("**/api/agent/abort")
    say(WRITE)
    assert provider.after_write_waiting.wait(5), "假模型未收到工具回执"
    started = time.monotonic()
    stop.click()
    commits = stopped(started, writes=1, calls=3)
    assert len(commits) == 1 and commits[0]["commit_type"] == "question.content_update", commits
    question = api(base, "/api/question/raw?uid=" + quote("三角函数1"))
    assert "中止前已经写入" in json.dumps(question, ensure_ascii=False)
    assert api(base, "/api/ledger/verify")["valid"]
    print("停止反馈、失败重试、再次发送及已提交写入回执通过")


def main():
    from playwright.sync_api import sync_playwright

    vault = make_vault()
    process = None
    with ThreadingHTTPServer(("127.0.0.1", 0), Provider) as provider, tempfile.TemporaryFile(mode="w+") as log:
        provider.first_waiting, provider.after_write_waiting, provider.release = (threading.Event() for _ in range(3))
        worker = threading.Thread(target=provider.serve_forever, daemon=True)
        worker.start()
        try:
            save_config(vault, {"agent_enabled": True, "agent_vision": True, "agent_compat": "custom",
                                "agent_base_url": f"http://127.0.0.1:{provider.server_port}",
                                "agent_model": "synthetic", "agent_api_key": "synthetic"})
            port = free_port()
            base = f"http://127.0.0.1:{port}"
            env = dict(os.environ)
            for key in ("OMRS_SYSTEMD_SERVICE", "OMRS_BOXDETECT_CONTROL", "OMRS_AGENT_FAUX_SCRIPT"):
                env.pop(key, None)
            process = subprocess.Popen([sys.executable, str(ROOT / "omrs_engine.py"), "--vault", vault, "serve", "-p", str(port)],
                                       env=env, stdout=log, stderr=log)
            for _ in range(100):
                try:
                    api(base, "/api/auth/session")
                    break
                except OSError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("隔离服务未启动")
            with sync_playwright() as playwright:
                browser = launch_chromium(playwright)
                page = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
                try:
                    exercise(page, base, vault, provider)
                finally:
                    browser.close()
        except Exception:
            log.seek(0)
            print(log.read()[-12000:])
            raise
        finally:
            provider.release.set()
            provider.shutdown()
            worker.join(2)
            if process is not None:
                process.terminate()
                process.wait(timeout=10)
            shutil.rmtree(vault)


if __name__ == "__main__":
    main()
