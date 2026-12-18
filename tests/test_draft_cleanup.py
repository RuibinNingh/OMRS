"""P3 草稿安全清理的领域测试。"""
import datetime
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from omrs import drafts
from omrs.agent.store import AgentStore
from omrs.common import omrs_data_dir
from tests.test_drafts import data_url, make_png

WHOLE = {"x": 0, "y": 0, "w": 1, "h": 1}


class DraftCleanupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.vault = self.temp.name
        self.conv = "train-conv"
        self.png = make_png(10, 8)
        self.image = drafts.add_image(self.vault, data_url(self.png), self.conv, "run")

    def create(self, category="函数", section="题目", text=False):
        block = {"section": section, "kind": "text", "text": "题目文字"} if text else {
            "section": section, "kind": "image", "image_sha": self.image["sha256"]}
        blocks = [block] if section == "题目" else [
            {"section": "题目", "kind": "text", "text": "题干"}, block]
        return drafts.create_draft(self.vault, {
            "subject": "数学", "category": category, "source_images": [self.image["sha256"]],
            "blocks": blocks}, {"conversation_id": self.conv})

    def test_cleanup_only_expired_discarded_and_preserves_live_chat(self):
        store = AgentStore(self.vault)
        store.create_conversation(self.conv, "保留原对话")
        store.add_message(self.conv, "run", {"role": "user", "content": "图", "_images": ["IMG-1"]})
        d = self.create()
        drafts.discard_draft(self.vault, d["id"], d["revision"])
        db = drafts.connect(self.vault)
        try:
            old = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=9)).isoformat(timespec="seconds")
            db.execute("UPDATE drafts SET updated_at=? WHERE id=?", (old, d["id"]))
            db.commit()
        finally:
            db.close()
        result = drafts.cleanup(self.vault)
        self.assertEqual(result["cleaned"]["drafts"], 1)
        self.assertTrue(os.path.isfile(drafts.image_path(self.vault, self.image["sha256"])))
        self.assertEqual(drafts.get_draft(self.vault, d["id"])["source_images"], [])
        self.assertEqual(drafts.cleanup(self.vault)["cleaned"]["drafts"], 0)
        self.assertGreaterEqual(result["retained"]["images"], 1)
        # 删除会话后，下一次清理才可删除不再使用的原图。
        store.delete_conversation(self.conv)
        self.assertEqual(drafts.cleanup(self.vault)["cleaned"]["images"], 1)
        with self.assertRaises(ValueError):
            drafts.image_path(self.vault, self.image["sha256"])

    def test_cleanup_retries_file_removal_after_database_reference_release(self):
        store = AgentStore(self.vault)
        store.create_conversation(self.conv, "文件删除重试")
        d = self.create()
        d = drafts.discard_draft(self.vault, d["id"], d["revision"])
        db = drafts.connect(self.vault)
        try:
            old = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=9)).isoformat(timespec="seconds")
            db.execute("UPDATE drafts SET updated_at=? WHERE id=?", (old, d["id"]))
            db.commit()
        finally:
            db.close()
        store.delete_conversation(self.conv)
        with mock.patch("omrs.draft_cleanup.os.remove", side_effect=OSError("模拟删除失败")):
            with self.assertRaises(OSError):
                drafts.cleanup(self.vault)
        self.assertEqual(drafts.cleanup(self.vault)["cleaned"]["images"], 1)

    def test_unattached_recent_image_is_not_cleanup_candidate(self):
        other = drafts.add_image(self.vault, data_url(make_png(5, 5)), self.conv, "run")
        self.assertEqual(drafts.cleanup(self.vault)["cleaned"]["images"], 0)
        self.assertTrue(os.path.isfile(drafts.image_path(self.vault, other["sha256"])))


if __name__ == "__main__":
    unittest.main()
