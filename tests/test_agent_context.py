"""助手消息的页面上下文：白名单校验、只存标识、发给模型时作为本条消息的前缀，界面仍显示原文。"""
import os
import shutil
import tempfile
import unittest
from unittest import mock

from omrs.agent import context as page_context
from omrs.agent import runtime as agent_runtime
from omrs.agent.runtime import AgentError, AgentRuntime
from omrs.common import load_config, save_config
from tests.test_agent_images import StubClient


class NormalizeTest(unittest.TestCase):
    def test_whitelist_and_shape(self):
        self.assertIsNone(page_context.normalize(None))
        self.assertIsNone(page_context.normalize({"refs": []}))
        ctx = page_context.normalize({"page": "questions", "refs": [
            {"kind": "question", "id": " Q-1 "}, {"kind": "question", "id": "Q-1"}, {"kind": "filter", "id": "科目=数学"}]})
        self.assertEqual(ctx, {"page": "questions", "refs": [{"kind": "question", "id": "Q-1"}, {"kind": "filter", "id": "科目=数学"}]})
        bad = [[], {"page": "Questions!"}, {"refs": [{"kind": "file", "id": "/etc/passwd"}]},
               {"refs": [{"kind": "question", "id": "a\nb"}]}, {"refs": [{"kind": "question", "id": "x", "label": "y"}]},
               {"refs": [{"kind": "question", "id": str(i)} for i in range(21)]}, {"page": "x", "extra": 1}]
        for raw in bad:
            with self.assertRaises(ValueError, msg=raw):
                page_context.normalize(raw)

    def test_prefix_quotes_ids(self):
        text = page_context.prefix({"page": "zuoyebang", "refs": [{"kind": "zuoyebang_render", "id": 'r"1'}]})
        self.assertIn("当前页面：zuoyebang", text)
        self.assertIn('作业帮候选："r\\"1"', text)


class PostMessageContextTest(unittest.TestCase):
    def setUp(self):
        self.vault = tempfile.mkdtemp(prefix="omrs-ctx-")
        os.makedirs(os.path.join(self.vault, "错题"))
        cfg = load_config(self.vault)
        cfg.update({"agent_enabled": True, "agent_base_url": "http://127.0.0.1:9", "agent_api_key": "k", "agent_model": "m"})
        save_config(self.vault, cfg)
        self.client = StubClient()
        patcher = mock.patch.object(agent_runtime, "make_client", return_value=self.client)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.vault, True)
        self.rt = AgentRuntime(self.vault)
        self.conv = self.rt.create_conversation("")["id"]

    def wait(self, run_id):
        import time
        deadline = time.monotonic() + 5
        while self.rt.store.run(run_id)["status"] != "done" and time.monotonic() < deadline:
            self.rt.events(run_id, 0, 0.1)
            time.sleep(0.01)

    def test_context_reaches_model_but_not_the_visible_text(self):
        out = self.rt.post_message(self.conv, "讲讲这题", None, {"page": "questions", "refs": [{"kind": "question", "id": "Q-7"}]})
        self.wait(out["run_id"])
        user = [m for m in self.rt.store.messages(self.conv) if m["role"] == "user"][0]
        self.assertEqual(user["content"], "讲讲这题")
        self.assertEqual(user["_context"]["refs"], [{"kind": "question", "id": "Q-7"}])
        sent = self.client.seen[0][-1]["content"]
        self.assertTrue(sent.startswith("[页面上下文]"))
        self.assertIn('题目："Q-7"', sent)
        self.assertTrue(sent.endswith("讲讲这题"))
        item = self.rt.conversation(self.conv)["items"][0]
        self.assertEqual(item["text"], "讲讲这题")
        self.assertEqual(item["context"]["page"], "questions")

    def test_invalid_context_rejects_the_whole_message(self):
        with self.assertRaises(AgentError) as caught:
            self.rt.post_message(self.conv, "x", None, {"refs": [{"kind": "shell", "id": "rm"}]})
        self.assertEqual(caught.exception.status, 400)
        self.assertEqual(self.rt.store.message_count(self.conv), 0)


if __name__ == "__main__":
    unittest.main()
