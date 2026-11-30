import datetime as dt
import unittest

from omrs.common import DEFAULT_TUNING
from omrs.planner import build_plan, plan_batch


TODAY = dt.date(2026, 11, 30)


def question(uid, *, age=10, subject="数学", reviewed=None, **fields):
    return {
        "uid": uid, "question_id": uid, "subject": subject,
        "entry_date": (TODAY - dt.timedelta(days=age)).isoformat(),
        "last_review_at": (TODAY - dt.timedelta(days=reviewed)).isoformat() if reviewed is not None else "",
        "attempts": int(reviewed is not None), "stability": 1.0 if reviewed is not None else None,
        "difficulty": 5, "wrong_streak": 0, **fields,
    }


class PlannerTest(unittest.TestCase):
    def plan(self, items, **options):
        return build_plan(items, TODAY, DEFAULT_TUNING, **options)

    def test_empty_omits_suspended_and_archived(self):
        empty = plan_batch(self.plan([question("a", suspended=True), question("b", archived=True)]))
        self.assertEqual(empty["items"], [])
        self.assertEqual(empty["plan"]["suggested_count"], 10)
        self.assertEqual(empty["plan"]["capacity"]["weekend_source"], "default")

    def test_weekend_zeros_and_active_capacity(self):
        saturday = TODAY - dt.timedelta(days=2)
        plan = self.plan([], observed_since=TODAY - dt.timedelta(days=28),
                         daily_counts={saturday: 24}, pending_uids=["a", "b"], pending_count=1)
        self.assertEqual(plan.state["capacity"]["weekend"], 3)
        self.assertEqual(plan.state["capacity"]["weekend_source"], "history")
        self.assertEqual(plan.state["suggested_count"], 9)
        self.assertEqual({warning["code"] for warning in plan.state["warnings"]}, {"welcome_back", "plans_pending"})

    def test_scope_leaves_the_population_and_controller_unchanged(self):
        plan = self.plan([question("recent", age=1), question("backlog", age=50),
                          question("pending", reviewed=70), question("physics", subject="物理", reviewed=30)],
                         pending_uids=["pending"])
        full = plan_batch(plan, 10)
        selected = plan_batch(plan, 10, eligible_uids={"recent", "pending", "physics"}, exclude_uids=["physics"])
        self.assertEqual([item["uid"] for item in selected["items"]], ["recent"])
        self.assertEqual(selected["plan"]["backlog"], full["plan"]["backlog"])
        self.assertEqual(selected["plan"]["target_recall"], full["plan"]["target_recall"])
        self.assertEqual(selected["items"][0]["reason"]["text"], "新错题 · 1 天前录入")
        self.assertEqual(plan_batch(plan, 0)["items"], [])
        self.assertTrue(all(value == 0 for value in plan_batch(plan, 0)["plan"]["composition"].values()))

    def test_new_allocation_splits_recent_and_waiting(self):
        items = [question("old-" + str(i), reviewed=40) for i in range(12)]
        items += [question("waiting-" + str(i), age=50 + i) for i in range(20)]
        items += [question("recent-" + str(i), age=i) for i in range(5)]
        batch = plan_batch(self.plan(items), 10)
        by_kind = {kind: [item["uid"] for item in batch["items"] if item["kind"] == kind]
                   for kind in ("new_fresh", "new_backlog")}
        self.assertTrue(by_kind["new_fresh"])
        self.assertTrue(by_kind["new_backlog"])
        self.assertEqual(by_kind["new_fresh"][0], "recent-0")
        self.assertEqual(by_kind["new_backlog"][0], "waiting-19")
        self.assertEqual(len(batch["items"]), 10)

    def test_subject_decay_and_id_keep_output_stable(self):
        items = [question("a", reviewed=40), question("b", reviewed=40),
                 question("c", reviewed=40, subject="物理")]
        first = plan_batch(self.plan(items), 2)
        repeated = plan_batch(self.plan(list(reversed(items))), 2)
        self.assertEqual(first, repeated)
        self.assertEqual([item["uid"] for item in first["items"]], ["a", "c"])

    def test_relearn_cap_and_fallback(self):
        items = [question(str(i), reviewed=5, last_wrong_at=TODAY - dt.timedelta(days=5)) for i in range(10)]
        items += [question("late-" + str(i), reviewed=15, stability=8) for i in range(10)]
        self.assertEqual(plan_batch(self.plan(items), 10)["plan"]["composition"]["relearn"], 3)
        only_relearn = plan_batch(self.plan(items[:10]), 10)
        self.assertEqual(only_relearn["plan"]["composition"]["relearn"], 10)

    def test_boundary_date_and_legacy_without_date(self):
        old = question("legacy", attempts=1, stability=20)
        latest = date_review = dt.date.max
        stable = question("latest", last_review_at=date_review, stability=36500)
        plan = build_plan([old, stable], latest, DEFAULT_TUNING)
        by_uid = {item["uid"]: item for item in plan.items}
        self.assertEqual(by_uid["legacy"]["recall"], 0)
        self.assertEqual(by_uid["latest"]["next_review_date"], latest.isoformat())

    def test_warnings_when_capacity_is_zero(self):
        items = [question("new", age=0)] + [question(str(i), reviewed=40) for i in range(20)]
        tuning = {**DEFAULT_TUNING, "weekday_capacity": 0, "weekend_capacity_default": 0}
        plan = build_plan(items, TODAY, tuning)
        self.assertEqual(plan.state["target_recall"], .75)
        self.assertIsNone(plan.state["backlog"]["new_days"])
        self.assertEqual({warning["code"] for warning in plan.state["warnings"]}, {"capacity_short", "intake_high"})
