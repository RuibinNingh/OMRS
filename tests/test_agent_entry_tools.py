"""助手的作业帮工具使用暂存记录和真实队列，外部服务与渲染均用替身。"""
import unittest
from unittest import mock

from omrs import drafts
from omrs.agent import context
from omrs.agent.tools import build_registry
from omrs.zuoyebang import jobs, service_config, store
from tests import test_entry_jobs
from tests.test_agent_images import png


class EntryToolsTest(unittest.TestCase):
    search = test_entry_jobs.EntryJobsTest.search
    run_queue = test_entry_jobs.EntryJobsTest.run_queue

    def setUp(self):
        test_entry_jobs.EntryJobsTest.setUp(self)
        self.registry = build_registry()
        self.ctx = {"vault": self.vault, "conversation_id": "conversation"}
        self.identity = self.search([2, 1])
        record = store.read(self.vault, self.identity)
        record["source"] = [{"question": {"content": "<p>题干</p>"}, "answer": [{"content": "答 &amp; 解"}]}
                            for _ in record["candidates"]]
        store.save(self.vault, self.identity, record)

    def run_tool(self, name, **args):
        return self.registry.get(name).run(self.ctx, args)["result"]

    def test_search_uses_owned_image_and_job(self):
        image = drafts.add_image(self.vault, png(1), "conversation", "run")
        service_config.save(self.vault, {"api_key": "fixture-key"})
        record = store.read(self.vault, self.identity)
        with mock.patch.object(jobs, "search", return_value=jobs.public_record(record)) as worker:
            result = self.run_tool("zuoyebang_search", image=image["ref"])
            self.assertEqual(result["search_id"], self.identity)
            self.assertEqual(result["region_count"], 2)
            self.assertEqual(result["locations"][0]["candidates"], [0, 1])
            self.assertNotIn("fixture-key", str(result))
            self.assertTrue(worker.call_args.args[1]["image"].startswith(b"\x89PNG"))
            with self.assertRaisesRegex(ValueError, "本对话里没有"):
                self.run_tool("zuoyebang_search", image="IMG-42")
        self.assertEqual(worker.call_count, 1)

    def test_preview_and_context(self):
        with self.assertRaisesRegex(ValueError, "不属于"):
            self.run_tool("zuoyebang_preview", search_id=self.identity, location=1, candidate=0)
        result = self.run_tool("zuoyebang_preview", search_id=self.identity, location=0, candidate=1)
        self.assertEqual(result["question"], "题干")
        self.assertEqual(result["answer"], "答 & 解")
        record = self.fake.records[result["render_id"]]
        store.save(self.vault, record["id"], {**record, "search_id": self.identity, "source": {"secret": "隐藏"}})
        ctx = {"page": "zuoyebang", "refs": [{"kind": "zuoyebang_render", "id": record["id"]}]}
        sent = context.prefix(ctx, self.vault)
        for value in (result["render_id"], self.identity, "候选1"):
            self.assertIn(value, sent)
        self.assertNotIn("隐藏", sent)

    def test_submit_and_query_include_reused_locations(self):
        first = self.run_tool("start_entry_job", search_id=self.identity, locations=[0])
        second = self.run_tool("start_entry_job", search_id=self.identity, locations=[0, 1, 1])
        self.assertEqual((first["created"], second["created"]), (1, 1))
        self.run_queue()
        one = self.run_tool("get_entry_job", job_id=first["job_id"])["items"][0]
        all_items = self.run_tool("get_entry_job", job_id=second["job_id"])["items"]
        self.assertEqual({i["location"] for i in all_items}, {0, 1})
        self.assertIn(one, all_items)
        self.assertTrue(all(i["status"] == "done" and i["draft_id"] for i in all_items))
