"""全量基础价值、掌握度统计与各读取入口的一致性。"""

from datetime import date, timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from omrs.analytics import build_review_markdown, get_analytics
from omrs.common import DEFAULT_TUNING
from omrs.ledger import append_commit
from omrs.planner import build_plan, plan_batch, public_item
from omrs.planner_repository import candidates, load_plan, mastery_metrics
from omrs.projection_runtime import invalidate
from omrs.projections import rebuild_projection
from omrs.scheduling import generate_recommendations, get_items_by_uids
from omrs.sessions import create_session_from_selection
from omrs.stats import get_question_content, get_stats


TODAY = date(2026, 12, 5)
VALUE_FIELDS = ("value_pool", "value_rank", "value_score", "value_reason", "in_plan")


def question(uid, *, reviewed=3, stability=30, mastery=0, subject="数学", **fields):
    return {
        "uid": uid, "question_id": uid, "subject": subject, "category": "合成题",
        "entry_date": (TODAY - timedelta(days=100)).isoformat(),
        "attempts": int(reviewed is not None), "difficulty": 5, "wrong_streak": 0,
        "stability": stability if reviewed is not None else None,
        "last_review_at": (TODAY - timedelta(days=reviewed)).isoformat() if reviewed is not None else "",
        "mastery": mastery, **fields,
    }


class ValueReadModelTests(unittest.TestCase):
    def test_three_pools_scores_and_mastery_are_independent_of_memory(self):
        inputs = [question("new", reviewed=None), question("weak", mastery=.3999),
                  question("high", mastery=1), question("due", reviewed=40, stability=1, mastery=.8)]
        plan = build_plan(inputs, TODAY, DEFAULT_TUNING, pending_uids=["weak"])
        by_uid = {item["uid"]: item for item in plan.items}
        self.assertEqual(by_uid["new"]["value_pool"], "new")
        self.assertEqual(by_uid["due"]["value_pool"], "review")
        self.assertEqual(by_uid["weak"]["value_pool"], "early")
        self.assertEqual(by_uid["weak"]["mastery"], .3999)
        self.assertIsNone(by_uid["new"]["mastery"])
        self.assertIsNone(by_uid["new"]["decayed_mastery"])
        self.assertTrue(by_uid["weak"]["in_plan"])
        for pool in ("new", "review", "early"):
            rows = sorted((item for item in plan.items if item["value_pool"] == pool),
                          key=lambda item: item["value_rank"])
            scale = 30 if pool == "early" else 100
            self.assertEqual([item["value_rank"] for item in rows], list(range(1, len(rows) + 1)))
            self.assertEqual([item["value_score"] for item in rows],
                             [round(scale * (1 - index / len(rows))) for index in range(len(rows))])
        next_day = build_plan(inputs, TODAY + timedelta(days=2), DEFAULT_TUNING)
        self.assertEqual([item["mastery"] for item in plan.items], [item["mastery"] for item in next_day.items])
        self.assertNotEqual(by_uid["weak"]["recall"], next(item["recall"] for item in next_day.items if item["uid"] == "weak"))

    def test_zero_score_and_zero_suggestion_are_not_missing_values(self):
        inputs = [question(f"early-{index:02}") for index in range(80)]
        tuning = {**DEFAULT_TUNING, "weekday_capacity": 0, "weekend_capacity_default": 0}
        plan = build_plan(inputs, TODAY, tuning)
        self.assertEqual(plan.state["suggested_count"], 0)
        self.assertEqual(plan_batch(plan)["items"], [])
        scores = [item["value_score"] for item in plan.items]
        self.assertIn(0, scores)
        self.assertTrue(all(0 <= score <= 30 for score in scores))

    def test_empty_population_and_inactive_public_item(self):
        plan = build_plan([question("off", suspended=True), question("archive", archived=True)], TODAY, DEFAULT_TUNING)
        self.assertEqual(plan.items, [])
        item = public_item({"uid": "off", "mastery": .8, "_value": 9, "_bonus": 1})
        self.assertEqual(tuple(item[key] for key in VALUE_FIELDS), (None, None, None, "", False))
        self.assertEqual(item["mastery"], .8)
        self.assertNotIn("_value", item)
        self.assertNotIn("_bonus", item)

    def test_mastery_bounds_zero_null_and_reversed_ranges(self):
        plan = build_plan([question("zero"), question("boundary", mastery=.4),
                           question("high", mastery=1), question("new", reviewed=None)], TODAY, DEFAULT_TUNING)

        def matched(filters):
            return {item["uid"] for item in candidates(plan, None, None, None, None, "any", filters)}

        self.assertEqual(matched({}), {"zero", "boundary", "high", "new"})
        self.assertEqual(matched({"mastery_min": None, "mastery_max": None}), matched({}))
        self.assertEqual(matched({"mastery_min": 0, "mastery_max": 0}), {"zero"})
        self.assertEqual(matched({"mastery_min": 1, "mastery_max": 1}), {"high"})
        self.assertEqual(matched({"mastery_max": .4}), {"zero", "boundary"})
        self.assertEqual(matched({"recall_max": 0}), {"new"})
        with self.assertRaisesRegex(ValueError, "筛选范围"):
            matched({"mastery_min": .8, "mastery_max": .4})
        self.assertEqual(mastery_metrics(plan.items)["low_mastery"], 1)


class MasteryStatisticsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.vault = directory.name
        self.addCleanup(invalidate, self.vault)
        questions, rows = [], []
        for uid, subject, value, reviewed, suspended in (
            ("zero", "数学", 0, True, False), ("high", "数学", 1, True, False),
            ("new", "数学", 0, False, False), ("off", "数学", .2, True, True),
            ("boundary", "物理", .4, True, False), ("small", "物理", .3999, True, False),
        ):
            rel = f"错题/{subject}/合成题/{uid}.md"
            path = Path(self.vault, rel)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"---\n科目: {subject}\n分类: 合成题\n难度: 5\n---\n\n# 题目\n合成题 {uid}\n\n# 答案\n合成答案\n")
            questions.append({"question_id": uid, "uid": uid, "subject": subject, "category": "合成题",
                              "file_path": rel, "difficulty": 5, "suspended": suspended,
                              "current_tag": "#状态/待攻克", "metadata": {"录入日期": "2026-09-01"}})
            if reviewed:
                rows.append({"question_id": uid, "Mastery": str(value), "Attempts": "2", "Interval": "30",
                             "Last_Review": (TODAY - timedelta(days=3)).isoformat()})
        append_commit(self.vault, "test", "legacy.bootstrap", "合成掌握度读取", {"questions": questions, "mastery_rows": rows})
        rebuild_projection(self.vault)
        for module in ("omrs.stats", "omrs.analytics", "omrs.planner_repository", "omrs.scheduling"):
            patcher = patch(module + ".business_today", return_value=TODAY)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_stats_scope_uses_reviewed_denominator_and_independent_memory(self):
        stats = get_stats(self.vault, subject="数学")
        self.assertEqual(stats["avg_mastery"], .5)
        self.assertEqual(stats["mastery_sample_count"], 2)
        self.assertEqual(stats["new_pending"], 1)
        self.assertEqual(stats["low_mastery"], 1)
        self.assertEqual(stats["suspended"], 1)
        self.assertEqual(sum(stats["mastery_histogram"].values()), 2)
        self.assertGreater(stats["avg_recall"], .9)
        self.assertEqual(stats["subject_dist"]["数学"]["avg_m"], .5)
        self.assertEqual(stats["subject_dist"]["数学"]["mastery_sample_count"], 2)
        self.assertEqual(stats["review_alert"]["low_mastery_not_due"], 1)

    def test_analytics_scope_and_buckets_match_statistics(self):
        analysis = get_analytics(self.vault, subject="数学")
        self.assertEqual(analysis["overview"]["avg_mastery"], .5)
        self.assertEqual(analysis["overview"]["avg_decayed_mastery"], .5)
        self.assertEqual(analysis["overview"]["mastery_sample_count"], 2)
        self.assertEqual(analysis["overview"]["low_mastery"], 1)
        self.assertEqual(sum(analysis["distributions"]["mastery_histogram"].values()), 2)
        self.assertEqual(analysis["distributions"]["mastery_histogram"], analysis["distributions"]["decayed_histogram"])
        self.assertEqual(analysis["subjects"][0]["mastery_sample_count"], 2)
        self.assertEqual(analysis["categories"][0]["avg_mastery"], .5)
        self.assertEqual(analysis["categories"][0]["new_pending"], 1)
        self.assertEqual(get_stats(self.vault, subject="物理")["low_mastery"], 1)

    def test_empty_scope_and_only_new_questions_have_no_mastery_sample(self):
        empty_stats = get_stats(self.vault, subject="不存在")
        self.assertIsNone(empty_stats["avg_mastery"])
        self.assertEqual(empty_stats["mastery_sample_count"], 0)
        self.assertEqual(sum(empty_stats["mastery_histogram"].values()), 0)
        empty = get_analytics(self.vault, category="不存在")
        self.assertIsNone(empty["overview"]["avg_mastery"])
        self.assertEqual(empty["overview"]["mastery_sample_count"], 0)
        self.assertEqual(mastery_metrics([question("new", reviewed=None)]),
                         {"avg_mastery": None, "mastery_sample_count": 0, "low_mastery": 0, "new_pending": 1})

    def test_details_batch_and_filtered_recommendations_share_global_values(self):
        create_session_from_selection(self.vault, [{"uid": "zero", "source": "due"}])
        full = {item["uid"]: item for item in get_stats(self.vault)["items"]}
        self.assertTrue(full["zero"]["in_plan"])
        scoped = get_stats(self.vault, subject="物理")
        detail = get_question_content(self.vault, "small")
        batch = get_items_by_uids(self.vault, ["small", "high"])
        rec = generate_recommendations(self.vault, count=5, due_count=1000, prof_count=1000, subject="物理")
        all_reads = [*scoped["items"], detail, *batch, *rec["today"]["items"], *rec["due"], *rec["proficiency"]]
        for item in all_reads:
            with self.subTest(uid=item["uid"]):
                self.assertEqual(tuple(item[key] for key in VALUE_FIELDS), tuple(full[item["uid"]][key] for key in VALUE_FIELDS))
                self.assertEqual(item["mastery"], full[item["uid"]]["mastery"])
                self.assertEqual(item["mastery_semantics"], "answer-v1")
        off = full["off"]
        self.assertEqual(off["mastery"], .2)
        self.assertEqual(tuple(off[key] for key in VALUE_FIELDS), (None, None, None, "", False))
        self.assertIsNone(full["new"]["mastery"])

    def test_report_uses_mastery_and_secondary_memory_prediction(self):
        report, _ = build_review_markdown(self.vault)
        text = report.decode()
        self.assertIn("平均掌握度", text)
        self.assertIn("记忆预测", text)
        self.assertNotIn("回忆", text)
        self.assertIn("\"mastery_sample_count\"", text)


if __name__ == "__main__":
    unittest.main()
