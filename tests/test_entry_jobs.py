"""自动录入任务：选题提交、后台生成草稿、画框、失败重试、重启恢复与换候选。"""
import http.client
import json
import os
import struct
import threading
import tempfile
import unittest
import uuid
import zlib
from unittest import mock

from http.server import ThreadingHTTPServer

from omrs import drafts, entry_jobs
from omrs.server import OMRSHandler
from omrs.zuoyebang import jobs, store


def _png(width, height, shade):
    row = b"\x00" + bytes([shade, 40, 80]) * width
    raw = zlib.compress(row * height)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", raw) + chunk(b"IEND", b""))


class FakeZyb:
    """替换作业帮渲染、提取与读图；记录保存在内存里。"""

    def __init__(self):
        self.records, self.blobs, self.calls = {}, {}, []
        self.fail_render = 0
        self.answer_mode = "image"

    def _new(self, record, blobs):
        identity = "render-" + uuid.uuid4().hex
        record = {"id": identity, "kind": "render", "status": "ready", "extraction": {}, **record}
        self.records[identity] = record
        for role, raw in blobs.items():
            self.blobs[(identity, role)] = raw
        return dict(record)

    def render_source(self, vault, payload):
        self.calls.append(("crop", payload["bounds"]))
        shade = int(payload["bounds"]["x"]) % 200 + 10
        return self._new({"source_kind": "crop", "images": {"question": {"width": 8}, "answer": {"empty": True}}},
                         {"question": _png(8, 6, shade)})

    def render(self, vault, payload):
        self.calls.append(("render", payload["candidate"]["index"]))
        if self.fail_render:
            self.fail_render -= 1
            raise store.ZybError("渲染失败，原内容已保留")
        index = payload["candidate"]["index"]
        return self._new({"candidate": payload["candidate"],
                          "images": {"question": {"width": 10}, "answer": {"width": 10}}},
                         {"question": _png(10, 5, 100 + index), "answer": _png(10, 4, 150 + index)})

    def extract(self, vault, payload):
        record = self.records[payload["render_id"]]
        self.calls.append(("extract", record["id"]))
        for role in ("question", "answer"):
            if record["images"][role].get("empty"):
                record["extraction"][role] = {"status": "empty", "mode": "none", "text": ""}
            elif role == "question":
                record["extraction"][role] = {"status": "done", "mode": "text", "text": f"题干 {record['id'][-4:]} \\(x^2\\)"}
            else:
                record["extraction"][role] = {"status": "done", "mode": self.answer_mode,
                                              "text": "答案文字" if self.answer_mode == "text" else ""}
        record["classification"] = {"subject": "数学", "category": "函数", "knowledge_tags": ["二次函数"]}
        return dict(record)

    def image(self, vault, identity, role):
        return self.blobs[(identity, role)]


class EntryJobsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.vault = temp.name
        os.makedirs(os.path.join(self.vault, "错题"), exist_ok=True)
        self.fake = FakeZyb()
        for name in ("render_source", "render", "extract", "image"):
            patcher = mock.patch.object(jobs, name, getattr(self.fake, name))
            patcher.start()
            self.addCleanup(patcher.stop)

    def search(self, locations):
        """locations: 每个位置的候选数；0 表示该位置没有候选。"""
        identity = "search-" + uuid.uuid4().hex
        candidates, regions, source = [], [], []
        for location, count in enumerate(locations):
            indices = []
            for _ in range(count):
                index = len(candidates)
                candidates.append({"index": index, "location": location, "title": f"候选{index}"})
                source.append({"id": index})
                indices.append(index)
            regions.append({"index": location, "bounds": {"x": 10 + 100 * location, "y": 10, "width": 80, "height": 60},
                            "candidate_indices": indices})
        store.save(self.vault, identity, {"id": identity, "kind": "search", "created_at": 0, "source": source,
                                          "candidates": candidates, "regions": regions,
                                          "image": {"width": 400, "height": 200}})
        return identity

    def run_queue(self):
        self.assertTrue(entry_jobs.wait_idle(self.vault, 30))

    def test_single_question_creates_review_draft_with_crop_and_renders(self):
        search = self.search([1])
        result = entry_jobs.submit(self.vault, {"search_id": search, "items": [{"location": 0}]})
        self.assertEqual(result["created"], 1)
        self.run_queue()
        item = entry_jobs.list_items(self.vault, job_id=result["job_id"])[0]
        self.assertEqual(item["status"], "done", item)
        draft = drafts.get_draft(self.vault, item["draft_id"])
        self.assertEqual(draft["source_channel"], "entry")
        self.assertEqual(draft["status"], "review")
        self.assertEqual((draft["subject"], draft["category"]), ("数学", "函数"))
        self.assertEqual([b["kind"] for b in draft["blocks"]], ["text", "image"])
        self.assertIn("$x^2$", draft["blocks"][0]["text"])
        self.assertEqual(len(draft["source_images"]), 3)
        self.assertEqual(draft["entry"]["candidate_index"], 0)
        self.assertEqual(draft["entry"]["crop_sha"], draft["source_images"][0]["sha256"])
        self.assertEqual(draft["note"], "")

    def test_multi_selection_defaults_to_first_candidate_and_is_idempotent(self):
        search = self.search([2, 3])
        first = entry_jobs.submit(self.vault, {"search_id": search, "items": [{"location": 0}, {"location": 1}]})
        self.assertEqual([i["candidate_index"] for i in first["items"]], [0, 2])
        again = entry_jobs.submit(self.vault, {"search_id": search, "items": [{"location": 1}]})
        self.assertEqual(again["created"], 0)
        self.assertEqual(again["items"][0]["id"], first["items"][1]["id"])
        self.run_queue()
        done = [i for i in entry_jobs.list_items(self.vault) if i["status"] == "done"]
        self.assertEqual(len(done), 2)
        self.assertEqual(len(drafts.list_drafts(self.vault, source_channel="entry")), 2)

    def test_drawn_box_and_empty_location_become_crop_drafts(self):
        search = self.search([1, 0])
        with self.assertRaisesRegex(ValueError, "画出题目范围"):
            entry_jobs.submit(self.vault, {"search_id": search, "items": [{"location": None}]})
        result = entry_jobs.submit(self.vault, {"search_id": search, "items": [
            {"location": 1}, {"drawn": True, "bounds": {"x": 300, "y": 100, "width": 50, "height": 40}}]})
        self.assertEqual([i["kind"] for i in result["items"]], ["crop", "crop"])
        self.run_queue()
        for item in entry_jobs.list_items(self.vault, job_id=result["job_id"]):
            draft = drafts.get_draft(self.vault, item["draft_id"])
            self.assertEqual([b["section"] for b in draft["blocks"]], ["题目"])
            self.assertEqual(draft["note"], entry_jobs.CROP_NOTE)
            self.assertEqual(len(draft["source_images"]), 1)
        with self.assertRaisesRegex(ValueError, "超出原图"):
            entry_jobs.submit(self.vault, {"search_id": search, "items": [
                {"drawn": True, "bounds": {"x": 390, "y": 0, "width": 50, "height": 40}}]})

    def test_failure_keeps_item_and_retry_completes(self):
        search = self.search([1])
        self.fake.fail_render = 1
        result = entry_jobs.submit(self.vault, {"search_id": search, "items": [{"location": 0}]})
        self.run_queue()
        item = entry_jobs.list_items(self.vault, job_id=result["job_id"])[0]
        self.assertEqual(item["status"], "failed")
        self.assertIn("渲染失败", item["error"])
        self.assertEqual(entry_jobs.counts(self.vault), {"failed": 1})
        with self.assertRaises(entry_jobs.EntryError):
            entry_jobs.dismiss(self.vault, "eit-missing")
        entry_jobs.retry(self.vault, item["id"])
        self.run_queue()
        item = entry_jobs.list_items(self.vault, job_id=result["job_id"])[0]
        self.assertEqual((item["status"], item["attempts"]), ("done", 2))
        self.assertEqual(len(drafts.list_drafts(self.vault, source_channel="entry")), 1)

    def test_dismissed_failure_can_be_resubmitted(self):
        search = self.search([1])
        self.fake.fail_render = 1
        result = entry_jobs.submit(self.vault, {"search_id": search, "items": [{"location": 0}]})
        self.run_queue()
        entry_jobs.dismiss(self.vault, result["items"][0]["id"])
        again = entry_jobs.submit(self.vault, {"search_id": search, "items": [{"location": 0}]})
        self.assertEqual(again["created"], 1)
        self.run_queue()
        self.assertEqual(entry_jobs.list_items(self.vault, job_id=again["job_id"])[0]["status"], "done")

    def test_resume_requeues_running_items(self):
        search = self.search([1])
        with mock.patch.object(entry_jobs, "wake"):
            result = entry_jobs.submit(self.vault, {"search_id": search, "items": [{"location": 0}]})
        db = drafts.connect(self.vault)
        try:
            db.execute("UPDATE entry_items SET status='running',step='render'")
            db.commit()
        finally:
            db.close()
        self.assertEqual(entry_jobs.resume(self.vault), 1)
        self.run_queue()
        self.assertEqual(entry_jobs.list_items(self.vault, job_id=result["job_id"])[0]["status"], "done")

    def test_switch_candidate_replaces_unedited_sections_and_keeps_manual_ones(self):
        search = self.search([3])
        result = entry_jobs.submit(self.vault, {"search_id": search, "items": [{"location": 0}]})
        self.run_queue()
        draft_id = entry_jobs.list_items(self.vault, job_id=result["job_id"])[0]["draft_id"]
        draft = drafts.get_draft(self.vault, draft_id)
        self.assertEqual(entry_jobs.candidates(self.vault, draft_id)["current"], 0)
        with self.assertRaisesRegex(ValueError, "已变化"):
            entry_jobs.switch(self.vault, draft_id, draft["revision"] + 5, 1)
        question = draft["blocks"][0]
        db = drafts.connect(self.vault)
        try:
            db.execute("INSERT INTO draft_manual_edits(draft_id,target) VALUES(?,?)", (draft_id, f"block:{question['id']}"))
            db.commit()
        finally:
            db.close()
        self.fake.answer_mode = "text"
        entry_jobs.switch(self.vault, draft_id, draft["revision"], 2)
        self.run_queue()
        after = drafts.get_draft(self.vault, draft_id)
        self.assertEqual(after["revision"], draft["revision"] + 1)
        self.assertEqual(after["entry"]["candidate_index"], 2)
        self.assertEqual(after["blocks"][0]["text"], question["text"])
        self.assertEqual(after["blocks"][1]["kind"], "text")
        self.assertEqual(after["blocks"][1]["text"], "答案文字")
        item = entry_jobs.list_items(self.vault, draft_id=draft_id)[0]
        self.assertEqual(item["result"]["kept_sections"], ["题目"])
        # 来源图：原图截图 + 保留的旧题图 + 新候选的答案渲染；旧候选的答案图不再关联。
        old_answer = draft["blocks"][1]["image_sha"]
        shas = [image["sha256"] for image in after["source_images"]]
        self.assertEqual(shas[0], draft["entry"]["crop_sha"])
        self.assertIn(question["image_sha"] if question.get("image_sha") else shas[0], shas)
        self.assertNotIn(old_answer, shas)
        with self.assertRaisesRegex(ValueError, "已经在使用"):
            entry_jobs.switch(self.vault, draft_id, after["revision"], 2)

    def test_http_routes_submit_list_candidates_and_switch(self):
        handler = type("EntryHandler", (OMRSHandler,), {"vault_path": self.vault, "log_message": lambda *_: None})
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def request(method, path, data=None):
            connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            connection.request(method, path, None if data is None else json.dumps(data),
                               {"Content-Type": "application/json"})
            response = connection.getresponse()
            result = response.status, json.loads(response.read())
            connection.close()
            return result

        search = self.search([2])
        status, body = request("POST", "/api/entry/submit", {"search_id": search, "items": [{"location": 0}]})
        self.assertEqual(status, 200, body)
        self.run_queue()
        status, body = request("GET", f"/api/entry/items?job={body['job_id']}")
        self.assertEqual(status, 200)
        draft_id = body["items"][0]["draft_id"]
        status, body = request("GET", f"/api/entry/candidates?draft_id={draft_id}")
        self.assertEqual([c["index"] for c in body["candidates"]], [0, 1])
        revision = drafts.get_draft(self.vault, draft_id)["revision"]
        status, body = request("POST", "/api/entry/switch", {"draft_id": draft_id, "expected_revision": revision + 1,
                                                             "candidate_index": 1})
        self.assertEqual((status, body.get("code")), (409, "revision_conflict"))
        status, body = request("POST", "/api/entry/switch", {"draft_id": draft_id, "expected_revision": revision,
                                                             "candidate_index": 1})
        self.assertEqual(status, 200, body)
        self.run_queue()
        self.assertEqual(drafts.get_draft(self.vault, draft_id)["entry"]["candidate_index"], 1)
        status, body = request("POST", "/api/entry/retry", {"id": "eit-none"})
        self.assertEqual(status, 404)

    def test_rejects_invalid_submissions(self):
        search = self.search([1])
        with self.assertRaisesRegex(ValueError, "至少选择"):
            entry_jobs.submit(self.vault, {"search_id": search, "items": []})
        with self.assertRaisesRegex(ValueError, "候选不属于"):
            entry_jobs.submit(self.vault, {"search_id": search, "items": [{"location": 0, "candidate_index": 5}]})
        with self.assertRaises(ValueError):
            entry_jobs.submit(self.vault, {"search_id": "search-bad", "items": [{"location": 0}]})


if __name__ == "__main__":
    unittest.main()
