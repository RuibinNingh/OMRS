"""真实 OMRS MCP 链路验收。

这些测试刻意启动 ``omrs_engine.py serve --mcp-port``，使用官方 mcp SDK
作为客户端，再读取同一个临时 Vault。没有 SDK 时整组测试会明确跳过，普通
OMRS 单测不因此增加 MCP 依赖。
"""

import asyncio
import base64
import hashlib
import glob
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from contextlib import asynccontextmanager, contextmanager
from unittest.mock import Mock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
except ImportError:  # pragma: no cover - optional test dependency
    ClientSession = None
    streamable_http_client = None

MCP_AVAILABLE = ClientSession is not None and streamable_http_client is not None

from omrs.common import omrs_data_dir
from omrs.creation import create_question
from omrs import drafts, locking
from omrs.mcp.keys import create_key, revoke_key
from omrs.agent.tools import read as read_tools
from omrs.feedback import process_feedback
from omrs.ledger import read_commits
from omrs.sessions import create_session_from_selection


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _png(width=2, height=2):
    # 生成带颜色条带的 PNG，不需要图像库。
    import struct
    import zlib
    raw = b"".join(b"\x00" + (b"\xff\x00\x00" if y % 2 else b"\x00\xff\x00") * width
                   for y in range(height))
    def chunk(tag, data):
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def _jpeg():
    """固定的 3×2 RGB JPEG，不依赖 Pillow。"""
    return base64.b64decode(
        "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/"
        "2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAACAAMDASIAAhEBAxEB/8QAHw"
        "AAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcY"
        "GRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJ"
        "ytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEE"
        "BSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaH"
        "iImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDiKKKK9g8s/9k=")


def _gif():
    # 合法的 1x1 GIF89a 原件。
    return (b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\xff\xff\xff\x21\xf9\x04\x01\x00\x00"
            b"\x00\x00\x2c\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;")


def _json_result(result):
    """读取 SDK 的结构化 JSON 或 text 内容。"""
    value = getattr(result, "structuredContent", None)
    if value is not None:
        return value
    value = getattr(result, "structured_content", None)
    if value is not None:
        return value
    for item in getattr(result, "content", ()):
        text = getattr(item, "text", None)
        if text:
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                pass
    return {}


@asynccontextmanager
async def _session(port, secret=None):
    headers = {"Authorization": f"Bearer {secret}"} if secret else None
    async with httpx.AsyncClient(headers=headers, timeout=15, follow_redirects=False) as client:
        async with streamable_http_client(f"http://127.0.0.1:{port}/mcp", http_client=client) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session


class MCPServerProcess:
    def __init__(self):
        self.work = tempfile.TemporaryDirectory(prefix="omrs-mcp-protocol-")
        self.vault = os.path.join(self.work.name, "vault")
        os.makedirs(os.path.join(self.vault, "错题"))
        self.web_port, self.mcp_port = _free_port(), _free_port()
        while self.mcp_port == self.web_port:
            self.mcp_port = _free_port()
        create_question(self.vault, "数学", "函数", 5, question_text="求 $f(2)$。", answer_text="答案是 4。")
        create_question(self.vault, "物理", "力学", 5, question_text="求加速度。", answer_text="a=g。")
        self.session_id = create_session_from_selection(self.vault, [
            {"uid": "函数1", "source": "due"}, {"uid": "力学1", "source": "due"}], "")["session_id"]
        process_feedback(self.vault, [{"uid": "函数1", "sub_score": 4, "is_correct": False,
                                      "source": "due", "note": "协议测试练习"}], self.session_id)
        self.process = None
        self.keys = {}

    def start(self):
        env = os.environ.copy()
        env.pop("OMRS_SYSTEMD_SERVICE", None)
        env.pop("OMRS_BOXDETECT_CONTROL", None)
        env["PYTHONUNBUFFERED"] = "1"
        log = open(os.path.join(self.work.name, "server.log"), "w", encoding="utf-8")
        self.process = subprocess.Popen(
            [sys.executable, os.path.join(ROOT, "omrs_engine.py"), "--vault", self.vault,
             "serve", "-p", str(self.web_port), "--mcp-port", str(self.mcp_port)],
            cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
        )
        self._log = log
        deadline = time.time() + 25
        while time.time() < deadline:
            try:
                # 同进程先启动 MCP 再绑定 Web，协议测试会立即交叉访问两端。
                with socket.create_connection(("127.0.0.1", self.web_port), timeout=1):
                    pass
                with urllib.request.urlopen(f"http://127.0.0.1:{self.mcp_port}/mcp", timeout=1):
                    break
            except urllib.error.HTTPError:
                # 401/405 等协议层响应说明 Uvicorn 已监听；鉴权在 MCP SDK
                # 初始化时另行验证。
                break
            except OSError:
                if self.process.poll() is not None:
                    raise RuntimeError(open(self._log.name, encoding="utf-8").read())
                time.sleep(.15)
        else:
            raise RuntimeError("Web 与 MCP 服务未在限时内全部就绪")
        self.keys["all"] = create_key(self.vault, "integration", ["omrs:read", "draft:create"])
        self.keys["read"] = create_key(self.vault, "readonly", ["omrs:read"])
        expired = create_key(self.vault, "expired", ["omrs:read"])
        path = os.path.join(omrs_data_dir(self.vault), "mcp_keys.json")
        with open(path, encoding="utf-8") as stream:
            data = json.load(stream)
        for row in data["keys"]:
            if row["key_id"] == expired["key_id"]:
                row["expires_at"] = "2020-01-01T00:00:00+00:00"
        with open(path, "w", encoding="utf-8") as stream:
            json.dump(data, stream)
        self.keys["expired"] = expired
        return self

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
        if getattr(self, "_log", None):
            self._log.close()
        self.work.cleanup()


