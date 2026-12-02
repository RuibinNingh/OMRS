"""仪表盘真实活动：业务日、稳定身份、有界样本与历史修正。"""
import datetime
import tempfile
import unittest
from unittest.mock import patch

from omrs.analytics import get_analytics
from omrs.creation import create_question
from omrs.feedback import process_feedback
from omrs.ledger import append_commit, read_commits
from omrs.projections import rebuild_projection
from omrs.question_ops import move_question, suspend_question, delete_question
from omrs.stats import get_stats


class DashboardStatsTests(unittest.TestCase):
    TODAY = datetime.date(2026, 12, 2)

    def setUp(self):
        self.work = tempfile.TemporaryDirectory(prefix="omrs-dashboard-stats-")
        self.addCleanup(self.work.cleanup)
        self.vault = self.work.name
        self.clock = patch("omrs.stats.business_today", return_value=self.TODAY)
        self.clock.start()
        self.addCleanup(self.clock.stop)

    def question(self, subject="数学", category="函数"):
        return create_question(self.vault, subject, category, 5, question_text="求函数的单调区间")

    def feedback(self, question, offset=0, correct=True):
        date = self.TODAY + datetime.timedelta(days=offset)
        with patch("omrs.feedback.business_today", return_value=date):
            result = process_feedback(self.vault, [{"question_id": question["question_id"],
                                                   "sub_score": 7 if correct else 2, "is_correct": correct}])
        self.assertEqual(result[0]["status"], "ok")
        return next(row for row in reversed(read_commits(self.vault)) if row["commit_type"] == "review.batch_submit")

    def test_activity_uses_review_day_with_exact_30_day_boundaries(self):
        question = self.question()
        self.feedback(question, -30)
        self.feedback(question, -29, False)
        self.feedback(question, 0)
        self.feedback(question, 1)
        stats = get_stats(self.vault)
        self.assertEqual(stats["recent_activity"], {"2026-11-03": 1, "2026-12-02": 1})
        self.assertEqual(len(stats["daily_activity"]), 30)
        self.assertEqual(sum(stats["daily_trend"].values()), 2)
        self.assertEqual(stats["daily_activity"]["2026-11-03"]["wrong"], 1)
        self.assertEqual(stats["daily_activity"]["2026-12-02"]["correct"], 1)
        self.assertEqual(stats["daily_activity"]["2026-11-04"]["questions"], [])

    def test_samples_follow_stable_identity_and_current_subject_without_disabled_questions(self):
        question, stopped, archived = self.question(), self.question(), self.question()
        for row in (question, stopped, archived):
            self.feedback(row)
        moved = move_question(self.vault, question["uid"], "物理", "力学")
        suspend_question(self.vault, stopped["uid"])
        delete_question(self.vault, archived["uid"])
        row = get_stats(self.vault)["daily_activity"][self.TODAY.isoformat()]
        self.assertEqual((row["count"], row["question_count"]), (1, 1))
        self.assertEqual(row["subjects"], {"物理": 1})
        self.assertEqual(row["questions"][0]["question_id"], question["question_id"])
        self.assertEqual(row["questions"][0]["uid"], moved["uid"])
        scoped = get_stats(self.vault, subject="数学")
        self.assertEqual(sum(scoped["daily_trend"].values()), 0)

    def test_activity_reflects_replacement_retraction_and_restoration(self):
        question = self.question()
        commit = self.feedback(question, correct=False)
        target = {"target_commit_id": commit["commit_id"], "target_review_index": 0}
        for kind, extra, expected in (
            ("review.replace", {"replacement": {"sub_score": 8, "is_correct": True, "note": "修正"}}, (1, 1)),
            ("review.retract", {}, (0, 0)),
            ("review.restore", {}, (1, 1)),
        ):
            append_commit(self.vault, "api", kind, "仪表盘修正验收", {**target, **extra})
            rebuild_projection(self.vault)
            row = get_stats(self.vault)["daily_activity"][self.TODAY.isoformat()]
            self.assertEqual((row["count"], row["correct"]), expected)
            self.assertEqual(row["question_count"], int(expected[0] > 0))

    def test_samples_are_bounded_but_summary_counts_every_review(self):
        questions = [self.question() for _ in range(7)]
        for question in questions:
            self.feedback(question)
        self.feedback(questions[-1], correct=False)
        row = get_stats(self.vault)["daily_activity"][self.TODAY.isoformat()]
        self.assertEqual((row["count"], row["correct"], row["wrong"], row["question_count"]), (8, 7, 1, 7))
        self.assertEqual(len(row["questions"]), 5)
        self.assertEqual(row["questions"][0]["question_id"], questions[-1]["question_id"])
        self.assertEqual((row["questions"][0]["count"], row["questions"][0]["correct"]), (2, 1))

    def test_forecast_matches_analytics_and_reading_adds_no_commits(self):
        self.feedback(self.question(), -5)
        before = read_commits(self.vault)
        stats = get_stats(self.vault)
        with patch("omrs.analytics.business_today", return_value=self.TODAY):
            analytics = get_analytics(self.vault)
        self.assertEqual(stats["forecast"], analytics["forecast"])
        self.assertEqual(len(stats["forecast"]["days"]), 14)
        self.assertEqual(read_commits(self.vault), before)


if __name__ == "__main__":
    unittest.main()
