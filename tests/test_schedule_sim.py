import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.schedule_sim.simulate import evaluate
from tools.schedule_sim.snapshot import load_snapshot
from tools.schedule_sim.synthetic import make_snapshot, START


class ScheduleSimulationTests(unittest.TestCase):
    def test_one_seed_two_weeks(self):
        snapshot = make_snapshot(7, "fit")
        self.assertEqual(len(snapshot.questions), 390)
        self.assertEqual(len({feedback.question_id for feedback in snapshot.feedbacks}), 235)
        self.assertLess(max(feedback.day for feedback in snapshot.feedbacks), START)
        self.assertGreaterEqual(len(snapshot.feedbacks), 680)
        rows = list(evaluate(7, 1, 14, ("fit",), ("weekend_random",), snapshot))
        self.assertEqual(len(rows), 1)
        _, _, legacy, adaptive = rows[0]
        for metrics in (legacy, adaptive):
            self.assertGreater(metrics["retained"], 0)
            self.assertGreaterEqual(metrics["new_share"], 0)
            self.assertLessEqual(metrics["new_share"], 1)


    def test_snapshot_reads_effective_feedback(self):
        events = [
            ("question.create", {"question": {"question_id": "Q1", "uid": "题1"}}),
            ("review.batch_submit", {"feedbacks": [
                {"question_id": "Q1", "review_date": "2026-11-23", "sub_score": 8, "is_correct": True},
                {"question_id": "Q1", "review_date": "2026-11-24", "sub_score": 9, "is_correct": True},
            ]}),
            ("review.replace", {"target_commit_id": "c2", "target_review_index": 0,
                                "replacement": {"sub_score": 2, "is_correct": False}}),
            ("review.retract", {"target_commit_id": "c2", "target_review_index": 1}),
        ]
        commits = [{"seq": index, "commit_id": f"c{index}", "created_at": "2026-11-25T12:00:00+08:00",
                    "commit_type": kind, "payload": payload}
                   for index, (kind, payload) in enumerate(events, 1)]
        stats = {"items": [{"question_id": "Q1", "uid": "题1", "entry_date": "2026-11-22"}],
                 "review_alert": {"plan": {"date": START.isoformat()}}}
        with TemporaryDirectory(prefix="omrs-sim-snapshot-") as directory:
            root = Path(directory)
            (root / "stats.json").write_text(json.dumps(stats), encoding="utf-8")
            (root / "commits.json").write_text(json.dumps({"commits": commits[::-1]}), encoding="utf-8")
            snapshot = load_snapshot(root)
        self.assertEqual(snapshot.start, START)
        self.assertEqual([(item.question_id, item.score, item.correct) for item in snapshot.feedbacks],
                         [("Q1", 2, False)])