@unittest.skipUnless(MCP_AVAILABLE, "可选依赖 mcp 未安装，跳过真实协议验收")
class MCPProtocolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = MCPServerProcess()
        try:
            cls.server.start()
        except BaseException:
            cls.server.stop()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def test_auth_scopes_expiry_and_fixed_tool_whitelist(self):
        async def run():
            with self.assertRaises(Exception):
                async with _session(self.server.mcp_port):
                    pass
            with self.assertRaises(Exception):
                async with _session(self.server.mcp_port, "wrong-key"):
                    pass
            with self.assertRaises(Exception):
                async with _session(self.server.mcp_port, self.server.keys["expired"]["secret"]):
                    pass
            revoked = create_key(self.server.vault, "revoked", ["omrs:read"])
            revoke_key(self.server.vault, revoked["key_id"])
            with self.assertRaises(Exception):
                async with _session(self.server.mcp_port, revoked["secret"]):
                    pass
            async with _session(self.server.mcp_port, self.server.keys["all"]["secret"]) as session:
                tools = await session.list_tools()
                from omrs.mcp.server import TOOL_SCOPES
                self.assertEqual(set(tool.name for tool in tools.tools), {n for n, scope in TOOL_SCOPES.items() if scope in ('omrs:read', 'draft:create')})
                schema = next(tool.inputSchema for tool in tools.tools if tool.name == "create_draft")
                file_schema = schema["$defs"]["MCPFile"]
                self.assertEqual(file_schema["required"], ["download_url", "file_id"])
                for name in ("download_url", "file_id"):
                    self.assertEqual(file_schema["properties"][name]["type"], "string")
                for name in ("mime_type", "file_name"):
                    value = file_schema["properties"][name]
                    self.assertTrue(value.get("type") == "string" or
                                    any(choice.get("type") == "string" for choice in value.get("anyOf", [])))
                search_schema = next(tool.inputSchema for tool in tools.tools if tool.name == "search_questions")
                self.assertEqual(search_schema["properties"]["page"]["type"], "integer")
                mastery_schema = search_schema["properties"]["mastery_min"]
                self.assertTrue(mastery_schema.get("type") == "number" or
                                any(choice.get("type") == "number" for choice in mastery_schema.get("anyOf", [])))
                self.assertTrue({"recall_min", "recall_max"}.issubset(search_schema["properties"]))
                denied = await session.call_tool("modify_question", {"uid": "函数1"})
                self.assertTrue(getattr(denied, "isError", getattr(denied, "is_error", False)))
                for forbidden in ("submit_draft", "update_draft", "discard_draft", "record_feedback",
                                  "create_review_session", "set_question_labels", "update_config"):
                    self.assertTrue((await session.call_tool(forbidden, {})).isError)
            async with _session(self.server.mcp_port, self.server.keys["read"]["secret"]) as session:
                denied = await session.call_tool("create_draft", {
                    "subject": "数学", "category": "函数", "request_id": "readonly",
                    "blocks": [{"section": "题目", "kind": "text", "text": "只读"}],
                })
                self.assertTrue(getattr(denied, "isError", getattr(denied, "is_error", False)))
            create_only = create_key(self.server.vault, "create-only", ["draft:create"])
            async with _session(self.server.mcp_port, create_only["secret"]) as session:
                self.assertTrue((await session.call_tool("get_overview", {})).isError)
                text_draft = _json_result(await session.call_tool("create_draft", {
                    "subject": "数学", "category": "纯文字", "request_id": "text-only",
                    "blocks": [{"section": "题目", "kind": "text", "text": "外部对话纯文字题干"}],
                }))
                self.assertEqual(text_draft["status"], "review")
                self.assertEqual(text_draft["source_channel"], "mcp")
                self.assertEqual(text_draft["source_images"], [])
            async with _session(self.server.mcp_port, self.server.keys["all"]["secret"]) as session:
                listed = _json_result(await session.call_tool("list_drafts", {"status": "pending", "source": "mcp"}))
                self.assertTrue(any(item["draft_id"] == text_draft["draft_id"] for item in listed["items"]))
                detail = _json_result(await session.call_tool("get_draft", {"draft_id": text_draft["draft_id"]}))
                self.assertEqual(detail["blocks"][0]["text"], "外部对话纯文字题干")
        asyncio.run(run())

    def test_existing_client_is_rejected_after_key_revocation(self):
        async def run():
            key = create_key(self.server.vault, "revoke-active", ["omrs:read"])
            active_call_completed = False
            with self.assertRaises(Exception):
                async with _session(self.server.mcp_port, key["secret"]) as session:
                    self.assertFalse((await session.call_tool("get_overview", {})).isError)
                    active_call_completed = True
                    revoke_key(self.server.vault, key["key_id"])
                    await session.call_tool("get_overview", {})
            self.assertTrue(active_call_completed)
        asyncio.run(run())

    def test_documented_entry_examples_roundtrip_without_losing_sources(self):
        """真实发现说明，再用公开示例录题；验证原图、重试和草稿生命周期。"""
        from copy import deepcopy
        from contextlib import AsyncExitStack
        from jsonschema import Draft202012Validator
        from omrs.mcp.keys import _SCOPES
        key = create_key(self.server.vault, '工具说明验收', list(_SCOPES))
        before = len(read_commits(self.server.vault))
        raw = _png(7, 5)

        async def run():
            async with AsyncExitStack() as stack:
                client = await stack.enter_async_context(httpx.AsyncClient(
                    headers={'Authorization': f"Bearer {key['secret']}"}, timeout=15, follow_redirects=False))
                read, write, _ = await stack.enter_async_context(streamable_http_client(
                    f'http://127.0.0.1:{self.server.mcp_port}/mcp', http_client=client))
                session = await stack.enter_async_context(ClientSession(read, write))
                initialized = await session.initialize()
                self.assertIn('cause_statement', initialized.instructions)
                self.assertIn('完整原图', initialized.instructions)
                listing = await session.list_tools()
                from omrs.mcp.server import TOOL_SCOPES
                self.assertEqual({tool.name for tool in listing.tools}, set(TOOL_SCOPES))
                for tool in listing.tools:
                    Draft202012Validator.check_schema(tool.inputSchema)
                    for prop in tool.inputSchema['properties'].values():
                        self.assertTrue(prop.get('description'), tool.name)
                    for definition in tool.inputSchema.get('$defs', {}).values():
                        for prop in definition.get('properties', {}).values():
                            self.assertTrue(prop.get('description'), tool.name)
                schema = next(t.inputSchema for t in listing.tools if t.name == 'create_draft')
                examples = deepcopy(schema['examples'])
                # 完全文字的转述也需要保留原图来源，不能只靠图片块关联。
                examples.append({**deepcopy(examples[0]), 'request_id': 'entry-source-text-001',
                                 'images': deepcopy(examples[1]['images']),
                                 'cause': '移项时漏改符号', 'cause_statement': '我移项时漏改了符号。'})
                for payload in examples:
                    for attachment in payload.get('images', []):
                        from tests.test_question_svg import diagram
                        content = diagram() if attachment.get('mime_type') == 'image/svg+xml' else raw
                        attachment['data_base64'] = base64.b64encode(content).decode()
                    Draft202012Validator(schema).validate(payload)
                    result = await session.call_tool('create_draft', payload)
                    self.assertFalse(result.isError, str(result))
                    created = _json_result(result)
                    self.assertEqual(created['status'], 'review')
                    self.assertEqual(created['difficulty'], 5)
                    self.assertEqual(created['source_channel'], 'mcp')
                    self.assertEqual(len(created['source_images']), sum(
                        a.get('mime_type') != 'image/svg+xml' for a in payload.get('images', [])))
                    self.assertEqual(created['cause_verification'],
                                     'client_asserted' if payload.get('cause') else 'none')
                    detail = _json_result(await session.call_tool('get_draft', {'draft_id': created['draft_id']}))
                    self.assertEqual(detail['blocks'], created['blocks'])
                    for block in detail['blocks']:
                        if block['kind'] == 'image':
                            self.assertEqual(block['box'], {'x': 0.0, 'y': 0.0, 'w': 1.0, 'h': 1.0})
                            self.assertEqual(block['box_origin'], 'original')
                    if created['source_images']:
                        image = await session.call_tool('get_draft_image',
                                                        {'draft_id': created['draft_id'], 'image_index': 0})
                        self.assertFalse(image.isError)
                        self.assertEqual(base64.b64decode(image.content[0].data), raw)
                    repeated = _json_result(await session.call_tool('create_draft', payload))
                    self.assertTrue(repeated['reused'])
                    self.assertEqual(repeated['draft_id'], created['draft_id'])
        asyncio.run(run())
        self.assertEqual(len(read_commits(self.server.vault)), before)

    def test_question_workflow_uses_official_sdk_and_web_approval(self):
        """SDK 一次提交新题和问题，网页批准后服务端完成正式关联。"""
        import urllib.request
        from omrs.mcp.keys import _SCOPES
        from omrs import ai_review, problems
        key = create_key(self.server.vault, '联合录入验收', list(_SCOPES))
        payload = {
            'subject': '数学', 'category': '函数', 'request_id': 'workflow-question-problem-001',
            'difficulty': 8,
            'blocks': [{'section': '题目', 'kind': 'text', 'text': '求 x+1=2。'},
                       {'section': '答案', 'kind': 'text', 'text': 'x=1。'}],
            'problem': {'new_problem': {'title': '移项时符号错误', 'subject': '数学'}},
            'reflection': {'content_md': '移项时漏改符号', 'occurred_at': '2026-12-20'},
        }

        async def run():
            async with _session(self.server.mcp_port, key['secret']) as session:
                before = len(drafts.list_drafts(self.server.vault))
                for invalid, message in (({'title': '长' * 17}, '标题共 17 字'),
                                         ({'title': '合法', 'description_md': '。' * 121}, '说明共 121 字')):
                    error = await session.call_tool('create_question_workflow', {
                        **payload, 'problem': {'new_problem': invalid}})
                    self.assertTrue(error.isError)
                    self.assertIn(message, error.content[0].text)
                self.assertEqual(len(drafts.list_drafts(self.server.vault)), before)
                first = _json_result(await session.call_tool('create_question_workflow', payload))
                retry = _json_result(await session.call_tool('create_question_workflow', payload))
                self.assertEqual(first['status'], 'pending_review')
                self.assertEqual(first['review_status'], 'pending_confirmation')
                self.assertEqual(first['operation_id'], retry['operation_id'])
                self.assertEqual(first['draft_id'], retry['draft_id'])
                self.assertEqual(drafts.get_draft(self.server.vault, first['draft_id'])['difficulty'], 8)
                self.assertIn('移项时符号错误', first['preview']['problem']['title'])
                self.assertTrue(first['confirmation_url'].endswith('operation=' + first['operation_id']))
                other = await session.call_tool('create_question_workflow', {
                    **payload, 'reflection': {'content_md': '不同错因'}})
                self.assertTrue(other.isError)
                self.assertIn('request_conflict', other.content[0].text)
            operation = ai_review.get(self.server.vault, first['operation_id'])
            request = urllib.request.Request(
                f'http://127.0.0.1:{self.server.web_port}/api/ai-review/decide',
                data=json.dumps({'id': operation['operation_id'], 'expected_revision': operation['revision'],
                                 'decision': 'approve'}).encode(),
                headers={'Content-Type': 'application/json'})
            approved = json.load(urllib.request.urlopen(request))['item']
            self.assertEqual(approved['status'], 'applied')
            result = approved['result']
            self.assertEqual(result['workflow_id'], first['workflow_id'])
            self.assertIn('question', result['applied_steps'])
            self.assertIn('problem', result['applied_steps'])
            self.assertIn('reflection', result['applied_steps'])
            question_id = result['question']['question_id']
            issue = problems.get(self.server.vault, result['problem']['problem']['id'])
            self.assertEqual([item['question_id'] for item in issue['questions']], [question_id])
            self.assertEqual(len(problems.search(self.server.vault)['items']), 1)
            async with _session(self.server.mcp_port, key['secret']) as session:
                receipt = _json_result(await session.call_tool('get_mcp_operation', {'operation_id': first['workflow_id']}))
                self.assertEqual(receipt['result']['workflow_id'], first['workflow_id'])
                self.assertEqual(receipt['result']['status'], 'applied')

        asyncio.run(run())

    def test_extra_parameters_and_invalid_draft_do_not_write(self):
        raw = _png(4, 3)
        encoded = {"data_base64": base64.b64encode(raw).decode(), "file_id": "invalid-file",
                   "download_url": "https://example.com/invalid"}
        async def run():
            before = drafts.counts(self.server.vault)
            async with _session(self.server.mcp_port, self.server.keys["all"]["secret"]) as session:
                for name, payload in (("get_overview", {"admin": True}), ("create_draft", {
                    "subject": "数学", "category": "函数", "request_id": "unknown-extra",
                    "uid": "函数1", "status": "done", "blocks": [{"section": "题目", "kind": "text", "text": "越权"}],
                })):
                    denied = await session.call_tool(name, payload)
                    self.assertTrue(denied.isError)
                denied = await session.call_tool("create_draft", {
                    "subject": "", "category": "函数", "request_id": "invalid-subject",
                    "blocks": [{"section": "题目", "kind": "image", "image": 0}], "images": [encoded],
                })
                self.assertTrue(denied.isError)
            self.assertEqual(drafts.counts(self.server.vault), before)
            self.assertFalse(os.path.exists(os.path.join(drafts.images_dir(self.server.vault),
                                                         hashlib.sha256(raw).hexdigest() + ".png")))
        asyncio.run(run())

    def test_query_reuses_assistant_read_semantics(self):
        async def run():
            async with _session(self.server.mcp_port, self.server.keys["all"]["secret"]) as session:
                remote = _json_result(await session.call_tool("search_questions", {"keywords": ["f(2)"]}))
                local = read_tools.search_questions({"vault": self.server.vault}, {"keywords": ["f(2)"]})
                self.assertEqual(remote["total"], local["result"]["total"])
                taxonomy = _json_result(await session.call_tool("list_taxonomy", {}))
                self.assertTrue(any(item["name"] == "数学" for item in taxonomy["subjects"]))
                overview = _json_result(await session.call_tool("get_overview", {}))
                self.assertEqual(overview["total"], local["result"]["in_scope"])
                for name, fn, args in (
                    ("get_question", read_tools.get_question, {"uid": "函数1"}),
                    ("get_recommendations", read_tools.get_recommendations, {"count": 2}),
                    ("list_sessions", read_tools.list_sessions_tool, {}),
                    ("get_session", read_tools.get_session_tool, {"session_id": self.server.session_id}),
                ):
                    remote = _json_result(await session.call_tool(name, args))
                    expected = fn({"vault": self.server.vault}, args)["result"]
                    self.assertEqual(remote, expected)
                question = _json_result(await session.call_tool("get_question", {"uid": "函数1"}))
                self.assertTrue(question["records"])
                self.assertIsNotNone(question["mastery"])
                self.assertEqual(question["mastery_semantics"], "answer-v1")
                self.assertEqual(question["mastery"], 0)
                for name in ("value_pool", "value_rank", "value_score", "value_reason", "in_plan"):
                    self.assertIn(name, question)
                zero = _json_result(await session.call_tool("search_questions", {
                    "mastery_min": 0, "mastery_max": 0,
                }))
                self.assertIn("函数1", [item["uid"] for item in zero["items"]])
                self.assertTrue(all(item["mastery"] == 0 for item in zero["items"]))
                recalled = _json_result(await session.call_tool("search_questions", {
                    "recall_min": 1, "recall_max": 1,
                }))
                self.assertIn("函数1", [item["uid"] for item in recalled["items"]])
                self.assertTrue(all(item["recall"] == 1 for item in recalled["items"]))
        asyncio.run(run())

    def test_today_batch_matches_http_and_local_with_the_same_filters(self):
        server = MCPServerProcess()
        self.addCleanup(server.stop)
        selected = create_question(server.vault, "数学", "函数", 5, question_text="额外的合成题")
        server.start()

        async def run():
            async with _session(server.mcp_port, server.keys["read"]["secret"]) as session:
                args = {"count": 2, "subject": "数学", "label_mode": "all"}
                result = _json_result(await session.call_tool("get_recommendations", args))
                base = f"http://127.0.0.1:{server.web_port}"
                with urllib.request.urlopen(base + "/api/recommend?count=2&subject=%E6%95%B0%E5%AD%A6&label_mode=all", timeout=3) as response:
                    http = json.load(response)
                local = read_tools.get_recommendations({"vault": server.vault}, args)["result"]
                self.assertEqual(result["today"], local["today"])
                self.assertEqual(result["today"]["items"], http["today"]["items"])
                self.assertEqual([item["question_id"] for item in result["today"]["items"]], [selected["question_id"]])
                self.assertTrue(result["today"]["items"][0]["reason"]["text"])
        asyncio.run(run())

    def test_overview_scopes_all_counts_in_real_protocol(self):
        async def run():
            async with _session(self.server.mcp_port, self.server.keys["read"]["secret"]) as session:
                for subject in ("数学", "物理", "未知科目", ""):
                    remote = _json_result(await session.call_tool("get_overview", {"subject": subject}))
                    expected = read_tools.get_overview({"vault": self.server.vault}, {"subject": subject})["result"]
                    self.assertEqual(remote, expected)
                    self.assertIn("target_recall", remote["plan"])
                    if subject in ("未知科目", "物理"):
                        counts = {key: value for key, value in remote.items() if key != "plan"}
                        total = int(subject == "物理")
                        self.assertEqual(counts, {"total": total, "suspended": 0, "overdue": 0,
                                                  "due_today": 0, "total_due": 0, "leech": 0,
                                                  "killed": 0, "fresh": total, "avg_mastery": None,
                                                  "avg_recall": 0, "mastery_sample_count": 0, "low_mastery": 0,
                                                  "weakest": [], "leeches": []})
        asyncio.run(run())

    def test_create_original_images_idempotency_and_no_training_side_effect(self):
        images = [_png(), _jpeg() + b"TAIL-DATA", _gif()]
        encoded = [{"data_base64": base64.b64encode(item).decode(), "file_name": f"source-{i}",
                    "file_id": f"file-{i}", "download_url": "https://example.com/image"}
                   for i, item in enumerate(images)]
        payload = {
            "subject": "数学", "category": "MCP 外部题", "request_id": "req-images-1",
            "blocks": [{"section": "题目", "kind": "text", "text": "外部 AI 整理题干"},
                       {"section": "题目", "kind": "image", "image": 0},
                       {"section": "答案", "kind": "image", "image": 1}],
            "images": encoded, "cause": "粗心", "cause_statement": "用户提供的错因原话",
        }
        def formal_snapshot():
            files = {}
            for path in glob.glob(os.path.join(self.server.vault, "错题", "**", "*.md"), recursive=True):
                with open(path, "rb") as stream:
                    files[os.path.relpath(path, self.server.vault)] = hashlib.sha256(stream.read()).hexdigest()
            return files, read_commits(self.server.vault)
        before = formal_snapshot()
        async def run():
            async with _session(self.server.mcp_port, self.server.keys["all"]["secret"]) as session:
                first = _json_result(await session.call_tool("create_draft", payload))
                second = _json_result(await session.call_tool("create_draft", payload))
                self.assertEqual(first["source_channel"], "mcp")
                self.assertEqual(first["status"], "review")
                self.assertFalse(first.get("reused"))
                self.assertTrue(second.get("reused"))
                self.assertEqual(first["difficulty"], 5)
                self.assertEqual(first["blocks"][1]["box"], {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0})
                self.assertEqual(len(first["source_images"]), 3)
                self.assertEqual(first["cause_verification"], "client_asserted")
                for raw in images:
                    digest = hashlib.sha256(raw).hexdigest()
                    with open(drafts.image_path(self.server.vault, digest), "rb") as stream:
                        self.assertEqual(stream.read(), raw)
                    # 人工审核区的普通图片接口也必须提供完整原件。
                    with urllib.request.urlopen(f"http://127.0.0.1:{self.server.web_port}/api/drafts/image?sha={digest}",
                                                timeout=5) as response:
                        self.assertEqual(response.read(), raw)
                stored = drafts.get_draft(self.server.vault, first["draft_id"], readonly=True)
                self.assertNotIn("training_tasks", stored)
                self.assertEqual(stored["jobs"], [])

                concurrent_payload = {**payload, "request_id": "req-images-concurrent"}
                concurrent = await asyncio.gather(*[
                    session.call_tool("create_draft", concurrent_payload) for _ in range(3)
                ])
                concurrent_values = [_json_result(item) for item in concurrent]
                self.assertEqual(sum(1 for item in concurrent_values if not item.get("reused")), 1)
                self.assertEqual(sum(1 for item in concurrent_values if item.get("reused")), 2)
                changed_file = {**encoded[0], "data_base64": base64.b64encode(_png(3, 4)).decode()}
                conflict = await session.call_tool("create_draft", {**payload, "images": [changed_file, *encoded[1:]]})
                self.assertTrue(conflict.isError)
        asyncio.run(run())
        self.assertEqual(formal_snapshot(), before)

    def test_first_concurrent_creates_initialize_once_and_preserve_formal_data(self):
        fresh = MCPServerProcess()
        try:
            fresh.start()
            self.assertFalse(os.path.exists(os.path.join(omrs_data_dir(fresh.vault), "drafts", "drafts.db")))
            before_commits = read_commits(fresh.vault)
            paths = glob.glob(os.path.join(fresh.vault, "错题", "**", "*.md"), recursive=True)
            before_files = {path: hashlib.sha256(Path(path).read_bytes()).hexdigest() for path in paths}
            image = {"download_url": "https://example.com/cold", "file_id": "cold-original",
                     "data_base64": base64.b64encode(_png()).decode()}
            payload = {"subject": "数学", "category": "首次并发", "images": [image],
                       "blocks": [{"section": "题目", "kind": "image", "image": 0}]}

            async def run():
                async with _session(fresh.mcp_port, fresh.keys["all"]["secret"]) as session:
                    different = [_json_result(value) for value in await asyncio.gather(*[
                        session.call_tool("create_draft", {**payload, "request_id": f"cold-{n}"}) for n in range(4)
                    ])]
                    self.assertEqual(len({value["draft_id"] for value in different}), 4)
                    self.assertTrue(all(not value["reused"] for value in different))
                    same = [_json_result(value) for value in await asyncio.gather(*[
                        session.call_tool("create_draft", {**payload, "request_id": "cold-same"}) for _ in range(4)
                    ])]
                    self.assertEqual(len({value["draft_id"] for value in same}), 1)
                    self.assertEqual(sum(not value["reused"] for value in same), 1)
            asyncio.run(run())
            self.assertEqual(drafts.counts(fresh.vault)["review"], 5)
            self.assertEqual(read_commits(fresh.vault), before_commits)
            self.assertEqual({path: hashlib.sha256(Path(path).read_bytes()).hexdigest() for path in paths}, before_files)
            db = drafts.connect(fresh.vault)
            try:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM images").fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM mcp_requests").fetchone()[0], 5)
            finally:
                db.close()
        finally:
            fresh.stop()

    def test_answer_text_merge_and_whitespace_normalized_retry(self):
        image = {"download_url": "https://example.com/answer", "file_id": "answer-file",
                 "data_base64": base64.b64encode(_png()).decode()}
        payload = {"subject": " 数学 ", "category": " 答案块 ", "request_id": " answer-merge ",
                   "knowledge_points": [" 求值 ", " "], "images": [image], "blocks": [
                       {"section": "题目", "kind": "text", "text": " 题干 "},
                       {"section": "答案", "kind": "text", "text": " 第一步 ", "note": " A "},
                       {"section": "答案", "kind": "text", "text": " 第二步 ", "note": " A "},
                       {"section": "答案", "kind": "image", "image": 0},
                       {"section": "答案", "kind": "text", "text": " 第三步 "},
                       {"section": "答案", "kind": "text", "text": " 第四步 "},
                   ]}
        async def run():
            async with _session(self.server.mcp_port, self.server.keys["all"]["secret"]) as session:
                first = _json_result(await session.call_tool("create_draft", payload))
                self.assertEqual(first["subject"], "数学")
                self.assertEqual(first["category"], "答案块")
                self.assertEqual(first["knowledge_points"], ["求值"])
                self.assertEqual([item["kind"] for item in first["blocks"]], ["text", "text", "image", "text"])
                self.assertEqual(first["blocks"][1]["text"], "第一步\n\n第二步")
                self.assertEqual(first["blocks"][1]["note"], "A")
                self.assertEqual(first["blocks"][3]["text"], "第三步\n\n第四步")
                normalized = {**payload, "subject": "数学", "category": "答案块", "request_id": "answer-merge",
                              "knowledge_points": ["求值"], "blocks": [
                                  {"section": "题目", "kind": "text", "text": "题干"},
                                  {"section": "答案", "kind": "text", "text": "第一步\n\n第二步", "note": "A"},
                                  {"section": "答案", "kind": "image", "image": 0},
                                  {"section": "答案", "kind": "text", "text": "第三步\n\n第四步"},
                              ]}
                second = _json_result(await session.call_tool("create_draft", normalized))
                self.assertTrue(second["reused"])
                self.assertEqual(first["draft_id"], second["draft_id"])
        asyncio.run(run())

    def test_key_management_responses_are_not_cacheable(self):
        base = f"http://127.0.0.1:{self.server.web_port}"
        def request(path, body=None):
            data = json.dumps(body).encode() if body is not None else None
            req = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=5) as response:
                self.assertIn("no-store", response.headers.get("Cache-Control", ""))
                return json.load(response)
        created = request("/api/mcp/keys", {"name": "cache-test", "scopes": ["omrs:read"]})["key"]
        listed = request("/api/mcp/keys")
        self.assertNotIn(created["secret"], json.dumps(listed))
        request("/api/mcp/keys/revoke", {"key_id": created["key_id"]})

    def test_web_port_rejects_mcp_credentials_and_regular_write(self):
        body = json.dumps({"subject": "数学", "category": "函数", "question": "越权"}).encode()
        credentials = ({"Authorization": f"Bearer {self.server.keys['all']['secret']}"},
                       {"X-OMRS-MCP-Key": self.server.keys["all"]["secret"]})
        for headers in credentials:
            headers = {**headers, "Content-Type": "application/json"}
            for method, path, data in (("GET", "/api/auth/session", None), ("POST", "/api/auth/login", b"{}"),
                                       ("POST", "/api/create", body), ("POST", "/api/drafts/commit", b"{}"),
                                       ("POST", "/api/feedback", b"{}"), ("POST", "/api/mcp/keys", b"{}")):
                request = urllib.request.Request(f"http://127.0.0.1:{self.server.web_port}{path}", data=data,
                                                  method=method, headers=headers)
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    urllib.request.urlopen(request, timeout=5)
                self.assertEqual(caught.exception.code, 403)

    def test_discovery_scopes_remain_isolated_and_refresh_in_existing_client(self):
        from omrs.mcp import keys
        full_key = create_key(self.server.vault, "discovery-all", ["omrs:read", "draft:create"])
        write_key = create_key(self.server.vault, "discovery-create", ["draft:create"])
        from omrs.mcp.server import TOOL_SCOPES
        reads = [n for n, scope in TOOL_SCOPES.items() if scope == 'omrs:read']
        payload = {"subject": "数学", "category": "发现权限", "request_id": "discovery-only-create",
                   "blocks": [{"section": "题目", "kind": "text", "text": "待审核"}]}

        def scopes(value):
            with keys._key_lock(self.server.vault):
                data = keys._load(self.server.vault)
                row = next(row for row in data["keys"] if row["key_id"] == full_key["key_id"])
                row["scopes"] = value
                keys._save(self.server.vault, data)

        async def listing(session, names):
            result = await session.list_tools()
            self.assertEqual(set(tool.name for tool in result.tools), set(names))
            return {tool.name: tool.model_dump() for tool in result.tools}

        async def forbidden(session, name, args):
            result = await session.call_tool(name, args)
            self.assertTrue(result.isError)
            self.assertIn("forbidden:", "".join(getattr(item, "text", "") for item in result.content))

        async def run():
            async with _session(self.server.mcp_port, full_key["secret"]) as full, \
                    _session(self.server.mcp_port, self.server.keys["read"]["secret"]) as reader, \
                    _session(self.server.mcp_port, write_key["secret"]) as writer:
                write_names = ["create_draft", "create_question_workflow"]
                all_descriptions = await listing(full, [*reads, *write_names])
                read_descriptions = await listing(reader, reads)
                write_descriptions = await listing(writer, write_names)
                self.assertEqual(read_descriptions, {name: all_descriptions[name] for name in reads})
                self.assertEqual(write_descriptions, {name: all_descriptions[name] for name in write_names})
                self.assertEqual(write_descriptions["create_draft"]["meta"]["openai/fileParams"], ["images"])
                self.assertFalse(write_descriptions["create_draft"]["annotations"]["readOnlyHint"])
                before = drafts.counts(self.server.vault)
                # SDK 的全局定义缓存曾被其它客户端覆盖；调用仍独立校验。
                self.assertFalse((await full.call_tool("get_overview", {})).isError)
                await forbidden(reader, "create_draft", payload)
                await forbidden(writer, "get_overview", {})
                self.assertEqual(drafts.counts(self.server.vault), before)
                self.assertFalse((await writer.call_tool("create_draft", payload)).isError)
                await listing(reader, reads)
                await listing(writer, write_names)
                scopes(["omrs:read"])
                await listing(full, reads)
                await forbidden(full, "create_draft", payload)
                scopes(["draft:create"])
                await listing(full, write_names)
                await forbidden(full, "get_overview", {})
                self.assertFalse((await full.call_tool("create_draft", {**payload, "request_id": "discovery-changed"})).isError)
                scopes(["omrs:read", "draft:create"])
                self.assertEqual(await listing(full, [*reads, *write_names]), all_descriptions)
                await listing(reader, reads)
                await listing(writer, write_names)
        asyncio.run(run())

    def test_revoked_existing_client_cannot_discover_tools(self):
        key = create_key(self.server.vault, "discovery-revoke", ["omrs:read"])
        discovered = False
        async def run():
            nonlocal discovered
            with self.assertRaises(Exception):
                async with _session(self.server.mcp_port, key["secret"]) as session:
                    self.assertTrue((await session.list_tools()).tools)
                    discovered = True
                    revoke_key(self.server.vault, key["key_id"])
                    await session.list_tools()
        asyncio.run(run())
        self.assertTrue(discovered)

    def test_transport_rejects_untrusted_host_and_origin(self):
        body = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-11-25", "capabilities": {},
            "clientInfo": {"name": "guard-client", "version": "1"}}}
        async def run():
            async with httpx.AsyncClient(timeout=5) as client:
                for unsafe in ({"Host": "attacker.invalid"}, {"Origin": "https://attacker.invalid"}):
                    response = await client.post(f"http://127.0.0.1:{self.server.mcp_port}/mcp", json=body,
                                                 headers={"Authorization": f"Bearer {self.server.keys['all']['secret']}",
                                                          "Accept": "application/json, text/event-stream", **unsafe})
                    self.assertIn(response.status_code, (400, 403, 421))
        asyncio.run(run())


