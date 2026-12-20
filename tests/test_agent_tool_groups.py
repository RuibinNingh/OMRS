"""验证工具按轮加载、正文读取保护，以及图片引用经原审核链保存。"""
import base64
import json
import os
import tempfile
import time
import unittest
from unittest import mock

from omrs import ai_review, drafts, problem_assets
from omrs.agent import runtime
from omrs.agent.store import AgentStore
from omrs.agent.tools import build_registry, groups
from omrs.agent.loop import validate_args
from omrs.common import save_config
from omrs.creation import create_question
from omrs.question_ops import get_question_raw, save_question_markdown
from tests.test_agent_images import png
from tests.test_agent_loop import Stub, reply


class RecordingModel(Stub):
    def __init__(self, replies):
        super().__init__(replies)
        self.tools = []
        self.call_count = 0

    def complete(self, messages, tools=None, **kwargs):
        self.tools.append([tool["function"]["name"] for tool in tools])
        self.call_count += 1
        response = super().complete(messages, tools, **kwargs)
        for call in response["tool_calls"]:
            call["id"] = f"round{self.call_count}-{call['id']}"
        return response


class AgentGroupTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.vault = folder.name
        save_config(self.vault, {"agent_enabled": True, "agent_base_url": "http://127.0.0.1:9",
                                 "agent_api_key": "fixture", "agent_model": "stub", "agent_vision": True})
        self.rt = runtime.get_runtime(self.vault)
        self.addCleanup(lambda: runtime._RUNTIMES.pop(os.path.abspath(self.vault), None))
        self.conv = self.rt.create_conversation()["id"]

    def run_message(self, replies, images=None, context=None, conv=None):
        client = RecordingModel(replies)
        with mock.patch.object(runtime, "make_client", return_value=client):
            run_id = self.rt.post_message(conv or self.conv, "测试", images, context)["run_id"]
            deadline = time.monotonic() + 10
            while self.rt.store.run(run_id)["status"] != "done" and time.monotonic() < deadline:
                self.rt.events(run_id, 0, .1)
                time.sleep(.01)
        self.assertEqual(self.rt.store.run(run_id)["reason"], "completed")
        return client, self.rt.store.event_page(run_id)["events"]

    def test_only_advertised_tools_execute_and_groups_survive_store_reopen(self):
        calls = [("load_tools", {"groups": ["录题", "改题"]}), ("list_drafts", {})]
        model, events = self.run_message([reply(calls=calls), reply(calls=[("list_drafts", {})]), reply("完成")])
        self.assertEqual(model.tools[0], list(groups.CORE))
        self.assertEqual(model.tools[1][:4], model.tools[0])
        self.assertIn("create_draft", model.tools[1])
        self.assertIn("get_question_content", model.tools[1])
        self.assertEqual(model.tools[1].count("describe_image"), 1)
        self.assertNotIn("get_analytics", model.tools[1])
        ended = [event["data"] for event in events if event["type"] == "tool.end"]
        self.assertEqual([event["status"] for event in ended], ["done", "error", "done"])
        self.assertIn("尚未加载", ended[1]["error"])
        self.assertEqual(ended[0]["budget"]["writes"], 0)
        self.assertEqual(AgentStore(self.vault).tool_groups(self.conv), ["录题", "改题"])
        model_again, _ = self.run_message([reply("完成")])
        self.assertEqual(model_again.tools[0], model.tools[1])

    def test_attachment_and_context_preload_on_first_request(self):
        model, _ = self.run_message([reply("完成")], [png(1)],
                                    {"page": "schedule", "refs": [{"kind": "session", "id": "EXP-1"}]})
        self.assertIn("create_draft", model.tools[0])
        self.assertIn("get_session", model.tools[0])
        text = model.seen[0][-1]["content"][0]["text"]
        self.assertIn("已加载工具组规则", text)
        separate = self.rt.create_conversation()["id"]
        model, events = self.run_message([reply(calls=[("load_tools", {"groups": ["未知"]})]), reply("完成")], conv=separate)
        self.assertEqual(model.tools, [list(groups.CORE), list(groups.CORE)])
        self.assertTrue(any("可用：" in event["data"].get("error", "") for event in events))

    def test_model_loop_uses_combined_question_workflow_for_one_request(self):
        args = {
            "subject": "数学", "category": "函数", "difficulty": 8,
            "blocks": [{"section": "题目", "kind": "text", "text": "求 x+1=2"}],
            "problem": {"new_problem": {"title": "移项错误"}},
        }
        client, events = self.run_message([
            reply(calls=[("load_tools", {"groups": ["录题"]})]),
            reply(calls=[("create_question_workflow", args)]),
            reply("题目和问题已作为一项任务送到审核中心。"),
        ])
        self.assertIn("create_question_workflow", client.tools[1])
        ended = [event["data"] for event in events if event["type"] == "tool.end"]
        workflow = next(item for item in ended if item.get("result", {}).get("workflow_id"))
        self.assertEqual(workflow["result"]["status"], "pending_review")
        self.assertIn("draft_id", workflow["result"]["artifacts"])
        self.assertEqual(workflow["result"]["next_actions"][0]["type"], "review")
        self.assertTrue(workflow["result"]["pending_review"])
        self.assertFalse(workflow["result"]["executed"])
        pending = [item for item in ai_review.items(self.vault, {"view": "pending"})["items"]
                   if item.get("tool") == "create_question_workflow"]
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["operation_id"], workflow["result"]["operation_id"])
        self.assertEqual(ai_review.get(self.vault, pending[0]["operation_id"])["preview"]["draft"]["difficulty"], 8)

    def hooks(self):
        run_id = "run_" + self.conv
        run = runtime.Run(run_id, self.conv, "stub", self.rt.store)
        self.rt.store.create_run(run.id, self.conv, "stub")
        self.rt.runs[run.id] = run
        return runtime.Hooks(self.rt, run, build_registry())

    def test_full_read_requires_every_page_and_the_current_version(self):
        q = create_question(self.vault, "数学", "函数", 5, question_text="原题",
                            answer_text="开头" + "长" * 1800 + "结尾")
        uid = q["uid"]
        hooks = self.hooks()
        read = hooks.registry.get("get_question_content")
        modify = hooks.registry.get("update_question_section")
        args = {"uid": uid, "section": "答案", "content": "替换答案"}
        self.rt.set_permission_mode(self.conv, "hold")

        def propose(call_id):
            return hooks.before_tool_call({"id": call_id, "name": modify.name, "args": args}, modify)

        def page(call_id, **options):
            call = {"id": call_id, "name": read.name, "args": {"uid": uid, "section": "答案", **options}}
            result = hooks.execute(call, read)
            hooks.after_tool_call(call, read, result)
            return result["result"]

        self.assertIn("读完", propose("before")["error"])
        first = page("read1")
        current = first["content_hash"]
        skipped = page("skipped", offset=1800, expected_hash=current)
        self.assertIsNone(skipped["next_offset"])
        hooks.context_estimate("", [], [])
        self.assertIn("读完", propose("partial")["error"])
        second = page("read2", offset=first["next_offset"], expected_hash=current)
        final = page("read3", offset=second["next_offset"], expected_hash=current)
        self.assertEqual(first["content"] + second["content"] + final["content"], "开头" + "长" * 1800 + "结尾")
        self.assertIn("读完", propose("same_round")["error"])
        hooks.context_estimate("", [], [])
        self.assertEqual(propose("full")["status"], "deferred")
        prev = get_question_raw(self.vault, uid)["markdown"]
        save_question_markdown(self.vault, uid, prev.replace("结尾", "新版本"))
        self.assertIn("读完", propose("stale")["error"])

    def test_batch_and_analysis_tools_use_real_fixture_data(self):
        q = create_question(self.vault, "数学", "函数", 5, question_text="求零点")
        registry = build_registry()
        ctx = {"vault": self.vault}
        for name, args, field in (
            ("get_questions", {"uids": [q["uid"], "无此题"]}, "items"),
            ("get_question_history", {"uid": q["uid"], "view": "content_versions"}, "items"),
            ("get_learning_history", {}, "items"),
            ("get_analytics", {"view": "overview"}, "overview"),
        ):
            self.assertIn(field, registry.get(name).run(ctx, args)["result"])
        out = registry.get("get_questions").run(ctx, {"uids": [q["uid"], "无此题"]})["result"]
        self.assertEqual(out["items"][0]["uid"], q["uid"])
        self.assertEqual(out["items"][1]["error"]["code"], "not_found")

    def test_problem_schemas_and_owned_image_use_confirm_chain(self):
        hooks = self.hooks()
        tool = hooks.registry.get("add_problem_asset")
        create = hooks.registry.get("create_problem")
        self.assertNotIn("data_base64", tool.schema["properties"])
        self.assertNotIn("withdrawn", create.schema["properties"])
        self.assertTrue(validate_args(create.schema, {"request_id": "a", "title": "题", "image": "IMG-1"}))
        self.rt.set_permission_mode(self.conv, "hold")
        other = drafts.add_image(self.vault, png(1), "other", hooks.run.id)
        args = {"request_id": "asset-1", "image": other["ref"]}
        call = {"id": "foreign", "name": tool.name, "args": args}
        self.assertIn("本对话里没有", hooks.before_tool_call(call, tool)["error"])
        attachment = png(2)
        image = drafts.add_image(self.vault, attachment, self.conv, hooks.run.id)
        call = {"id": "owned", "name": tool.name, "args": {**args, "image": image["ref"]}}
        self.assertEqual(hooks.before_tool_call(call, tool)["status"], "deferred")
        row = ai_review.by_identity(self.vault, runtime._review_identity(hooks.run.id, call["id"]))
        raw = base64.b64decode(attachment.split(",", 1)[1])
        self.assertEqual(base64.b64decode(row["payload"]["data_base64"]), raw)
        self.assertEqual(row["preview"]["asset"]["mime"], "image/png")
        approved = ai_review.decide(self.vault, row["operation_id"], 1, "approve")
        self.assertEqual(approved["status"], "applied")
        self.assertEqual(problem_assets.read(self.vault, approved["result"]["asset"]["id"]), (raw, "image/png"))
        from tests.test_schedule_banner import SVG
        svg_call = {"id": "svg", "name": tool.name, "args": {"request_id": "asset-2", "svg": SVG}}
        self.assertEqual(hooks.before_tool_call(svg_call, tool)["status"], "deferred")
        svg_row = ai_review.by_identity(self.vault, runtime._review_identity(hooks.run.id, svg_call["id"]))
        self.assertEqual(svg_row["preview"]["asset"]["mime"], "image/svg+xml")

    def test_definition_size_and_group_coverage(self):
        registry = build_registry({"draft_mode": "confirm"})
        self.assertEqual(set(registry.names()), set(groups.CORE).union(*map(set, groups.GROUPS.values())))
        self.assertLess(len(json.dumps(registry.schemas(), ensure_ascii=False)), 26000)
        registry.scope([])
        self.assertEqual(len(registry.schemas()), 4)
