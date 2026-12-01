"""记忆投影升级、有效反馈及兼容导出。"""
import csv
from datetime import date
import tempfile
import unittest
from unittest.mock import patch

from omrs.common import DEFAULT_TUNING, MASTERY_HEADERS, mastery_path, save_config
from omrs.config_repository import initialize
from omrs.creation import create_question
from omrs.data_repository import history_rows, mastery_rows
from omrs.feedback import process_feedback
from omrs.ledger import PROJECTOR_VERSION, append_commit, connect, read_commits, verify_ledger
from omrs.migration import _read_legacy_mastery
from omrs.projection_runtime import invalidate
from omrs.projections import export_legacy_csv, rebuild_projection
from omrs.scheduling import resolve_review_fields


class AdaptiveReplayTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.vault = directory.name
        self.addCleanup(invalidate, self.vault)
        self.qid = create_question(self.vault, "数学", "代数", 8)["question_id"]
        initialize(self.vault)

    def review(self, day, score=8, correct=True):
        with patch("omrs.feedback.business_today", return_value=date.fromisoformat(day)):
            return process_feedback(self.vault, [
                {"question_id": self.qid, "sub_score": score, "is_correct": correct}])[0]

    def snapshot(self):
        return mastery_rows(self.vault), history_rows(self.vault)

    def test_v5_database_upgrade_and_idempotent_full_replay(self):
        self.review("2026-09-01")
        self.review("2026-09-27")
        expected = self.snapshot()
        prefix = read_commits(self.vault)
        with connect(self.vault) as db:
            for column in ("stability", "difficulty", "lapses", "wrong_streak", "last_wrong_at"):
                db.execute("ALTER TABLE mastery_projection DROP COLUMN " + column)
            db.execute("ALTER TABLE history_projection DROP COLUMN pre_recall")
            db.execute("UPDATE projection_meta SET projector_version='ledger-v5'")
            db.execute("UPDATE snapshots SET projector_version='ledger-v5'")
        invalidate(self.vault)
        with patch("omrs.ledger._INITIALIZED", set()):
            initialize(self.vault)
        with connect(self.vault) as db:
            self.assertEqual(db.execute("SELECT projector_version FROM projection_meta").fetchone()[0], PROJECTOR_VERSION)
        self.assertEqual(self.snapshot(), expected)
        upgraded = read_commits(self.vault)
        self.assertEqual(upgraded[:len(prefix)], prefix)
        self.assertEqual([row["commit_type"] for row in upgraded[len(prefix):]], ["config.tuning_update"])
        self.assertTrue(verify_ledger(self.vault)["valid"])
        for _ in range(2):
            rebuild_projection(self.vault, force=True)
            self.assertEqual(self.snapshot(), expected)
        self.assertEqual(read_commits(self.vault), upgraded)

    def test_corrections_recompute_pre_recall_and_the_following_feedback(self):
        self.review("2026-09-01", 2, False)
        self.review("2026-09-04", 5)
        target = read_commits(self.vault)[-1]["commit_id"]
        self.review("2026-09-14")
        baseline = self.snapshot()
        self.assertEqual([round(row["Pre_Recall"], 4) if row["Pre_Recall"] is not None else None
                          for row in baseline[1]], [None, .7715, .7616])
        key = {"target_commit_id": target, "target_review_index": 0}
        for name, extra in (("review.retract", {}),
                            ("review.restore", {}),
                            ("review.replace", {"replacement": {"sub_score": 2, "is_correct": False}})):
            with self.subTest(name=name):
                append_commit(self.vault, "test", name, "合成修正", {**key, **extra})
                rebuild_projection(self.vault)
                expected = self.snapshot()
                rebuild_projection(self.vault, force=True)
                self.assertEqual(self.snapshot(), expected)
                if name == "review.restore":
                    self.assertEqual(expected, baseline)
                else:
                    self.assertNotEqual(expected[1][-1]["Pre_Recall"], baseline[1][-1]["Pre_Recall"])

    def test_memory_weights_replay_and_return_to_defaults(self):
        self.review("2026-09-01")
        self.review("2026-09-27")
        expected = self.snapshot()
        weights = list(DEFAULT_TUNING["memory_weights"])
        weights[2] = 30
        save_config(self.vault, {"tuning": {"memory_weights": weights}})
        self.assertNotEqual(self.snapshot(), expected)
        save_config(self.vault, {"tuning": {}})
        self.assertEqual(self.snapshot(), expected)

    def test_legacy_snapshots_preserve_missing_dates_and_clamp_interval(self):
        for previous_interval, last_review, expected in (("9999", "2026-09-01", 365), ("无效", "", 1)):
            with self.subTest(previous_interval=previous_interval), tempfile.TemporaryDirectory() as vault:
                append_commit(vault, "test", "legacy.bootstrap", "合成旧快照", {
                    "questions": [{"question_id": "Q1", "uid": "合成题1", "current_tag": "#状态/已击杀"}],
                    "mastery_rows": [{"question_id": "Q1", "Interval": previous_interval, "Last_Review": last_review}],
                })
                rebuild_projection(vault)
                row = mastery_rows(vault)[0]
                self.assertEqual((row["Stability"], row["Difficulty"], row["Last_Review"]), (expected, 5, last_review))
                fields = resolve_review_fields(row, today=date(2026, 9, 15))
                self.assertEqual(fields["Recall"] == 0, not last_review)
                self.assertEqual(bool(fields["Due_Date"]), bool(last_review))

    def test_csv_keeps_old_difficulty_and_appends_memory_fields(self):
        self.review("2026-09-01", 8)
        export_legacy_csv(self.vault)
        with open(mastery_path(self.vault), encoding="utf-8-sig", newline="") as file:
            head, row = csv.reader(file)
        self.assertEqual(head, MASTERY_HEADERS + ["Stability", "Difficulty", "Lapses", "Wrong_Streak", "Last_Wrong"])
        self.assertEqual(row[head.index("Difficulty")], "8")
        self.assertAlmostEqual(float(row[-4]), 5.2824, places=4)
        self.assertEqual(set(_read_legacy_mastery(self.vault)[0]), set(MASTERY_HEADERS))
        self.assertEqual(_read_legacy_mastery(self.vault)[0]["Difficulty"], "8")