@unittest.skipUnless(MCP_AVAILABLE, "可选依赖 mcp 未安装，跳过 MCP 下载适配验收")
class MCPDownloadAdapterTests(unittest.TestCase):
    def test_invalid_block_is_rejected_before_any_download(self):
        """非法附件引用/未知字段在下载前被 SDK 工具路径拒绝。"""
        from mcp.server.auth.provider import AccessToken
        from omrs.mcp.server import build_server
        with tempfile.TemporaryDirectory(prefix="omrs-mcp-invalid-") as vault:
            manager = build_server(vault)._tool_manager
            key = create_key(vault, "invalid-tool", ["draft:create"])
            token = AccessToken(token=key["secret"], client_id=key["key_id"], scopes=key["scopes"])
            payload = {"subject": "数学", "category": "非法块", "request_id": "invalid-block",
                       "images": [{"download_url": "https://example.com/file", "file_id": "file-1"}]}
            async def run():
                with patch("omrs.mcp.server.get_access_token", return_value=token), \
                        patch("omrs.mcp.server._download") as download:
                    for block in ({"section": "题目", "kind": "image", "image": 99},
                                  {"section": "题目", "kind": "text", "text": "题目", "box": {}}):
                        with self.assertRaises(Exception):
                            await manager.call_tool("create_draft", {**payload, "blocks": [block]})
                    download.assert_not_called()
            asyncio.run(run())

    def test_expired_download_url_retry_reuses_saved_draft(self):
        """下载函数使用 mock；SDK 工具校验、草稿事务和原图保存都是真实路径。"""
        from mcp.server.auth.provider import AccessToken
        from omrs.mcp.server import build_server
        with tempfile.TemporaryDirectory(prefix="omrs-mcp-download-") as vault:
            manager = build_server(vault)._tool_manager
            key = create_key(vault, "download-key", ["omrs:read", "draft:create"])
            token = AccessToken(token=key["secret"], client_id=key["key_id"], scopes=key["scopes"])
            payload = {"subject": "数学", "category": "下载图片", "request_id": "url-retry",
                       "blocks": [{"section": "题目", "kind": "image", "image": 0}],
                       "images": [{"download_url": "https://example.com/first?temporary=1", "file_id": "stable-file"}]}
            async def run():
                with patch("omrs.mcp.server.get_access_token", return_value=token):
                    with patch("omrs.mcp.server._download", return_value=_png()) as download:
                        first = await manager.call_tool("create_draft", payload)
                        download.assert_called_once()
                    second_payload = {**payload, "images": [
                        {**payload["images"][0], "download_url": "https://example.com/expired?temporary=2"}]}
                    with patch("omrs.mcp.server._download", side_effect=ValueError("已过期")) as download:
                        second = await manager.call_tool("create_draft", second_payload)
                        download.assert_not_called()
                    self.assertEqual(first["draft_id"], second["draft_id"])
                    self.assertTrue(second["reused"])
            asyncio.run(run())

    def test_safe_download_pins_public_address_and_rejects_redirect_and_large_body(self):
        """只 mock DNS/HTTPS，不访问公网或受限网络。"""
        from omrs.mcp.server import MAX_IMAGE_BYTES, _download
        public_dns = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
        response = Mock(status=200)
        response.getheader.return_value = str(len(_png()))
        response.read1.side_effect = [_png(), b""]
        connection = Mock()
        connection.getresponse.return_value = response
        with patch("omrs.mcp.server.socket.getaddrinfo", return_value=public_dns), \
                patch("omrs.mcp.server._PinnedHTTPSConnection", return_value=connection) as factory:
            self.assertEqual(_download("https://example.com/image.png?signature=opaque"), _png())
            factory.assert_called_once_with("example.com", "93.184.216.34", timeout=10)
            response.status = 302
            with self.assertRaisesRegex(ValueError, "重定向"):
                _download("https://example.com/image.png")
            response.status = 200
            response.getheader.return_value = str(MAX_IMAGE_BYTES + 1)
            with self.assertRaisesRegex(ValueError, "8MB"):
                _download("https://example.com/image.png")

        private_dns = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))]
        with patch("omrs.mcp.server.socket.getaddrinfo", return_value=private_dns), \
                patch("omrs.mcp.server._PinnedHTTPSConnection") as factory:
            with self.assertRaisesRegex(ValueError, "受限网络"):
                _download("https://example.com/image.png")
            factory.assert_not_called()


