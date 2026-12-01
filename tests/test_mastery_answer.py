"""按作答掌握度、旧基线、版本重放与反馈回执的隔离回归。"""
from datetime import date
import json
import tempfile
import unittest
from unittest.mock import patch

from omrs.common import DEFAULT_TUNING
from omrs.config_repository import initialize
from omrs.creation import create_question
from omrs.data_repository import history_rows, mastery_rows
from omrs.feedback import process_feedback
from omrs.ledger import append_commit, connect, read_commits, verify_ledger
from omrs.memory_model import recall
from omrs.projection_runtime import invalidate
from omrs.projections import DEFAULT_MASTERY, rebuild_projection
from omrs.scheduling import (
    MASTERY_SEMANTICS, _row_to_item, compute_mastery_update,
    get_items_by_uids, is_killed_state, resolve_review_fields, transition_review,
)


class MasteryFormulaTests(unittest.TestCase):
    def test_four_answers_use_score_and_correctness(self):
        for score, correct, expected, label in (
            (8, True, 1.0, "已击杀"), (5, True, .8867, "磨合中"),
            (8, False, .576, "粗心/陷阱"), (2, False, .216, "真不会"),
        ):
            with self.subTest(score=score, correct=correct):
                result = compute_mastery_update(.72, 2.5, score, correct, 4)
                self.assertEqual((result["mastery"], result["label"]), (expected, label))

    def test_ef_and_attempt_count_do_not_scale_answer_mastery(self):
        for ef in (1.3, 2.5, 3.0):
            for attempts in (0, 1, 100):
                result = compute_mastery_update(.2, ef, 6, True, attempts)
                self.assertEqual((result["mastery"], result["ef"]), (.4, 2.5))
        self.assertEqual(compute_mastery_update(.94, 2.5, 6, True, 5)["mastery"], .95)

    def test_custom_high_score_threshold_and_finite_baselines(self):
        tuning = {**DEFAULT_TUNING, "high_score_threshold": 9}
        self.assertEqual(compute_mastery_update(.2, 2.5, 8, True, 5, tuning=tuning)["mastery"], .4667)
        for invalid in (None, "未知", float("nan"), float("inf"), -10):
            with self.subTest(invalid=invalid):
                self.assertEqual(compute_mastery_update(invalid, 2.5, 3, True, 0)["mastery"], .1)
        self.assertEqual(compute_mastery_update(10, 2.5, 8, False, 0)["mastery"], .8)

    def test_same_day_answers_accumulate_without_false_kill(self):
        question, mastery = {"current_tag": "#状态/待攻克"}, dict(DEFAULT_MASTERY)
        answers = ((8, True, 1.0), (8, False, .8), (5, True, .95), (2, False, .285))
        for index, (score, correct, expected) in enumerate(answers):
            mastery, tag, display = transition_review(question, mastery, {
                "review_date": "2026-12-01", "sub_score": score, "is_correct": correct,
            }, DEFAULT_TUNING)
            question["current_tag"] = tag
            self.assertEqual(mastery["mastery"], expected)
            self.assertEqual(display["new_mastery"], expected)
            self.assertEqual(display["mastery_semantics"], MASTERY_SEMANTICS)
            if not index:
                self.assertIsNone(display["old_mastery"])
            else:
                self.assertEqual(display["old_mastery"], answers[index - 1][2])
                self.assertEqual(display["pre_recall"], 1.0)
            self.assertEqual(is_killed_state(mastery["mastery"], tag), not index)
        self.assertEqual((mastery["kill_count"], mastery["wrong_streak"]), (1, 1))

    def test_memory_reference_sequence_is_unchanged(self):
        question, mastery = {"current_tag": "#状态/待攻克"}, dict(DEFAULT_MASTERY)
        for day, score, correct, expected in (
            ("2026-09-01", 2, False, (0.0, None, 1.0347, 7.1949)),
            ("2026-09-04", 5, True, (.1667, .7715, 3.2398, 7.6297)),
            ("2026-09-14", 8, True, (1.0, .7616, 27.4201, 7.6095)),
        ):
            mastery, tag, display = transition_review(question, mastery, {
                "review_date": day, "sub_score": score, "is_correct": correct,
            }, DEFAULT_TUNING)
            question["current_tag"] = tag
            actual = (mastery["mastery"],
                      round(display["pre_recall"], 4) if display["pre_recall"] is not None else None,
                      round(mastery["stability"], 4), round(mastery["difficulty"], 4))
            self.assertEqual(actual, expected)

    def test_reading_dates_does_not_decay_or_round_mastery(self):
        row = {"Mastery": ".3999", "Attempts": "2", "Last_Review": "2026-09-01",
               "Stability": 8, "Current_Tag": "#状态/待攻克"}
        first = _row_to_item(row, date(2026, 9, 2))
        later = _row_to_item(row, date(2026, 10, 2))
        self.assertEqual(first["mastery"], .3999)
        self.assertEqual(later["mastery"], first["mastery"])
        self.assertEqual(first["decayed_mastery"], first["mastery"])
        self.assertEqual(first["mastery_semantics"], MASTERY_SEMANTICS)
        self.assertGreater(first["recall"], later["recall"])
        self.assertEqual(resolve_review_fields(row, today=date(2026, 9, 2))["Mastery"], ".3999")

    def test_new_json_mastery_is_null_but_reviewed_zero_is_a_number(self):
        new = _row_to_item({"Mastery": "0", "Attempts": "0", "Last_Review": "", "Stability": None})
        self.assertIsNone(new["mastery"])
        self.assertIsNone(new["decayed_mastery"])
        zero = _row_to_item({"Mastery": "0", "Attempts": "1", "Last_Review": "", "Stability": .1})
        self.assertEqual(zero["mastery"], 0.0)
        self.assertEqual(zero["recall"], 0.0)


class MasteryReplayTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="omrs-mastery-answer-")
        self.addCleanup(directory.cleanup)
        self.vault = directory.name
        self.addCleanup(invalidate, self.vault)

    def legacy(self, value=.72, attempts=3, last="2026-09-01", legacy_history=True):
        append_commit(self.vault, "test", "legacy.bootstrap", "合成旧掌握度基线", {
            "questions": [{"question_id": "Q1", "uid": "旧题1", "subject": "数学",
                           "file_path": "错题/数学/旧题1.md", "current_tag": "#状态/待攻克"}],
            "mastery_rows": [{"question_id": "Q1", "Mastery": value,
                              "Attempts": str(attempts), "Interval": "8", "Last_Review": last}],
            "history_rows": [{"UID": "旧题1", "Date": "2026-09-01", "Sub_Score": "8",
                              "Is_Correct": "1"}] if legacy_history else [],
        })
        rebuild_projection(self.vault)

    def review(self, score=5, correct=True, day="2026-09-04", **context):
        with patch("omrs.feedback.business_today", return_value=date.fromisoformat(day)):
            return process_feedback(self.vault, [{"question_id": "Q1", "sub_score": score,
                                                  "is_correct": correct}], **context)[0]

    def snapshot(self):
        return mastery_rows(self.vault), history_rows(self.vault)

    def test_legacy_baseline_then_feedback_does_not_double_apply_legacy_history(self):
        self.legacy()
        self.assertEqual(float(mastery_rows(self.vault)[0]["Mastery"]), .72)
        result = self.review()
        self.assertEqual((result["old_mastery"], result["new_mastery"]), (.72, .8867))
        self.assertEqual(result["mastery_semantics"], MASTERY_SEMANTICS)
        self.assertEqual(len(history_rows(self.vault)), 2)
        expected = self.snapshot()
        for _ in range(2):
            rebuild_projection(self.vault, force=True)
            self.assertEqual(self.snapshot(), expected)
        self.assertTrue(verify_ledger(self.vault)["valid"])

    def test_legacy_baseline_invalid_values_and_missing_review_metadata(self):
        for value, expected in ((None, 0), ("未知", 0), ("nan", 0), ("inf", 0), (2, 1), (-1, 0), (.72, .72)):
            with self.subTest(value=value), tempfile.TemporaryDirectory() as vault:
                append_commit(vault, "test", "legacy.bootstrap", "合成缺字段旧快照", {
                    "questions": [{"question_id": "Q1", "uid": "旧题1"}],
                    "mastery_rows": [{"question_id": "Q1", "Mastery": value}],
                })
                rebuild_projection(vault)
                row = mastery_rows(vault)[0]
                self.assertEqual(float(row["Mastery"]), expected)
                self.assertIsNone(_row_to_item(row)["mastery"])
                invalidate(vault)

    def test_retract_restore_replace_match_full_replay_from_legacy_baseline(self):
        self.legacy()
        self.review()
        target = read_commits(self.vault)[-1]["commit_id"]
        self.review(3, True, "2026-09-14")
        original = read_commits(self.vault)
        for kind, fields, expected in (
            ("review.retract", {}, .82),
            ("review.restore", {}, .95),
            ("review.replace", {"replacement": {"sub_score": 8, "is_correct": False}}, .676),
        ):
            append_commit(self.vault, "test", kind, "合成掌握度修正", {
                "target_commit_id": target, "target_review_index": 0, **fields,
            })
            rebuild_projection(self.vault)
            incremental = self.snapshot()
            self.assertEqual(float(incremental[0][0]["Mastery"]), expected)
            rebuild_projection(self.vault, force=True)
            self.assertEqual(self.snapshot(), incremental)
            self.assertEqual(read_commits(self.vault)[:len(original)], original)
        self.assertTrue(verify_ledger(self.vault)["valid"])

    def test_v6_projection_upgrade_appends_one_audit_and_repeated_startup_is_idempotent(self):
        self.legacy()
        initialize(self.vault)
        self.review(8, True)
        self.review(2, False, "2026-09-05")
        original, expected = read_commits(self.vault), self.snapshot()
        with connect(self.vault) as db:
            db.execute("UPDATE projection_meta SET projector_version='ledger-v6'")
            db.execute("UPDATE snapshots SET projector_version='ledger-v6'")
            db.execute("UPDATE mastery_projection SET mastery=.9999")
        invalidate(self.vault)
        initialize(self.vault)
        upgraded = read_commits(self.vault)
        self.assertEqual(upgraded[:len(original)], original)
        tail = upgraded[len(original):]
        self.assertEqual([row["commit_type"] for row in tail], ["config.tuning_update"])
        self.assertEqual(tail[0]["prev_hash"], original[-1]["commit_hash"])
        self.assertEqual(tail[0]["payload"]["recalculation"]["projection_version"], "ledger-v7")
        self.assertEqual(tail[0]["payload"]["changed_keys"], [])
        self.assertEqual(self.snapshot(), expected)
        initialize(self.vault)
        for _ in range(2):
            rebuild_projection(self.vault, force=True)
            self.assertEqual(self.snapshot(), expected)
        self.assertEqual(read_commits(self.vault), upgraded)
        self.assertTrue(verify_ledger(self.vault)["valid"])

    def test_empty_v7_initialization_does_not_create_an_audit(self):
        initialize(self.vault)
        initialize(self.vault)
        self.assertEqual(read_commits(self.vault), [])
        self.assertEqual(self.snapshot(), ([], []))

    def test_legacy_instant_receipt_is_not_rewritten_on_upgrade_or_retry(self):
        question = create_question(self.vault, "数学", "旧回执", 5)
        initialize(self.vault)
        round_id, session_id = "PR-" + "12" * 16, "IMM-legacy-answer"
        payload = [{"question_id": question["question_id"], "sub_score": 8, "is_correct": True}]
        current = process_feedback(self.vault, payload, session_id, practice_round_id=round_id)[0]
        legacy = {key: value for key, value in current.items() if key != "mastery_semantics"}
        legacy.update(old_mastery=0, new_mastery=current["post_recall"])
        saved_json = json.dumps(legacy, ensure_ascii=False)
        receipt_id = "feedback:instant:" + json.dumps([round_id, question["question_id"]])
        with connect(self.vault) as db:
            db.execute("UPDATE op_results SET result_json=? WHERE op_id=?", (saved_json, receipt_id))
            db.execute("UPDATE projection_meta SET projector_version='ledger-v6'")
            db.execute("UPDATE snapshots SET projector_version='ledger-v6'")
        invalidate(self.vault)
        initialize(self.vault)
        expected_history, expected_commits = history_rows(self.vault), read_commits(self.vault)
        retried = process_feedback(self.vault, payload, session_id, practice_round_id=round_id)[0]
        self.assertEqual(retried, {**legacy, "reused": True})
        self.assertNotIn("mastery_semantics", retried)
        with connect(self.vault) as db:
            self.assertEqual(db.execute("SELECT result_json FROM op_results WHERE op_id=?", (receipt_id,)).fetchone()[0], saved_json)
        self.assertEqual(history_rows(self.vault), expected_history)
        self.assertEqual(read_commits(self.vault), expected_commits)
        self.assertEqual(float(mastery_rows(self.vault)[0]["Mastery"]), 1.0)

    def test_batch_get_items_shares_one_full_plan_and_preserves_requested_order(self):
        first = create_question(self.vault, "数学", "统一读取", 5)
        second = create_question(self.vault, "物理", "统一读取", 5)
        from omrs import planner
        with patch.object(planner, "build_plan", wraps=planner.build_plan) as build:
            result = get_items_by_uids(self.vault, [second["uid"], first["uid"]])
        self.assertEqual(build.call_count, 1)
        self.assertEqual([item["uid"] for item in result], [second["uid"], first["uid"]])
        self.assertTrue(all(item["mastery"] is None for item in result))
        self.assertTrue(all(item["mastery_semantics"] == MASTERY_SEMANTICS for item in result))


if __name__ == "__main__":
    unittest.main()
