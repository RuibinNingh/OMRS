"""题目与问题联合录入工作流的领域回归。"""

import tempfile
import unittest
from unittest.mock import patch

from omrs import ai_review, drafts, problems, question_workflow


class QuestionWorkflowTests(unittest.TestCase):
    def _agent_args(self, problem=None):
        value = {
            "subject": "数学", "category": "函数",
            "blocks": [{"section": "题目", "kind": "text", "text": "求 x+1=2"},
                       {"section": "答案", "kind": "text", "text": "x=1"}],
        }
        if problem is not None:
            value["problem"] = problem
        return value

    def test_ai_rejection_precedes_draft_and_existing_workflow_can_resume(self):
        ctx = {"conversation_id": "conv", "run_id": "run", "tool_call_id": "call"}
        with tempfile.TemporaryDirectory() as vault:
            def create_draft(data):
                return {"draft_id": drafts.create_draft(vault, data)["id"]}

            for title, description, error in (
                ("一" * 17, "", "标题共 17 字"), ("单行", "。"*121, "说明共 121 字"),
                ("漏查\n端点", "两行标题", "只能写一行"), ("", "", "标题不能为空")
            ):
                problem = {"new_problem": {"title": title, "description_md": description}}
                with self.assertRaisesRegex(ValueError, error):
                    question_workflow.create_agent(vault, self._agent_args(problem), ctx)
                with self.assertRaisesRegex(ValueError, error):
                    question_workflow.create_mcp(vault, "test-key", "draft", self._agent_args(), problem, create_draft)
            self.assertFalse(drafts.list_drafts(vault))
            self.assertEqual(ai_review.counts(vault)["pending"], 0)
            valid = {"new_problem": {"title": "界" * 16, "description_md": "文" * 120}}
            first = question_workflow.create_agent(vault, self._agent_args(valid), ctx)
            self.assertTrue(question_workflow.create_agent(vault, self._agent_args(valid), ctx)["reused"])
            manual = {"problem_title": "人" * 40, "problem_description_md": "文" * 300}
            revised = ai_review.update(vault, first["operation_id"], 1, manual)
            self.assertEqual(revised["payload"]["problem"]["new_problem"]["title"], manual["problem_title"])
            old = {"new_problem": {"title": "旧" * 48, "description_md": "文" * 250}}
            with patch("omrs.problem_writing.prepare", side_effect=lambda vault, tool, data: data):
                pending = question_workflow.create_mcp(vault, "test-key", "draft", self._agent_args(), old, create_draft)
            replay = question_workflow.create_mcp(vault, "test-key", "draft", self._agent_args(), old, create_draft)
            self.assertEqual(replay["draft_id"], pending["draft_id"])
            self.assertEqual(len(drafts.list_drafts(vault)), 2)
            row = ai_review.set_state(vault, pending["operation_id"], "applying")
            drafts.commit_draft(vault, row["payload"]["draft_id"], row["payload"]["draft_revision"])
            ai_review.initialize(vault)
            partial = ai_review.get(vault, pending["operation_id"])
            final = ai_review.decide(vault, pending["operation_id"], partial["revision"], "approve")
            self.assertEqual(final["status"], "applied")
            self.assertEqual(final["result"]["problem"]["problem"]["title"], old["new_problem"]["title"])

    def test_new_question_and_problem_are_applied_once(self):
        with tempfile.TemporaryDirectory() as vault:
            row = question_workflow.create_agent(
                vault, self._agent_args({"new_problem": {"title": "移项错误"}}),
                {"conversation_id": "conv", "run_id": "run", "tool_call_id": "call"})
            review = ai_review.get(vault, row["operation_id"])
            ai_review.set_state(vault, review["operation_id"], "approved")
            review = ai_review.set_state(vault, review["operation_id"], "applying")
            result = question_workflow.apply(vault, review)
            self.assertEqual(result["status"], "applied")
            self.assertEqual(result["workflow_id"], row["workflow_id"])
            self.assertEqual(result["pending_steps"], [])
            self.assertEqual(result["next_actions"], [])
            self.assertIn("question", result["artifacts"])
            self.assertEqual(result["applied_steps"], ["question", "problem"])
            self.assertEqual(problems.search(vault)["items"][0]["question_count"], 1)
            self.assertEqual(len(problems.search(vault)["items"]), 1)
            again = question_workflow.apply(vault, {**review, "result": result})
            self.assertEqual(again["status"], "applied")
            self.assertEqual(len(problems.search(vault)["items"]), 1)

    def test_mcp_approval_recovers_interrupted_new_problem_and_can_continue(self):
        with tempfile.TemporaryDirectory() as vault:
            request = self._agent_args()
            def create_draft(data):
                return {"draft_id": drafts.create_draft(vault, data)["id"]}
            workflow = question_workflow.create_mcp(vault, "test-key", "restart", request,
                {"new_problem": {"title": "重启续办"}}, create_draft)
            operation_id = workflow["workflow_id"]
            row = ai_review.set_state(vault, operation_id, "applying")
            drafts.commit_draft(vault, row["payload"]["draft_id"], row["payload"]["draft_revision"])
            ai_review.initialize(vault)
            partial = ai_review.get(vault, operation_id)
            self.assertEqual(partial["status"], "pending_confirmation")
            self.assertEqual(partial["result"]["status"], "partially_applied")
            self.assertEqual(partial["result"]["pending_steps"], ["problem"])
            final = ai_review.decide(vault, operation_id, partial["revision"], "approve")
            self.assertEqual(final["status"], "applied")
            self.assertEqual(final["result"]["question"], partial["result"]["question"])
            self.assertEqual(problems.search(vault)["items"][0]["question_count"], 1)

    def test_existing_problem_is_linked_after_question_commit(self):
        with tempfile.TemporaryDirectory() as vault:
            created = problems.execute(vault, "create_problem", {
                "title": "已有问题", "request_id": "seed-problem", "subject": "数学"},
                actor={"kind": "web"})
            problem_id = created["problem"]["id"]
            row = question_workflow.create_agent(
                vault, self._agent_args({"existing_problem_id": problem_id}),
                {"conversation_id": "conv", "run_id": "run", "tool_call_id": "call"})
            review = ai_review.get(vault, row["operation_id"])
            result = question_workflow.apply(vault, review)
            question_id = result["question"]["question_id"]
            detail = problems.get(vault, problem_id)
            self.assertEqual(detail["questions"][0]["question_id"], question_id)

    def test_problem_failure_leaves_partial_workflow_that_can_resume(self):
        with tempfile.TemporaryDirectory() as vault:
            row = question_workflow.create_agent(
                vault, self._agent_args({"new_problem": {"title": "暂时失败"}}),
                {"conversation_id": "conv", "run_id": "run", "tool_call_id": "call"})
            review = ai_review.get(vault, row["operation_id"])
            ai_review.set_state(vault, review["operation_id"], "approved")
            review = ai_review.set_state(vault, review["operation_id"], "applying")
            with patch("omrs.question_workflow.problems.execute", side_effect=ValueError("暂时失败")):
                with self.assertRaises(question_workflow.WorkflowError) as caught:
                    question_workflow.apply(vault, review)
            self.assertEqual(caught.exception.result["status"], "partially_applied")
            self.assertEqual(caught.exception.result["next_actions"][0]["type"], "resume")
            self.assertEqual(caught.exception.result["applied_steps"], ["question"])
            ai_review.set_state(vault, review["operation_id"], "pending_confirmation", result=caught.exception.result)
            resumed = ai_review.get(vault, review["operation_id"])
            question_workflow.verify(vault, resumed)
            ai_review.set_state(vault, resumed["operation_id"], "approved")
            resumed = ai_review.set_state(vault, resumed["operation_id"], "applying")
            result = question_workflow.apply(vault, resumed)
            self.assertEqual(result["status"], "applied")
            self.assertEqual(len(problems.search(vault)["items"]), 1)

    def test_reflection_and_labels_are_part_of_same_workflow(self):
        with tempfile.TemporaryDirectory() as vault:
            from omrs import labels
            labels.save_label(vault, name="代数")
            row = question_workflow.create_agent(
                vault, {**self._agent_args({"new_problem": {"title": "错因问题"}}),
                        "reflection": {"content_md": "移项时漏写负号", "occurred_at": "2026-12-20"},
                        "post_actions": {"labels": ["代数"]}},
                {"conversation_id": "conv", "run_id": "run", "tool_call_id": "call"})
            review = ai_review.get(vault, row["operation_id"])
            self.assertFalse(question_workflow._enabled_actions(review["payload"]))
            review = ai_review.update(vault, review["operation_id"], review["revision"], {"include_labels": True})
            ai_review.set_state(vault, review["operation_id"], "approved")
            review = ai_review.set_state(vault, review["operation_id"], "applying")
            result = question_workflow.apply(vault, review)
            self.assertEqual(result["status"], "applied")
            self.assertIn("reflection", result["applied_steps"])
            self.assertIn("labels", result["applied_steps"])

    def test_reflection_can_reuse_draft_cause_without_repeating_text(self):
        value = question_workflow._reflection_payload(
            {"occurred_at": "2026-12-20"}, "移项时漏改负号", "我移项时漏改了负号。")
        self.assertEqual(value, {"content_md": "移项时漏改负号", "occurred_at": "2026-12-20",
                                "recurrence_of": ""})

    def test_mcp_retry_identity_ignores_rotating_download_url(self):
        original = {"subject": "数学", "images": [{"file_id": "file-1",
                    "download_url": "https://example.test/old-signature", "mime_type": "image/png"}]}
        refreshed = {"subject": "数学", "images": [{"file_id": "file-1",
                     "download_url": "https://example.test/new-signature", "mime_type": "image/png"}]}
        self.assertEqual(question_workflow._stable_mcp_payload(original),
                         question_workflow._stable_mcp_payload(refreshed))
        self.assertEqual(original["images"][0]["download_url"], "https://example.test/old-signature")

    def test_review_revision_updates_problem_and_reflection_in_one_preview(self):
        with tempfile.TemporaryDirectory() as vault:
            row = question_workflow.create_agent(
                vault, {**self._agent_args({"new_problem": {"title": "原问题"}}),
                        "reflection": {"content_md": "原错因"}},
                {"conversation_id": "conv", "run_id": "run", "tool_call_id": "call"})
            operation = ai_review.get(vault, row["operation_id"])
            self.assertEqual(set(operation["editable_fields"]), {
                "refresh_draft", "problem_title", "problem_description_md", "reflection_content_md", "reflection_occurred_at"})
            prepared = question_workflow.prepare_revision(vault, operation, {
                "problem_title": "修订问题", "reflection_content_md": "修订错因"})
            self.assertEqual(prepared["payload"]["problem"]["new_problem"]["title"], "修订问题")
            self.assertEqual(prepared["payload"]["reflection"]["content_md"], "修订错因")
            self.assertEqual(prepared["snapshot"], operation["snapshot"])
            self.assertEqual([change["field"] for change in prepared["preview"]["changes"]],
                             ["problem_title", "reflection_content_md"])
            draft = drafts.get_draft(vault, row["draft_id"])
            drafts.update_draft(vault, draft["id"], draft["revision"], {"note": "手工校对"}, draft["blocks"])
            refreshed = ai_review.update(vault, row["operation_id"], 1, {"refresh_draft": True})
            self.assertEqual(refreshed["revision"], 2)
            self.assertEqual(refreshed["preview"]["draft"]["note"], "手工校对")
            question_workflow.verify(vault, refreshed)

    def test_legacy_board_action_skips_without_writing_board(self):
        from pathlib import Path
        with tempfile.TemporaryDirectory() as vault:
            row = question_workflow.create_agent(
                vault, {**self._agent_args(), "post_actions": {"review": True}},
                {"conversation_id": "conv", "run_id": "run", "tool_call_id": "legacy"})
            review = ai_review.get(vault, row["operation_id"])
            payload = review["payload"]
            payload["post_actions"]["board"] = {"name": "旧版整理"}
            payload.update(include_board=True, include_review=True)
            board_file = Path(vault, "错题", ".omrs", "boards.json")
            original = b'{"boards":[],"mcp_receipts":{}}'
            board_file.write_bytes(original)
            result = question_workflow.apply(vault, review)
            self.assertEqual(result["status"], "applied")
            self.assertEqual(result["post_actions"]["board"], {"status": "skipped", "reason": "feature_archived"})
            self.assertIn("review", result["applied_steps"])
            self.assertEqual(board_file.read_bytes(), original)
            recovered = question_workflow.recovery_result(vault, {**review, "result": {}})
            self.assertEqual(recovered["status"], "applied")
            self.assertEqual(recovered["post_actions"]["board"], result["post_actions"]["board"])

    def test_post_action_receipts_are_reused_after_workflow_result_loss(self):
        with tempfile.TemporaryDirectory() as vault:
            from omrs import labels, sessions
            labels.save_label(vault, name="待复习")
            row = question_workflow.create_agent(
                vault, {**self._agent_args({"new_problem": {"title": "待复习问题"}}),
                        "reflection": {"content_md": "符号迁移时出错"},
                        "post_actions": {"labels": ["待复习"], "review": True}},
                {"conversation_id": "conv", "run_id": "run", "tool_call_id": "call"})
            review = ai_review.get(vault, row["operation_id"])
            review = ai_review.update(vault, review["operation_id"], review["revision"],
                                      {"include_labels": True, "include_review": True})
            question = drafts.commit_draft(vault, review["payload"]["draft_id"],
                                           review["payload"]["draft_revision"], actor="agent")["result"]
            partial = {**review, "result": {"question": question, "applied_steps": ["question"]}}
            first = question_workflow.apply(vault, partial)
            self.assertEqual(first["status"], "applied")
            self.assertEqual(len(sessions.list_sessions(vault)), 1)
            recovered = question_workflow.recovery_result(vault, {**review, "result": {}})
            self.assertEqual(recovered["status"], "applied")
            self.assertEqual(set(recovered["applied_steps"]),
                             {"question", "problem", "reflection", "labels", "review"})
            self.assertEqual(recovered["pending_steps"], [])
            # 模拟工作流结果尚未写回时再次执行，领域回执应复用原 Session。
            second = question_workflow.apply(vault, partial)
            self.assertEqual(second["status"], "applied")
            self.assertEqual(len(sessions.list_sessions(vault)), 1)


if __name__ == "__main__":
    unittest.main()
