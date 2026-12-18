"""ai-entry-auto B：助手草稿工具的 box／svg 块、block_ops 五种操作与来源增减、discard_draft。"""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from omrs import drafts  # noqa: E402
from omrs.agent.store import AgentStore  # noqa: E402
from omrs.agent.tools import build_registry, groups  # noqa: E402
from omrs.agent.tools import drafts as tools  # noqa: E402
from tests.test_drafts import data_url, make_png  # noqa: E402
from tests.test_question_svg import diagram  # noqa: E402

TEXT = [{"section": "题目", "kind": "text", "text": "如图，求物块受力"},
        {"section": "答案", "kind": "text", "text": "F=mg"}]


class DraftOpsTest(unittest.TestCase):
    def setUp(self):
        self.vault = tempfile.mkdtemp(prefix="omrs-dops-")
        os.makedirs(os.path.join(self.vault, "错题"))
        self.store = AgentStore(self.vault)
        self.conv = self.store.create_conversation("conv_ops", "测试")["id"]
        self.ctx = {"vault": self.vault, "conversation_id": self.conv, "run_id": "run_o", "tool_call_id": "c1"}

    def tearDown(self):
        shutil.rmtree(self.vault, ignore_errors=True)

    def img(self, n=1):
        return drafts.add_image(self.vault, data_url(make_png(4 + n, 4)), self.conv, "run_o")["ref"]

    def create(self, blocks=TEXT, images=()):
        out = tools.create_draft_tool(self.ctx, {"subject": "物理", "category": "受力", "images": list(images),
                                                 "blocks": blocks})
        return drafts.get_draft(self.vault, out["result"]["draft_id"])

    def ops(self, draft, ops, **extra):
        return tools.update_draft_tool(self.ctx, {"draft_id": draft["id"], "expected_revision": draft["revision"],
                                                  "block_ops": ops, **extra})

    def test_create_with_box_and_svg_blocks(self):
        ref = self.img()
        draft = self.create([TEXT[0], {"section": "题目", "kind": "image", "image": ref,
                                       "box": {"x": 0.1, "y": 0.2, "w": 0.5, "h": 0.4}},
                             {"section": "题目", "kind": "svg", "svg": diagram().decode(), "note": "受力图"},
                             TEXT[1]], [ref])
        self.assertEqual(draft["status"], "review")  # 有框的图片块不需要再框选
        image = draft["blocks"][1]
        self.assertEqual((image["box"], image["box_origin"]), ({"x": 0.1, "y": 0.2, "w": 0.5, "h": 0.4}, "ai"))
        self.assertEqual(draft["blocks"][2]["kind"], "svg")
        self.assertEqual(draft["blocks"][2]["svg"]["title"], "受力示意图")
        out = tools.get_draft_tool(self.ctx, {"draft_id": draft["id"]})["result"]
        self.assertNotIn("src", out["blocks"][2]["svg"])
        with self.assertRaisesRegex(ValueError, "SVG"):
            self.create([TEXT[0], {"section": "题目", "kind": "svg", "svg": diagram(extra="<script/>").decode()}])
        with self.assertRaisesRegex(ValueError, "box"):
            self.create([TEXT[0], {"section": "题目", "kind": "image", "image": ref,
                                   "box": {"x": 0.8, "y": 0, "w": 0.5, "h": 0.5}}], [ref])

    def test_insert_delete_move_in_one_revision(self):
        draft = self.create()
        q, a = (b["id"] for b in draft["blocks"])
        out = self.ops(draft, [{"op": "insert", "section": "题目", "kind": "text", "text": "已知 m=1kg"},
                               {"op": "insert", "before": a, "kind": "svg", "svg": diagram().decode()},
                               {"op": "move", "block_id": q, "section": "题目"},
                               {"op": "delete", "block_id": a},
                               {"op": "insert", "section": "答案", "kind": "text", "text": "F=10N"}])
        self.assertTrue(out["wrote"])
        after = drafts.get_draft(self.vault, draft["id"])
        self.assertEqual(after["revision"], draft["revision"] + 1)
        self.assertEqual([(b["section"], b["kind"], b.get("text")) for b in after["blocks"]],
                         [("题目", "text", "已知 m=1kg"), ("题目", "text", "如图，求物块受力"),
                          ("答案", "svg", None), ("答案", "text", "F=10N")])  # before 继承定位块所在节
        self.assertEqual([b["ord"] for b in after["blocks"]], [0, 1, 2, 3])
        with self.assertRaisesRegex(ValueError, "至少要有一个题目块"):
            self.ops(after, [{"op": "delete", "block_id": b["id"]} for b in after["blocks"] if b["section"] == "题目"])
        self.assertEqual(drafts.get_draft(self.vault, draft["id"])["revision"], after["revision"])

    def test_set_box_and_replace_kind_and_sources(self):
        ref, other = self.img(1), self.img(2)
        draft = self.create([TEXT[0], {"section": "答案", "kind": "image", "image": ref}], [ref])
        self.assertEqual(draft["status"], "cropping")
        image = draft["blocks"][1]["id"]
        self.ops(draft, [{"op": "set_box", "block_id": image, "box": {"x": 0, "y": 0.5, "w": 1, "h": 0.5}},
                         {"op": "add_source", "image": other}])
        draft = drafts.get_draft(self.vault, draft["id"])
        self.assertEqual(draft["status"], "review")
        self.assertEqual(draft["blocks"][1]["box_origin"], "ai")
        self.assertEqual([s["ref"] for s in draft["source_images"]], [ref, other])
        with self.assertRaisesRegex(ValueError, "引用这张来源图"):
            self.ops(draft, [{"op": "remove_source", "image": ref}])
        self.ops(draft, [{"op": "replace_kind", "block_id": image, "kind": "text", "text": "受力分析见图"},
                         {"op": "remove_source", "image": ref}])
        draft = drafts.get_draft(self.vault, draft["id"])
        self.assertEqual((draft["blocks"][1]["id"], draft["blocks"][1]["kind"], draft["blocks"][1]["text"]),
                         (image, "text", "受力分析见图"))
        self.assertEqual([s["ref"] for s in draft["source_images"]], [other])
        with self.assertRaisesRegex(ValueError, "只有图片块"):
            self.ops(draft, [{"op": "set_box", "block_id": image, "box": {"x": 0, "y": 0, "w": 1, "h": 1}}])

    def test_manual_targets_return_suggestions_and_write_nothing(self):
        ref = self.img()
        draft = self.create([TEXT[0], {"section": "答案", "kind": "image", "image": ref}], [ref])
        blocks = [{k: b[k] for k in ("id", "section", "kind", "text", "image_sha", "note")} for b in draft["blocks"]]
        blocks[0]["text"] = "用户改过的题干"
        blocks[1]["box"], blocks[1]["box_origin"] = {"x": 0, "y": 0, "w": 1, "h": 1}, "manual"
        draft = drafts.update_draft(self.vault, draft["id"], draft["revision"], {}, blocks)
        q, image = (b["id"] for b in draft["blocks"])
        out = self.ops(draft, [{"op": "delete", "block_id": q},
                               {"op": "set_box", "block_id": image, "box": {"x": 0, "y": 0, "w": 0.5, "h": 0.5}},
                               {"op": "insert", "section": "题目", "kind": "text", "text": "新题干"}],
                       fields={"category": "牛顿定律"})
        self.assertFalse(out["wrote"])
        self.assertEqual({s["target"] for s in out["result"]["suggestions"]}, {f"block:{q}", f"box:{image}"})
        after = drafts.get_draft(self.vault, draft["id"])
        self.assertEqual((after["revision"], after["category"], len(after["blocks"])), (draft["revision"], "受力", 2))

    def test_ops_reject_bad_targets(self):
        draft = self.create()
        for ops, pattern in (([{"op": "delete", "block_id": "blk_nope"}], "块不存在"),
                             ([{"op": "insert", "kind": "text", "text": "x"}], "section 或 after"),
                             ([{"op": "move", "block_id": draft["blocks"][0]["id"], "after": draft["blocks"][0]["id"]}], "自身"),
                             ([{"op": "add_source", "image": "IMG-9"}], "IMG-9")):
            with self.assertRaisesRegex(ValueError, pattern):
                self.ops(draft, ops)
        self.assertEqual(drafts.get_draft(self.vault, draft["id"])["revision"], draft["revision"])

    def test_ai_explanation_and_answer_svg_rules(self):
        rules = "".join(groups.RULES["录题"])
        for needle in ("【AI 解析】", "含 AI 生成解析，请核对", "viewBox", "白底 rect", "8.5pt"):
            self.assertIn(needle, rules)
        draft = self.create([TEXT[0],
                             {"section": "答案", "kind": "text", "text": "F=mg\n【AI 解析】物块静止，支持力与重力平衡。",
                              "note": "含 AI 生成解析，请核对"},
                             {"section": "答案", "kind": "svg", "svg": diagram().decode(), "note": "受力图"}])
        self.assertEqual([(b["section"], b["kind"]) for b in draft["blocks"]],
                         [("题目", "text"), ("答案", "text"), ("答案", "svg")])
        self.assertEqual(draft["blocks"][1]["note"], "含 AI 生成解析，请核对")
        self.assertIn("【AI 解析】", draft["blocks"][1]["text"])

    def test_discard_draft(self):
        draft = self.create()
        with self.assertRaises(drafts.DraftError):
            tools.discard_draft_tool(self.ctx, {"draft_id": draft["id"], "expected_revision": draft["revision"] + 1})
        other = {**self.ctx, "conversation_id": self.store.create_conversation("conv_b", "别的")["id"]}
        with self.assertRaisesRegex(ValueError, "本对话"):
            tools.discard_draft_tool(other, {"draft_id": draft["id"], "expected_revision": draft["revision"]})
        out = tools.discard_draft_tool(self.ctx, {"draft_id": draft["id"], "expected_revision": draft["revision"]})
        self.assertEqual((out["result"]["status"], out["wrote"]), ("discarded", True))
        with self.assertRaisesRegex(ValueError, "不能再丢弃"):
            tools.discard_draft_tool(self.ctx, {"draft_id": draft["id"], "expected_revision": draft["revision"] + 1})
        self.assertEqual(build_registry().levels()["discard_draft"], "rev")


if __name__ == "__main__":
    unittest.main()
