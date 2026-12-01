"""固定双层调度的选题集合，复核修订后的按池价值契约。"""

from datetime import date, timedelta
import tempfile
import unittest

from omrs.ledger import append_commit, verify_ledger
from omrs.common import DEFAULT_TUNING
from omrs.planner import _rank_old, build_plan, plan_batch, sort_new
from omrs.planner_repository import load_plan
from omrs.projection_runtime import invalidate
from omrs.projections import rebuild_projection
from omrs.sessions import create_session_from_selection


TODAY = date(2026, 12, 5)

# 在 v2.17.0 的未修改选题实现上取得，期望值不由待测算法生成。
EXPECTED_UIDS = {
    5: "backlog-12 fresh-00 old-14 old-15 old-16",
    10: """backlog-11 backlog-12 fresh-00 fresh-01
           old-14 old-15 old-16 old-17 old-18 old-19""",
    11: """backlog-12 fresh-00 fresh-01
           old-14 old-15 old-16 old-17 old-18 old-19 old-20 old-21""",
    20: """backlog-10 backlog-11 backlog-12 fresh-00 fresh-01 fresh-02
           old-14 old-15 old-16 old-17 old-18 old-19 old-20
           old-21 old-22 old-23 old-24 old-25 old-26 old-27""",
    30: """backlog-06 backlog-07 backlog-08 backlog-09 backlog-10 backlog-11 backlog-12
           fresh-00 fresh-01 fresh-02 fresh-03 fresh-04 fresh-05 fresh-06
           old-14 old-15 old-16 old-17 old-18 old-19 old-20 old-21
           old-22 old-23 old-24 old-25 old-26 old-27 old-28 old-29""",
}


def make_vault(vault):
    """只在临时目录构造旧题、新题、三科、顽固题和活动计划。"""
    questions, mastery = [], []

    def question(uid, subject, age):
        questions.append({
            "question_id": uid, "uid": uid, "subject": subject, "category": "合成题",
            "file_path": f"错题/{subject}/合成题/{uid}.md", "difficulty": 5,
            "current_tag": "#状态/待攻克",
            "metadata": {"录入日期": (TODAY - timedelta(days=age)).isoformat()},
        })

    for index in range(30):
        uid = f"old-{index:02}"
        question(uid, ("数学", "物理", "化学")[index % 3], 100)
        mastery.append({
            "question_id": uid, "Attempts": "1", "Interval": "1",
            "Last_Review": (TODAY - timedelta(days=40)).isoformat(),
        })
    for index in range(7):
        question(f"fresh-{index:02}", "数学", index)
    for index in range(13):
        question(f"backlog-{index:02}", "物理", 40 + index)
    append_commit(vault, "test", "legacy.bootstrap", "合成选题基线", {
        "questions": questions, "mastery_rows": mastery,
    })
    for ago in (5, 4, 3):
        append_commit(vault, "test", "review.batch_submit", "合成连续答错", {"feedbacks": [{
            "question_id": "old-29", "uid": "old-29", "sub_score": 2, "is_correct": False,
            "review_date": (TODAY - timedelta(days=ago)).isoformat(),
        }]})
    rebuild_projection(vault)
    create_session_from_selection(vault, [
        {"uid": f"old-{index:02}", "source": "due"} for index in range(14)
    ])


class MasteryValueBaselineTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.vault = directory.name
        self.addCleanup(invalidate, self.vault)
        make_vault(self.vault)
        self.plan = load_plan(self.vault, today=TODAY)

    def test_fixture_covers_the_selection_constraints(self):
        self.assertEqual(self.plan.state["suggested_count"], 11)
        self.assertEqual(self.plan.state["pending_in_plans"], 14)
        self.assertAlmostEqual(self.plan.state["new_share"], 9 / 29)
        self.assertEqual({item["subject"] for item in self.plan.items}, {"数学", "物理", "化学"})
        self.assertEqual(sum(item["recall"] is None for item in self.plan.items), 20)
        self.assertEqual(sum(item["recall"] is not None and item["recall"] < self.plan.state["target_recall"]
                             for item in self.plan.items), 30)
        self.assertEqual([item["uid"] for item in self.plan.items if item["is_leech"]], ["old-29"])
        self.assertTrue(verify_ledger(self.vault)["valid"])

    def test_v217_uid_sets_for_requested_and_suggested_counts(self):
        for count in (5, 10, 20, 30, self.plan.state["suggested_count"]):
            with self.subTest(count=count):
                items = plan_batch(self.plan, count)["items"]
                actual = {item["uid"] for item in items}
                self.assertEqual(actual, set(EXPECTED_UIDS[count].split()))
                self.assertEqual(len(items), count)
                self.assertTrue(actual.isdisjoint(self.plan.pending_uids))

    def test_full_population_values_do_not_change_with_the_batch_scope(self):
        # 基础池包含活动计划占用题；选题范围不重算基础顺位。
        new = sort_new([item for item in self.plan.items if item["recall"] is None], self.plan)
        review = [item for item in self.plan.items if item["recall"] is not None
                  and item["recall"] < self.plan.state["target_recall"]]
        ordered, _ = _rank_old(review, len(review), len(review), self.plan)
        self.assertEqual([item["value_rank"] for item in new], list(range(1, len(new) + 1)))
        self.assertEqual([item["value_rank"] for item, _ in ordered], list(range(1, len(review) + 1)))
        self.assertTrue(all(item["in_plan"] == (item["uid"] in self.plan.pending_uids)
                            for item in self.plan.items))
        before = {item["uid"]: (item["value_pool"], item["value_rank"], item["value_score"], item["value_reason"])
                  for item in self.plan.items}
        for count in (5, 10, 20, 30, self.plan.state["suggested_count"]):
            with self.subTest(count=count):
                selected = plan_batch(self.plan, count, eligible_uids={"old-20", "fresh-01", "backlog-11"},
                                      exclude_uids={"fresh-01"})["items"]
                for item in selected:
                    self.assertEqual((item["value_pool"], item["value_rank"], item["value_score"], item["value_reason"]),
                                     before[item["uid"]])
        repeated = load_plan(self.vault, today=TODAY)
        self.assertEqual(before, {item["uid"]: (item["value_pool"], item["value_rank"], item["value_score"], item["value_reason"])
                                  for item in repeated.items})


def relearn_decay_plan():
    """无并列、无活动计划，最近答错日期均不晚于上次复习日期。"""
    rows = []
    for uid, subject, stability, ago, relearn in (
        ("A1", "数学", .14, 7, True), ("A2", "数学", .15, 7, True),
        ("A3", "数学", .16, 7, True), ("A4", "数学", .17, 7, True),
        ("A5", "数学", .75, 30, False), ("B1", "物理", 2.7, 30, False),
        ("B2", "物理", 2.71, 30, False), ("C1", "化学", 2.8, 30, False),
    ):
        last = (TODAY - timedelta(days=ago)).isoformat()
        rows.append({
            "uid": uid, "question_id": uid, "subject": subject, "difficulty": 5,
            "entry_date": (TODAY - timedelta(days=100)).isoformat(), "attempts": 1,
            "stability": stability, "last_review_at": last,
            "last_wrong_at": last if relearn else "", "wrong_streak": int(relearn),
        })
    return build_plan(rows, TODAY, DEFAULT_TUNING)


class PoolOrderBoundaryTests(unittest.TestCase):
    def test_relearn_cap_changes_subject_decay_without_any_tie(self):
        plan = relearn_decay_plan()
        actual = plan_batch(plan, 5)["items"]
        selected, skipped = _rank_old(plan.items, 5, 2, plan)
        ordered, _ = _rank_old(plan.items, len(plan.items), len(plan.items), plan)
        self.assertEqual({item["uid"] for item in actual}, {"A1", "A2", "A5", "B1", "C1"})
        self.assertEqual([item["uid"] for item, _ in selected], ["A1", "A2", "A5", "B1", "C1"])
        self.assertEqual([item["uid"] for item, _ in skipped], ["A3", "A4"])
        self.assertEqual([item["uid"] for item, _ in ordered],
                         ["A1", "A2", "A3", "B1", "C1", "A4", "B2", "A5"])
        seen = {item["uid"] for item, _ in selected + skipped}
        prefix = {item["uid"] for item, _ in ordered[:len(seen)]}
        # 基础顺位与受约束批次独立；这种差异不再被当作失败。
        self.assertEqual(prefix - seen, {"B2"})
        self.assertEqual(seen - prefix, {"A5"})
        self.assertEqual([item["uid"] for item in sorted(plan.items, key=lambda item: item["value_rank"])],
                         ["A1", "A2", "A3", "B1", "C1", "A4", "B2", "A5"])
        self.assertTrue(all("重练名额已满" not in item["value_reason"] for item in plan.items))
        possible_scores = sorted(item["_value"] * plan.tuning["subject_decay"] ** count
                                 for item in plan.items for count in range(len(plan.items)))
        self.assertGreater(min(b - a for a, b in zip(possible_scores, possible_scores[1:])), 1e-9)


if __name__ == "__main__":
    unittest.main()