@unittest.skipUnless(MCP_AVAILABLE, "可选依赖 mcp 未安装，跳过处理中鉴权验收")
class MCPReauthenticationTests(unittest.TestCase):
    @contextmanager
    def case(self):
        from mcp.server.auth.provider import AccessToken
        from omrs.mcp.server import build_server
        with tempfile.TemporaryDirectory(prefix="omrs-mcp-auth-race-") as vault:
            key = create_key(vault, "仅建草稿", ["draft:create"])
            token = AccessToken(token=key["secret"], client_id=key["key_id"], scopes=key["scopes"])
            server = build_server(vault)
            payload = {"subject": "数学", "category": "鉴权窗口", "request_id": "auth-race",
                       "blocks": [{"section": "题目", "kind": "text", "text": "不应泄漏的题干"},
                                  {"section": "题目", "kind": "image", "image": 0}],
                       "images": [{"download_url": "https://example.com/original", "file_id": "auth-image",
                                   "data_base64": base64.b64encode(_png()).decode()}]}
            with patch("omrs.mcp.server.get_access_token", return_value=token):
                yield vault, key, server, payload

    def change_key(self, vault, key, mode):
        from omrs.mcp import keys
        if mode == "revoke":
            revoke_key(vault, key["key_id"])
            return
        with keys._key_lock(vault):
            data = keys._load(vault)
            row = next(row for row in data["keys"] if row["key_id"] == key["key_id"])
            if mode == "expire":
                row["expires_at"] = "2020-01-01T00:00:00+00:00"
            elif mode == "scope":
                row["scopes"] = ["omrs:read"]
            elif mode == "restore":
                row.update(revoked_at=None, expires_at=None, scopes=["draft:create"])
            else:
                raise AssertionError(mode)
            keys._save(vault, data)

    def deny_at(self, vault, key, server, payload, mode, target, fn):
        """领域操作是真实路径，仅在指定完成点用事件控制 Key 失效时刻。"""
        from mcp.server.fastmcp.exceptions import ToolError
        entered, release = threading.Event(), threading.Event()

        def paused(*args, **kwargs):
            value = fn(*args, **kwargs)
            entered.set()
            if not release.wait(5):
                raise AssertionError("鉴权窗口未在限时内释放")
            return value

        async def run():
            with patch(target, side_effect=paused):
                task = asyncio.create_task(server.call_tool("create_draft", payload))
                try:
                    self.assertTrue(await asyncio.to_thread(entered.wait, 5), target)
                    self.change_key(vault, key, mode)
                finally:
                    release.set()
                with self.assertRaisesRegex(ToolError, "^forbidden:") as denied:
                    await asyncio.wait_for(task, 10)
                self.assertNotIn("不应泄漏的题干", str(denied.exception))
        asyncio.run(run())

    def test_fast_url_reuse_rechecks_after_storage_and_before_return(self):
        for target in ("omrs.mcp.server.drafts.mcp_request", "omrs.mcp.server.drafts.get_draft"):
            for mode in ("revoke", "expire", "scope"):
                with self.subTest(target=target, mode=mode), self.case() as (vault, key, server, payload):
                    from omrs.mcp import server as module
                    payload["images"][0].pop("data_base64")
                    with patch.object(module, "_download", return_value=_png()):
                        first = asyncio.run(server._tool_manager.call_tool("create_draft", payload))
                    before = drafts.get_draft(vault, first["draft_id"], readonly=True)
                    fn = drafts.mcp_request if target.endswith("mcp_request") else drafts.get_draft
                    with patch.object(module, "_download", side_effect=AssertionError("快速复用不能下载")):
                        self.deny_at(vault, key, server, payload, mode, target, fn)
                    self.assertEqual(drafts.get_draft(vault, first["draft_id"], readonly=True), before)
                    self.assertEqual(drafts.counts(vault)["review"], 1)

    def test_processed_inline_reuse_and_new_create_recheck_key(self):
        for reuse in (False, True):
            for mode in ("revoke", "expire", "scope"):
                with self.subTest(reuse=reuse, mode=mode), self.case() as (vault, key, server, payload):
                    from omrs.mcp import server as module
                    first = asyncio.run(server._tool_manager.call_tool("create_draft", payload)) if reuse else None
                    self.deny_at(vault, key, server, payload, mode, "omrs.mcp.server._parse_image", module._parse_image)
                    self.assertEqual(drafts.counts(vault)["review"], int(reuse))
                    images = Path(drafts.images_dir(vault))
                    self.assertEqual(len(list(images.iterdir())), int(reuse))
                    if first:
                        self.assertEqual(Path(drafts.image_path(vault, hashlib.sha256(_png()).hexdigest())).read_bytes(), _png())

    def test_key_loss_while_waiting_for_final_write_lock(self):
        from mcp.server.fastmcp.exceptions import ToolError
        from omrs.mcp import server as module
        for reuse in (False, True):
            for mode in ("revoke", "expire", "scope"):
                with self.subTest(reuse=reuse, mode=mode), self.case() as (vault, key, server, payload):
                    if reuse:
                        asyncio.run(server._tool_manager.call_tool("create_draft", payload))
                    parsed, held, waiting, release = [threading.Event() for _ in range(4)]
                    real_parse, real_lock = module._parse_image, locking.write_lock

                    def parse(value):
                        result = real_parse(value)
                        parsed.set()
                        if not held.wait(5):
                            raise AssertionError("测试持锁线程未就绪")
                        return result

                    def hold():
                        with real_lock():
                            held.set()
                            if not release.wait(5):
                                raise AssertionError("测试写锁未释放")

                    def observed_lock(*args, **kwargs):
                        if parsed.is_set() and held.is_set() and not locking.held_by_current_thread():
                            waiting.set()
                        return real_lock(*args, **kwargs)

                    async def run():
                        with patch.object(module, "_parse_image", side_effect=parse), \
                                patch.object(locking, "write_lock", side_effect=observed_lock):
                            request = asyncio.create_task(server.call_tool("create_draft", payload))
                            holder = None
                            try:
                                self.assertTrue(await asyncio.to_thread(parsed.wait, 5))
                                holder = asyncio.create_task(asyncio.to_thread(hold))
                                self.assertTrue(await asyncio.to_thread(waiting.wait, 5))
                                self.change_key(vault, key, mode)
                            finally:
                                release.set()
                            if holder:
                                await asyncio.wait_for(holder, 10)
                            with self.assertRaisesRegex(ToolError, "^forbidden:"):
                                await asyncio.wait_for(request, 10)
                    asyncio.run(run())
                    self.assertEqual(drafts.counts(vault)["review"], int(reuse))
                    self.assertEqual(len(list(Path(drafts.images_dir(vault)).iterdir())), int(reuse))

    def test_key_loss_while_waiting_for_storage_migration(self):
        from mcp.server.fastmcp.exceptions import ToolError
        for mode in ("revoke", "expire", "scope"):
            with self.subTest(mode=mode), self.case() as (vault, key, server, payload):
                migrating, waiting, release = [threading.Event() for _ in range(3)]
                real_initialize, real_lock = drafts._initialize, locking.write_lock

                def initialize(*args):
                    real_initialize(*args)
                    migrating.set()
                    if not release.wait(5):
                        raise AssertionError("迁移未在限时内释放")

                def observed_lock(*args, **kwargs):
                    if migrating.is_set() and not locking.held_by_current_thread():
                        waiting.set()
                    return real_lock(*args, **kwargs)

                async def run():
                    with patch.object(drafts, "_initialize", side_effect=initialize), \
                            patch.object(locking, "write_lock", side_effect=observed_lock):
                        migration = asyncio.create_task(asyncio.to_thread(drafts.counts, vault))
                        request = None
                        try:
                            self.assertTrue(await asyncio.to_thread(migrating.wait, 5))
                            request = asyncio.create_task(server.call_tool("create_draft", payload))
                            self.assertTrue(await asyncio.to_thread(waiting.wait, 5))
                            self.change_key(vault, key, mode)
                        finally:
                            release.set()
                        await asyncio.wait_for(migration, 10)
                        if request:
                            with self.assertRaisesRegex(ToolError, "^forbidden:"):
                                await asyncio.wait_for(request, 10)
                asyncio.run(run())
                self.assertEqual(drafts.counts(vault)["review"], 0)
                self.assertEqual(list(Path(drafts.images_dir(vault)).iterdir()), [])

    def test_committed_data_survives_key_loss_before_response(self):
        for mode in ("revoke", "expire", "scope"):
            with self.subTest(mode=mode), self.case() as (vault, key, server, payload):
                self.deny_at(vault, key, server, payload, mode,
                             "omrs.mcp.server.drafts.create_mcp_draft", drafts.create_mcp_draft)
                record = drafts.mcp_request(vault, key["key_id"], payload["request_id"])
                self.assertIsNotNone(record)
                self.assertEqual(drafts.counts(vault)["review"], 1)
                sha = hashlib.sha256(_png()).hexdigest()
                self.assertEqual(Path(drafts.image_path(vault, sha)).read_bytes(), _png())
                self.change_key(vault, key, "restore")
                reused = asyncio.run(server._tool_manager.call_tool("create_draft", payload))
                self.assertTrue(reused["reused"])
                self.assertEqual(reused["draft_id"], record["draft_id"])

    def test_valid_create_only_key_reuses_current_manual_and_discarded_state(self):
        with self.case() as (vault, key, server, payload):
            manager = server._tool_manager
            first = asyncio.run(manager.call_tool("create_draft", payload))
            saved = drafts.get_draft(vault, first["draft_id"], readonly=True)
            edited = drafts.update_draft(vault, saved["id"], saved["revision"], {"category": "人工分类"}, saved["blocks"])
            reused = asyncio.run(manager.call_tool("create_draft", payload))
            self.assertTrue(reused["reused"])
            self.assertEqual(reused["category"], "人工分类")
            drafts.discard_draft(vault, edited["id"], edited["revision"])
            discarded = asyncio.run(manager.call_tool("create_draft", payload))
            self.assertTrue(discarded["reused"])
            self.assertEqual(discarded["status"], "discarded")
            self.assertEqual(discarded["draft_id"], first["draft_id"])


