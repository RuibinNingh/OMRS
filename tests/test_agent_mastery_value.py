"""助手／MCP 的真实掌握度、空值、基础价值与反馈预演契约。"""
from datetime import date, timedelta
import tempfile
import unittest
from unittest.mock import patch

from omrs.agent.tools import read, write
from omrs.agent.tools.common import mastery_of
from omrs.creation import create_question
from omrs.feedback import process_feedback
from omrs.ledger import read_commits
from omrs.mcp.queries import questions
from omrs.question_ops import suspend_question
from omrs.sessions import create_session_from_selection
from omrs.stats import get_stats


DAY = date(2026, 12, 5)
VALUE_FIELDS = ("value_pool", "value_rank", "value_score", "value_reason", "in_plan")


class AgentMasteryValueTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.vault = directory.name
        self.ctx = {"vault": self.vault}
        for target in ("omrs.feedback.business_today", "omrs.stats.business_today",
                       "omrs.planner_repository.business_today", "omrs.agent.tools.read.business_today",
                       "omrs.agent.tools.write.business_today"):
            clock = patch(target, return_value=DAY)
            clock.start()
            self.addCleanup(clock.stop)
        self.by_name = {}
        for name in ("新题", "答错", "磨合", "掌握", "停用"):
            self.by_name[name] = create_question(
                self.vault, "数学", name, 5, question_text=f"{name}的合成题干", answer_text="合成答案")
        for name, score, correct in (("答错", 2, False), ("磨合", 5, True),
                                     ("掌握", 8, True), ("停用", 8, True)):
            process_feedback(self.vault, [{"uid": self.by_name[name]["uid"],
                                          "sub_score": score, "is_correct": correct}])
        suspend_question(self.vault, self.by_name["停用"]["uid"])

    def uid(self, name):
        return self.by_name[name]["uid"]

    def search(self, **args):
        return read.search_questions(self.ctx, args)["result"]["items"]

    def test_mastery_helper_preserves_zero_null_and_four_decimal_precision(self):
        self.assertEqual(mastery_of({"mastery": 0, "recall": .9}), 0)
        self.assertIsNone(mastery_of({"mastery": None, "recall": .9}))
        self.assertEqual(mastery_of({"mastery": .3999, "recall": .9}), .3999)
        self.assertIsNone(mastery_of({"recall": .9}))

    def test_search_uses_closed_mastery_boundaries_and_excludes_new_values(self):
        self.assertEqual([i["uid"] for i in self.search(mastery_min=0, mastery_max=0)], [self.uid("答错")])
        self.assertEqual([i["uid"] for i in self.search(mastery_min=1, mastery_max=1)], [self.uid("掌握")])
        self.assertEqual([i["uid"] for i in self.search(mastery_min=.1667, mastery_max=.1667)], [self.uid("磨合")])
        self.assertIn(self.uid("新题"), [i["uid"] for i in self.search()])
        with self.assertRaisesRegex(ValueError, "mastery_min"):
            self.search(mastery_min=.5, mastery_max=0)

    def test_recall_filter_remains_independent_from_mastery(self):
        # 同日练后记忆预测为1，但答错题的掌握度是0。
        items = self.search(recall_min=1, recall_max=1)
        self.assertIn(self.uid("答错"), [i["uid"] for i in items])
        self.assertNotIn(self.uid("新题"), [i["uid"] for i in items])
        self.assertEqual(self.search(mastery_max=0, recall_max=0), [])
        with self.assertRaisesRegex(ValueError, "recall_min"):
            self.search(recall_min=1, recall_max=0)

    def test_mastery_sort_puts_new_first_and_retains_recall_sort(self):
        items = self.search(sort=[{"field": "mastery", "direction": "asc"}])
        self.assertEqual([i["uid"] for i in items], [self.uid(n) for n in ("新题", "答错", "磨合", "掌握")])
        self.assertEqual([i["uid"] for i in self.search(sort=[{"field": "mastery", "direction": "desc"}])][-1], self.uid("新题"))
        self.assertEqual(read.SORT_FIELDS["mastery"], "mastery")
        self.assertEqual(read.SORT_FIELDS["decayed_mastery"], "mastery")
        self.assertEqual(read.SORT_FIELDS["recall"], "recall")

    def test_value_sort_compares_pools_and_rank_instead_of_scores(self):
        rows = [
            {"uid": "提前", "value_pool": "early", "value_rank": 1, "value_score": 30},
            {"uid": "新", "value_pool": "new", "value_rank": 1, "value_score": 100},
            {"uid": "复习后", "value_pool": "review", "value_rank": 2, "value_score": 0},
            {"uid": "复习前", "value_pool": "review", "value_rank": 1, "value_score": 100},
            {"uid": "停用", "value_pool": None, "value_rank": None, "value_score": None},
        ]
        result = read._sort_hits(rows, [("value_score", "desc")])
        self.assertEqual([i["uid"] for i in result], ["复习前", "复习后", "新", "提前", "停用"])

    def test_search_detail_and_batch_share_public_snapshot_fields(self):
        create_session_from_selection(self.vault, [{"uid": self.uid("磨合"), "source": "due"}])
        snapshot = {i["uid"]: i for i in get_stats(self.vault)["items"]}
        hits = {i["uid"]: i for i in self.search()}
        with patch.object(read, "_items", wraps=read._items) as load_snapshot:
            batch = questions(self.vault, [self.uid(n) for n in ("掌握", "新题", "磨合", "答错")])
        self.assertEqual(load_snapshot.call_count, 1)
        for item in batch["items"]:
            expected = snapshot[item["uid"]]
            detail = read.get_question(self.ctx, {"uid": item["uid"]})["result"]
            for output in (item, detail, hits[item["uid"]]):
                self.assertEqual(output["mastery_semantics"], "answer-v1")
                self.assertEqual(output["mastery"], expected["mastery"])
                self.assertEqual(output["decayed_mastery"], expected["mastery"])
                for field in VALUE_FIELDS:
                    self.assertEqual(output[field], expected[field])
                self.assertNotIn("_value", output)
                self.assertNotIn("_bonus", output)
        self.assertTrue(hits[self.uid("磨合")]["in_plan"])
        self.assertIsNone(hits[self.uid("新题")]["mastery"])
        stopped = read.get_question(self.ctx, {"uid": self.uid("停用")})["result"]
        self.assertEqual(stopped["mastery"], 1)
        self.assertIsNone(stopped["value_score"])

    def test_overview_uses_answer_samples_without_new_or_suspended_questions(self):
        result = read.get_overview(self.ctx, {})["result"]
        self.assertEqual(result["mastery_sample_count"], 3)
        self.assertEqual(result["low_mastery"], 2)
        self.assertEqual(result["fresh"], 1)
        self.assertEqual(result["avg_mastery"], get_stats(self.vault)["avg_mastery"])
        weakest = {i["path"]: i for i in result["weakest"]}
        self.assertEqual(weakest["数学 / 答错"]["avg"], 0)
        self.assertEqual(weakest["数学 / 磨合"]["avg"], .167)
        self.assertNotIn("数学 / 新题", weakest)

    def test_recommendation_model_budget_keeps_markers_value_and_raw_selection(self):
        result = read.get_recommendations(self.ctx, {"count": 4})["result"]
        before = list(result["selection"])
        compact = read.recommendations_for_model(result, 20000)
        self.assertEqual(compact["selection"], before)
        self.assertEqual(result["selection"], before)
        expected = {item["uid"]: item for item in result["today"]["items"]}
        for item in compact["details"]:
            self.assertEqual(item["mastery_semantics"], "answer-v1")
            self.assertEqual(item["mastery"], expected[item["uid"]]["mastery"])
            for field in VALUE_FIELDS:
                self.assertEqual(item[field], expected[item["uid"]][field])
        for item in result["due"] + result["proficiency"]:
            self.assertEqual(item["mastery_semantics"], "answer-v1")
            self.assertTrue(all(field in item for field in VALUE_FIELDS))

    def test_preview_accumulates_same_day_mastery_without_ledger_writes(self):
        before = read_commits(self.vault)
        current = read.get_question(self.ctx, {"uid": self.uid("新题")})["result"]
        output = write.predict_feedback(self.vault, [
            {"uid": self.uid("新题"), "sub_score": 5, "is_correct": True},
            {"uid": self.uid("新题"), "sub_score": 2, "is_correct": False},
        ])
        self.assertEqual(output[0]["mastery_semantics"], "answer-v1")
        self.assertIsNone(output[0]["mastery_before"])
        self.assertEqual(output[0]["mastery_after"], .1667)
        self.assertEqual(output[1]["mastery_before"], .1667)
        self.assertEqual(output[1]["mastery_after"], .05)
        for item in output:
            for field in VALUE_FIELDS:
                self.assertEqual(item[field], current[field])
            self.assertEqual(item["value_pool"], "new")
        self.assertEqual(read_commits(self.vault), before)

    def test_new_feedback_returns_true_mastery_and_old_receipts_stay_unknown(self):
        args = {"user_statement": "新题高分答对", "items": [
            {"uid": self.uid("新题"), "sub_score": 8, "is_correct": True},
        ]}
        item = write.record_feedback(self.ctx, args)["result"]["items"][0]
        self.assertEqual(item["mastery_semantics"], "answer-v1")
        self.assertIsNone(item["mastery_before"])
        self.assertEqual(item["mastery_after"], 1)
        old = {"uid": self.uid("新题"), "status": "ok", "old_mastery": .9, "new_mastery": .95}
        with patch.object(write, "process_feedback", return_value=[old]):
            previous = write.record_feedback(self.ctx, args)["result"]["items"][0]
        self.assertIsNone(previous["mastery_semantics"])
        self.assertIsNone(previous["mastery_before"])
        self.assertIsNone(previous["mastery_after"])


if __name__ == "__main__":
    unittest.main()