@unittest.skipUnless(MCP_AVAILABLE, "可选依赖 mcp 未安装，跳过原生题图协议验收")
class MCPQuestionImageProtocolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tests.test_question_images import animated_gif
        cls.server = MCPServerProcess()
        cls.images = {"first.png": (_png() + b"PNG-ORIGINAL-TAIL", "image/png"),
                      "jpeg.png": (_jpeg() + b"JPEG-ORIGINAL-TAIL", "image/jpeg"),
                      "answer.png": (_gif(), "image/gif"),
                      "animated.bin": (animated_gif(3), "image/gif")}
        attachments = Path(cls.server.vault) / "错题" / "附件"
        attachments.mkdir(parents=True, exist_ok=True)
        for name, (raw, _) in cls.images.items():
            (attachments / name).write_bytes(raw)
        cls.uid = create_question(cls.server.vault, "物理", "协议题图", 5,
            question_text="![先出现的 Markdown](animated.bin)\n![[first.png]]\n"
                          + "长题干" * 600 + "\n![[jpeg.png]]\n![[first.png]]",
            answer_text="![[answer.png]]")["uid"]
        cls.bad_uid = create_question(cls.server.vault, "物理", "损坏图", 5,
                                      question_text="![[damaged.png]]")["uid"]
        (attachments / "damaged.png").write_bytes(_png()[:-15])
        cls.missing_uid = create_question(cls.server.vault, "物理", "缺失图", 5,
                                          question_text="![[missing.png]]")["uid"]
        cls.duplicate_uid = create_question(cls.server.vault, "物理", "重名图", 5,
                                            question_text="![[duplicate.png]]")["uid"]
        (attachments / "duplicate.png").write_bytes(_png())
        (attachments / "nested").mkdir()
        (attachments / "nested" / "duplicate.png").write_bytes(_png(3, 3))
        cls.large_uid = create_question(cls.server.vault, "物理", "大图", 5,
                                       question_text="![[large.png]]")["uid"]
        cls.large = _png() + b"\0" * (8 * 1024 * 1024 - len(_png()))
        (attachments / "large.png").write_bytes(cls.large)
        try:
            cls.server.start()
        except BaseException:
            cls.server.stop()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def assert_image(self, result, raw, mime):
        self.assertFalse(result.isError)
        self.assertIsNone(result.structuredContent)
        self.assertEqual(len(result.content), 1)
        self.assertEqual(result.content[0].type, "image")
        self.assertEqual(result.content[0].mimeType, mime)
        self.assertEqual(base64.b64decode(result.content[0].data), raw)

    def test_get_question_to_native_images_preserves_order_bytes_and_business_data(self):
        commits = read_commits(self.server.vault)
        before = read_tools.get_question({"vault": self.server.vault}, {"uid": self.uid})["result"]
        drafts_before = drafts.list_drafts(self.server.vault, readonly=True)

        async def run():
            async with _session(self.server.mcp_port, self.server.keys["read"]["secret"]) as session:
                remote = _json_result(await session.call_tool("get_question", {"uid": self.uid}))
                self.assertEqual(remote, before)
                self.assertIn("已截断", remote["sections"]["题目"])
                self.assertEqual(set(remote["images"]), set(self.images))
                for index, name in enumerate(remote["images"]):
                    result = await session.call_tool("get_question_image",
                                                     {"uid": " " + self.uid + " ", "image_index": index})
                    self.assert_image(result, *self.images[name])
                self.assertEqual(_json_result(await session.call_tool("get_question", {"uid": self.uid})), before)
        asyncio.run(run())
        self.assertEqual(read_commits(self.server.vault), commits)
        self.assertEqual(drafts.list_drafts(self.server.vault, readonly=True), drafts_before)

    def test_get_question_can_attach_images_in_one_call(self):
        async def run():
            async with _session(self.server.mcp_port, self.server.keys["read"]["secret"]) as session:
                result = await session.call_tool("get_question", {"uid": self.uid, "include_images": True})
                self.assertFalse(result.isError)
                data = json.loads(result.content[0].text)
                plain = _json_result(await session.call_tool("get_question", {"uid": self.uid}))
                self.assertEqual({key: value for key, value in data.items()
                                  if key not in ("attached_images", "skipped_images")}, plain)
                self.assertEqual([item["name"] for item in data["attached_images"]], data["images"][:6])
                self.assertEqual(len(data["attached_images"]) + len(data["skipped_images"]), len(data["images"]))
                pictures = result.content[1:]
                self.assertEqual(len(pictures), len(data["attached_images"]))
                for item, picture in zip(data["attached_images"], pictures):
                    raw, mime = self.images[item["name"]]
                    self.assertEqual((picture.type, picture.mimeType), ("image", mime))
                    self.assertEqual(base64.b64decode(picture.data), raw)
                # 单张不可读时正文照常返回，并说明原因。
                result = await session.call_tool("get_question", {"uid": self.duplicate_uid, "include_images": True})
                self.assertFalse(result.isError)
                data = json.loads(result.content[0].text)
                self.assertEqual((len(result.content), data["attached_images"]), (1, []))
                self.assertIn("不唯一", data["skipped_images"][0]["reason"])
                for bad in (1, "true", None):
                    denied = await session.call_tool("get_question", {"uid": self.uid, "include_images": bad})
                    self.assertTrue(denied.isError)
                    self.assertIn("invalid_arguments:", denied.content[0].text)
        asyncio.run(run())

    def test_three_scopes_discover_and_call_native_image_independently(self):
        writer = create_key(self.server.vault, "仅建草稿读图拒绝", ["draft:create"])

        async def run():
            async with _session(self.server.mcp_port, self.server.keys["all"]["secret"]) as full, \
                    _session(self.server.mcp_port, self.server.keys["read"]["secret"]) as reader, \
                    _session(self.server.mcp_port, writer["secret"]) as write:
                from omrs.mcp.server import TOOL_SCOPES
                read_count = sum(s == 'omrs:read' for s in TOOL_SCOPES.values())
                for client, count, visible in ((full, read_count + 2, True), (reader, read_count, True), (write, 2, False)):
                    tools = (await client.list_tools()).tools
                    self.assertEqual(len(tools), count)
                    self.assertEqual("get_question_image" in {tool.name for tool in tools}, visible)
                # 写客户端刚做过发现，SDK 共享描述缓存不能影响读客户端调用。
                denied = await write.call_tool("get_question_image", {"uid": self.uid, "image_index": 0})
                self.assertTrue(denied.isError)
                self.assertIn("forbidden:", denied.content[0].text)
                names = _json_result(await reader.call_tool("get_question", {"uid": self.uid}))["images"]
                result = await reader.call_tool("get_question_image", {"uid": self.uid, "image_index": 0})
                self.assert_image(result, *self.images[names[0]])
        asyncio.run(run())

    def test_invalid_requests_are_text_errors_without_image_or_server_paths(self):
        async def run():
            async with _session(self.server.mcp_port, self.server.keys["read"]["secret"]) as session:
                cases = [
                    ({"uid": self.uid, "image_index": -1}, "invalid_arguments:", ""),
                    ({"uid": self.uid, "image_index": True}, "invalid_arguments:", ""),
                    ({"uid": self.uid, "image_index": 1.0}, "invalid_arguments:", ""),
                    ({"uid": self.uid, "image_index": 0, "path": "/private/image"}, "invalid_arguments:", ""),
                    ({"uid": " \t\n\u3000", "image_index": 0}, "invalid_arguments:", ""),
                    ({"uid": "不存在999", "image_index": 0}, "invalid_request:", "题目不存在"),
                    ({"uid": "函数1", "image_index": 0}, "invalid_request:", "没有引用图片"),
                    ({"uid": self.uid, "image_index": 99}, "invalid_request:", "超出"),
                    ({"uid": self.missing_uid, "image_index": 0}, "invalid_request:", "图片不存在"),
                    ({"uid": self.duplicate_uid, "image_index": 0}, "invalid_request:", "文件名不唯一"),
                    ({"uid": self.bad_uid, "image_index": 0}, "invalid_request:", "无法完整解码"),
                ]
                for args, prefix, message in cases:
                    with self.subTest(args=args):
                        result = await session.call_tool("get_question_image", args)
                        self.assertTrue(result.isError)
                        self.assertTrue(all(item.type == "text" for item in result.content))
                        text = "".join(item.text for item in result.content)
                        self.assertIn(prefix, text)
                        self.assertIn(message, text)
                        self.assertNotIn(self.server.vault, text)
                        self.assertNotIn("/private/image", text)
        asyncio.run(run())

    def test_eight_mib_output_is_original_and_over_limit_returns_no_image(self):
        target = Path(self.server.vault) / "错题" / "附件" / "large.png"

        async def run():
            async with _session(self.server.mcp_port, self.server.keys["read"]["secret"]) as session:
                result = await session.call_tool("get_question_image", {"uid": self.large_uid, "image_index": 0})
                self.assert_image(result, self.large, "image/png")
                with target.open("ab") as stream:
                    stream.write(b"x")
                result = await session.call_tool("get_question_image", {"uid": self.large_uid, "image_index": 0})
                self.assertTrue(result.isError)
                self.assertTrue(all(item.type == "text" for item in result.content))
                self.assertIn("8 MiB", result.content[0].text)
        try:
            asyncio.run(run())
        finally:
            target.write_bytes(self.large)

    def test_existing_sdk_client_cannot_read_image_after_key_revocation(self):
        key = create_key(self.server.vault, "吊销读图", ["omrs:read"])

        async def run():
            active_call_completed = False
            # 401 也会从 SDK 的 TaskGroup 退出阶段传播，断言覆盖会话退出。
            with self.assertRaises(Exception):
                async with _session(self.server.mcp_port, key["secret"]) as session:
                    first = await session.call_tool("get_question_image", {"uid": self.uid, "image_index": 0})
                    self.assertFalse(first.isError)
                    active_call_completed = True
                    revoke_key(self.server.vault, key["key_id"])
                    await session.call_tool("get_question_image", {"uid": self.uid, "image_index": 0})
            self.assertTrue(active_call_completed)
        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
