"""题目与问题的联合录入工作流。

工作流复用草稿入库、问题领域和统一审核库。草稿先保存为待审核状态，
批准后取得稳定 question_id，再创建或关联问题。审核操作编号同时作为
workflow_id，所有步骤通过领域自身的幂等回执恢复。
"""

import base64
import copy
import json

from . import ai_review, boards, drafts, problems, problem_store
from .mcp.common import RequestError, fingerprint, request_identity


TOOL = "create_question_workflow"


class WorkflowError(ValueError):
    def __init__(self, message, result=None, code="workflow_failed"):
        super().__init__(message)
        self.code = code
        self.result = result or {}


def _problem_payload(vault, value):
    if value in (None, {}):
        return None
    if not isinstance(value, dict):
        raise ValueError("problem 必须是对象")
    keys = set(value)
    if keys - {"existing_problem_id", "new_problem"}:
        raise ValueError("problem 只允许 existing_problem_id 或 new_problem")
    if "existing_problem_id" in value and "new_problem" in value:
        raise ValueError("problem 只能选择已有问题或新问题")
    if "existing_problem_id" in value:
        identity = str(value.get("existing_problem_id") or "").strip()
        if not identity:
            raise ValueError("existing_problem_id 不能为空")
        with problem_store.connect(vault) as db:
            current = problem_store.load(db, identity, "problem")
        return {"existing_problem_id": identity, "expected_revision": current["revision"]}
    fresh = value.get("new_problem")
    if not isinstance(fresh, dict) or set(fresh) - {"title", "description_md", "subject", "status"}:
        raise ValueError("new_problem 字段不正确")
    title = str(fresh.get("title") or "").strip()
    if not title:
        raise ValueError("new_problem.title 不能为空")
    description = str(fresh.get("description_md") or "").strip()
    subject = str(fresh.get("subject") or "").strip()
    status = str(fresh.get("status") or "analyzing")
    if status not in problems.STATUSES:
        raise ValueError("new_problem.status 无效")
    return {"new_problem": {"title": title, "description_md": description,
                            "subject": subject, "status": status}}


def _reflection_payload(value, cause="", cause_statement=""):
    if value in (None, {}):
        return None
    if not isinstance(value, dict) or set(value) - {"content_md", "occurred_at", "recurrence_of"}:
        raise ValueError("reflection 字段不正确")
    content = str(value.get("content_md") or cause or cause_statement or "").strip()
    if not content:
        raise ValueError("reflection.content_md 不能为空")
    return {"content_md": content, "occurred_at": str(value.get("occurred_at") or "").strip(),
            "recurrence_of": str(value.get("recurrence_of") or "").strip()}


def _asset_payload(value):
    if value in (None, {}):
        return None
    if not isinstance(value, dict) or set(value) - {"data_base64", "svg"}:
        raise ValueError("problem_asset 只能包含 data_base64 或 svg")
    if bool(value.get("data_base64")) == bool(value.get("svg")):
        raise ValueError("problem_asset 需要 data_base64 或 svg 二选一")
    from . import problem_assets
    if value.get("data_base64"):
        try:
            raw = base64.b64decode(str(value["data_base64"]), validate=True)
        except (ValueError, TypeError):
            raise ValueError("problem_asset.data_base64 不是有效 Base64") from None
    else:
        raw = str(value["svg"]).strip().encode("utf-8")
    problem_assets.inspect(raw)
    return {"data_base64": base64.b64encode(raw).decode("ascii")}


def _post_actions(vault, value):
    if value in (None, {}):
        return {}
    if not isinstance(value, dict) or set(value) - {"labels", "review", "board"}:
        raise ValueError("post_actions 字段不正确")
    labels = value.get("labels") or []
    if not isinstance(labels, list) or any(not isinstance(item, str) or not item.strip() for item in labels):
        raise ValueError("post_actions.labels 必须是非空标记名称数组")
    review = value.get("review")
    if isinstance(review, dict):
        if set(review) - {"source"} or review.get("source", "due") not in ("due", "proficiency"):
            raise ValueError("post_actions.review.source 必须为 due 或 proficiency")
        review = {"source": review.get("source", "due")}
    elif review is not None and type(review) is not bool:
        raise ValueError("post_actions.review 必须是布尔值或对象")
    board = value.get("board")
    if board is not None:
        if isinstance(board, dict) and set(board) == {"board_id"}:
            current = boards.get_board(vault, board["board_id"])
            if not current:
                raise ValueError("所选展示板不存在")
            board = {"board_id": current["id"], "name": current["name"]}
        elif isinstance(board, dict) and not set(board) - {"name", "label", "folder_id"} and str(board.get("name") or "").strip():
            board = {key: str(board.get(key) or "").strip() for key in ("name", "label", "folder_id")}
        else:
            raise ValueError("post_actions.board 需要已有 board_id 或新板 name")
    return {"labels": list(dict.fromkeys(item.strip() for item in labels)), "review": review, "board": board}


def _stable_mcp_payload(value):
    """短期签名下载地址更新时，保持同一 MCP 请求的重试身份。"""
    normalized = dict(value)
    normalized["images"] = [
        {key: item for key, item in image.items() if key != "download_url"}
        if isinstance(image, dict) else image
        for image in (value.get("images") or [])]
    return normalized


def _problem_snapshot(vault, problem):
    if not problem:
        return None
    if "existing_problem_id" in problem:
        with problem_store.connect(vault) as db:
            current = problem_store.load(db, problem["existing_problem_id"], "problem")
            question_ids = [row[0] for row in db.execute(
                "SELECT question_id FROM links WHERE problem_id=?", (current["id"],))]
        return {"id": current["id"], "revision": current["revision"],
                "title": current.get("title", ""), "question_ids": question_ids}
    return {"new": copy.deepcopy(problem["new_problem"])}


def _draft_preview(vault, draft_id):
    draft = drafts.get_draft(vault, draft_id, readonly=True)
    blocks = []
    for block in draft.get("blocks") or []:
        item = {"section": block["section"], "kind": block["kind"],
                "text": block.get("text") or "", "note": block.get("note") or ""}
        if block.get("kind") == "image":
            item["image_sha"] = block.get("image_sha")
            item["box"] = block.get("box")
        elif block.get("kind") == "svg":
            item["svg"] = block.get("svg")
        blocks.append(item)
    return {
        "draft_id": draft["id"], "revision": draft["revision"],
        "status": draft["status"], "subject": draft["subject"],
        "category": draft["category"], "difficulty": draft.get("difficulty", 5),
        "knowledge_points": draft.get("knowledge_points") or [],
        "labels": draft.get("labels") or [], "cause": draft.get("cause") or "",
        "note": draft.get("note") or "", "source_images": draft.get("source_images") or [],
        "blocks": blocks,
    }


def preview(vault, draft_id, problem, reflection=None, asset=None, post_actions=None):
    draft = _draft_preview(vault, draft_id)
    current = _problem_snapshot(vault, problem)
    problem_view = None
    if problem:
        problem_view = {"kind": "existing", "id": problem["existing_problem_id"]} if "existing_problem_id" in problem else {
            "kind": "new", **problem["new_problem"]}
    asset_view = None
    if asset:
        from .problem_assets import inspect
        raw = base64.b64decode(asset["data_base64"], validate=True)
        _, mime = inspect(raw)
        asset_view = {"src": f"data:{mime};base64," + base64.b64encode(raw).decode("ascii"),
                      "mime": mime, "bytes": len(raw)}
    return {
        "summary": "录入题目并关联问题" if problem else "录入题目",
        "draft": draft,
        "draft_id": draft_id,
        "problem": problem_view,
        "problem_snapshot": current,
        "reflection": reflection,
        "problem_asset": {"provided": True} if asset else None,
        "asset": asset_view,
        "post_actions": post_actions or {},
        "message": "题目入库后将使用正式 question_id 创建或建立问题关联。",
    }


def snapshot(vault, draft_id, draft_revision, problem, reflection=None, asset=None, post_actions=None):
    draft = drafts.get_draft(vault, draft_id, readonly=True)
    if draft["revision"] != draft_revision:
        raise ValueError("草稿版本已变化，请重新读取")
    problem_state = _problem_snapshot(vault, problem)
    if problem and "new_problem" in problem:
        problem_state = {"new": True}
    return {"draft_id": draft_id, "draft_revision": draft_revision,
            "draft_status": draft["status"], "draft_hash": ai_review.fingerprint(draft),
            "problem": problem_state,
            "problem_asset": asset, "post_actions": post_actions or {}}


def _editable_fields(problem, reflection):
    fields = ["refresh_draft"]
    if problem and "new_problem" in problem:
        fields.extend(("problem_title", "problem_description_md"))
    if reflection:
        fields.extend(("reflection_content_md", "reflection_occurred_at"))
    return fields


def _enabled_actions(payload):
    actions = payload.get("post_actions") or {}
    return {name: value for name, value in actions.items() if payload.get("include_" + name)}


def prepare_revision(vault, row, patch):
    if (row.get("result") or {}).get("applied_steps"):
        raise ai_review.ReviewError("state_conflict", "已有步骤完成，请继续执行或放弃剩余步骤", 409)
    payload = copy.deepcopy(row["payload"])
    allowed = set(row.get("editable_fields") or [])
    if not isinstance(patch, dict) or not patch or set(patch) - allowed:
        raise ai_review.ReviewError("forbidden", "包含本任务不允许修订的字段", 403)
    for key, value in patch.items():
        if key.startswith("include_"):
            if type(value) is not bool:
                raise ValueError("后续动作选项必须是布尔值")
            payload[key] = value
    if "refresh_draft" in patch:
        if patch["refresh_draft"] is not True:
            raise ValueError("请确认读取当前草稿版本")
        draft = drafts.get_draft(vault, payload["draft_id"], readonly=True)
        if draft["status"] not in ("cropping", "review"):
            raise ai_review.ReviewError("content_conflict", "草稿已入库或已丢弃", 409)
        payload["draft_revision"] = draft["revision"]
    before = {key: payload.get(key, "") for key in patch}
    problem = payload.get("problem")
    if problem and "new_problem" in problem:
        problem = copy.deepcopy(problem)
        fresh = problem["new_problem"]
        if "problem_title" in patch:
            fresh["title"] = patch["problem_title"]
            payload["problem_title"] = patch["problem_title"]
        if "problem_description_md" in patch:
            fresh["description_md"] = patch["problem_description_md"]
            payload["problem_description_md"] = patch["problem_description_md"]
        problem = _problem_payload(vault, problem)
        payload["problem"] = problem
    reflection = payload.get("reflection")
    if reflection:
        reflection = copy.deepcopy(reflection)
        if "reflection_content_md" in patch:
            reflection["content_md"] = patch["reflection_content_md"]
            payload["reflection_content_md"] = patch["reflection_content_md"]
        if "reflection_occurred_at" in patch:
            reflection["occurred_at"] = patch["reflection_occurred_at"]
            payload["reflection_occurred_at"] = patch["reflection_occurred_at"]
        reflection = _reflection_payload(reflection)
        payload["reflection"] = reflection
    preview_value = preview(vault, payload["draft_id"], problem, reflection,
                            payload.get("problem_asset"), payload.get("post_actions"))
    preview_value["changes"] = [{"field": key, "before": before[key], "after": patch[key]}
                                for key in patch if key != "refresh_draft" and not key.startswith("include_")
                                and before[key] != patch[key]]
    snap = snapshot(vault, payload["draft_id"], payload["draft_revision"], problem,
                    reflection, payload.get("problem_asset"), payload.get("post_actions"))
    compared = snap
    if patch.get("refresh_draft"):
        compared = {key: val for key, val in snap.items() if not key.startswith("draft_")}
    if any(row["snapshot"].get(key) != val for key, val in compared.items()):
        raise ai_review.ReviewError("content_conflict", "草稿或问题已变化，请重新核对", 409)
    return {"payload": payload, "preview": preview_value, "snapshot": snap}


def workflow_result(row, value=None):
    result = dict(value or row.get("result") or {})
    raw_status = result.get("status") or row.get("status")
    status = {
        "pending_confirmation": "pending_review", "approved": "applying", "applying": "applying",
        "partial": "partially_applied", "partially_applied": "partially_applied",
        "applied": "applied", "unchanged": "applied", "rejected": "rejected",
        "conflict": "conflict", "failed": "failed", "expired": "failed",
        "interrupted": "failed", "cancelled": "rejected",
    }.get(raw_status, "pending_review")
    artifacts = dict(result.get("artifacts") or {})
    payload = row.get("payload") or {}
    if payload.get("draft_id"):
        artifacts.setdefault("draft_id", payload["draft_id"])
    for name in ("question", "problem", "reflection", "asset"):
        if result.get(name):
            artifacts[name] = result[name]
    post_actions = result.get("post_actions") or {}
    for name, item in post_actions.items():
        artifacts[name] = item
    applied = list(result.get("applied_steps") or [])
    pending = list(result.get("pending_steps") or [])
    errors = list(result.get("errors") or [])
    if status == "pending_review":
        pending = ["question", *(step for step, key in (
            ("problem", "problem"), ("asset", "problem_asset"), ("reflection", "reflection")
        ) if payload.get(key)), *_enabled_actions(payload)]
        next_actions = [{"type": "review", "operation_id": row["operation_id"]}]
    elif status == "partially_applied":
        next_actions = [{"type": "resume", "workflow_id": row["operation_id"], "steps": pending}]
    elif status == "applying":
        next_actions = [{"type": "wait", "operation_id": row["operation_id"]}]
    else:
        next_actions = []
    result.update({"workflow_id": row["operation_id"], "status": status, "artifacts": artifacts,
                   "applied_steps": applied, "pending_steps": pending, "next_actions": next_actions,
                   "errors": errors})
    return result


def _problem_request_id(workflow_id, suffix):
    return f"{workflow_id}:{suffix}"


def apply(vault, row):
    payload = row["payload"]
    applied = list((row.get("result") or {}).get("applied_steps") or [])
    pending = []
    question = (row.get("result") or {}).get("question")
    problem_result = (row.get("result") or {}).get("problem")
    reflection_result = (row.get("result") or {}).get("reflection")
    asset_result = (row.get("result") or {}).get("asset")
    post_results = dict((row.get("result") or {}).get("post_actions") or {})
    actor = {**row["actor"], "kind": row["source"]}
    try:
        if question is None:
            committed = drafts.commit_draft(vault, payload["draft_id"], payload["draft_revision"], actor=row["source"])
            question = committed["result"]
            if "question" not in applied:
                applied.append("question")
        qid = question["question_id"]
        problem = payload.get("problem")
        if problem and problem_result is None:
            if "existing_problem_id" in problem:
                data = {
                    "id": problem["existing_problem_id"],
                    "expected_revision": problem["expected_revision"],
                    "question_ids": [qid],
                    "request_id": _problem_request_id(row["operation_id"], "link"),
                }
                problem_result = problems.execute(vault, "link_problem_questions", data, actor=actor)
            else:
                data = {**problem["new_problem"], "question_ids": [qid],
                        "request_id": _problem_request_id(row["operation_id"], "problem")}
                problem_result = problems.execute(vault, "create_problem", data, actor=actor)
            applied.append("problem")
        if payload.get("problem_asset") and asset_result is None:
            asset = payload["problem_asset"]
            saved = problems.execute(vault, "add_problem_asset", {
                "data_base64": asset["data_base64"],
                "request_id": _problem_request_id(row["operation_id"], "asset")}, actor=actor)
            target = problem_result["problem"]
            attachment = saved["asset"]
            description = target["description_md"]
            if attachment["markdown"] not in description:
                problems.execute(vault, "update_problem", {
                    "id": target["id"], "expected_revision": target["revision"],
                    "description_md": (description + "\n\n" + attachment["markdown"]).strip(),
                    "request_id": _problem_request_id(row["operation_id"], "asset-link")}, actor=actor)
            asset_result = saved
            applied.append("asset")
        if payload.get("reflection") and reflection_result is None:
            problem_ids = []
            if problem_result:
                problem_value = problem_result.get("problem", problem_result)
                if problem_value.get("id"):
                    problem_ids = [problem_value["id"]]
            data = {**payload["reflection"], "question_id": qid, "problem_ids": problem_ids,
                    "request_id": _problem_request_id(row["operation_id"], "reflection")}
            reflection_result = problems.execute(vault, "add_reflection_entry", data, actor=actor)
            applied.append("reflection")
        actions = _enabled_actions(payload)
        if actions.get("labels") and "labels" not in post_results:
            from .agent.tools.write import set_question_labels
            from .data_repository import resolve_question
            target = resolve_question(vault, question_id=qid)
            if not target:
                raise ValueError("题目已不可用，无法添加标记")
            post_results["labels"] = set_question_labels({"vault": vault}, {
                "uids": [target["uid"]], "add": actions["labels"], "remove": []})["result"]
            applied.append("labels")
        if actions.get("review") and "review" not in post_results:
            from .session_operations import create_mcp_session
            review = actions["review"] if isinstance(actions["review"], dict) else {}
            # 复用 Session 领域已有的 request_id 回执。这样在 Session 已提交、
            # 工作流回执尚未来得及保存时，重试会读取同一计划而不新建编号。
            post_results["review"] = create_mcp_session(
                vault, [{"question_id": question["question_id"],
                         "source": review.get("source", "due")}],
                f"workflow:{row['operation_id']}", f"{row['operation_id']}:review", lambda: None,
                source=row["source"])
            applied.append("review")
        if actions.get("board") and "board" not in post_results:
            board = actions["board"]
            identity = f"workflow:{row['operation_id']}:board"
            items = [{"question_id": qid}]
            def apply_board():
                if "board_id" in board:
                    saved = boards.add_items(vault, board["board_id"], items)
                else:
                    saved = boards.create_board(vault, board["name"], items, board["label"], board["folder_id"])
                return {"id": saved["id"], "name": saved["name"], "revision": saved["revision"]}
            post_results["board"] = boards.transaction(
                vault, apply_board, identity=identity, digest=fingerprint([board, qid]))
            applied.append("board")
        pending = []
        return workflow_result(row, {"workflow_id": row["operation_id"], "status": "applied", "question": question,
                "problem": problem_result, "reflection": reflection_result, "asset": asset_result,
                "post_actions": post_results,
                "applied_steps": applied, "pending_steps": pending,
                "errors": [], "wrote": True})
    except Exception as exc:
        if question is not None:
            pending = [step for step, enabled, done in (
                ("problem", bool(payload.get("problem")), problem_result is not None),
                ("asset", bool(payload.get("problem_asset")), asset_result is not None),
                ("reflection", bool(payload.get("reflection")), reflection_result is not None)) if enabled and not done]
            actions = _enabled_actions(payload)
            pending.extend(step for step, enabled in (
                ("labels", bool(actions.get("labels"))),
                ("review", bool(actions.get("review"))),
                ("board", bool(actions.get("board")))) if enabled)
            pending = [step for step in dict.fromkeys(pending) if step not in post_results]
        else:
            pending = ["question"]
        result = workflow_result(row, {"workflow_id": row["operation_id"], "status": "partially_applied", "question": question,
                  "problem": problem_result, "reflection": reflection_result, "asset": asset_result,
                  "post_actions": post_results,
                  "applied_steps": applied, "pending_steps": pending,
                  "errors": [{"step": pending[0] if pending else "workflow", "message": str(exc)}],
                  "wrote": bool(applied)})
        raise WorkflowError(str(exc), result=result, code=getattr(exc, "code", "workflow_failed")) from exc


def recovery_result(vault, row):
    """重启时按原生回执补记已完成步骤。"""
    payload = row["payload"]
    result = dict(row.get("result") or {})
    applied = list(result.get("applied_steps") or [])
    question = result.get("question")
    try:
        draft = drafts.get_draft(vault, payload["draft_id"], readonly=True)
    except Exception:
        return None
    if draft.get("status") == "done" and draft.get("question_id"):
        question = {"uid": draft.get("uid"), "question_id": draft.get("question_id")}
    elif row["status"] in ("applying", "failed"):
        from .draft_write import _ledger_result
        if _ledger_result(vault, payload["draft_id"]):
            question = drafts.commit_draft(vault, payload["draft_id"], payload["draft_revision"])["result"]
    if not question:
        return None
    if "question" not in applied:
        applied.append("question")

    problem = payload.get("problem")
    problem_result = result.get("problem")
    if problem and problem_result is None:
        request_id = _problem_request_id(row["operation_id"], "link" if "existing_problem_id" in problem else "problem")
        problem_result = _problem_receipt(vault, request_id)
    if problem_result and "problem" not in applied:
        applied.append("problem")

    reflection_result = result.get("reflection")
    if payload.get("reflection") and reflection_result is None:
        reflection_result = _problem_receipt(vault, _problem_request_id(row["operation_id"], "reflection"))
    if reflection_result and "reflection" not in applied:
        applied.append("reflection")

    asset_result = result.get("asset")
    if payload.get("problem_asset") and asset_result is None and problem_result:
        saved = _problem_receipt(vault, _problem_request_id(row["operation_id"], "asset"))
        if saved and (saved["asset"]["markdown"] in problem_result["problem"]["description_md"] or
                      _problem_receipt(vault, _problem_request_id(row["operation_id"], "asset-link"))):
            asset_result = saved
    if asset_result and "asset" not in applied:
        applied.append("asset")

    actions = _enabled_actions(payload)
    post_results = dict(result.get("post_actions") or {})
    pending = []
    if problem and not problem_result:
        pending.append("problem")
    if payload.get("reflection") and not reflection_result:
        pending.append("reflection")
    if payload.get("problem_asset") and not asset_result:
        pending.append("asset")
    if actions.get("labels"):
        labels_done = _labels_applied(vault, question, actions["labels"])
        if labels_done:
            post_results.setdefault("labels", {"applied": actions["labels"], "recovered": True})
            if "labels" not in applied:
                applied.append("labels")
        else:
            pending.append("labels")
    if actions.get("review"):
        review_receipt = _session_receipt(vault, row, question, actions["review"])
        if review_receipt:
            post_results.setdefault("review", review_receipt)
            if "review" not in applied:
                applied.append("review")
        else:
            pending.append("review")
    if actions.get("board"):
        board_receipt = _board_receipt(vault, row)
        if board_receipt:
            post_results.setdefault("board", board_receipt)
            if "board" not in applied:
                applied.append("board")
        else:
            pending.append("board")

    return workflow_result(row, {"workflow_id": row["operation_id"],
            "status": "partially_applied" if pending else "applied",
            "question": question, "problem": problem_result, "reflection": reflection_result,
            "asset": asset_result, "post_actions": post_results,
            "applied_steps": applied, "pending_steps": pending, "errors": [], "wrote": True})


def _problem_receipt(vault, request_id):
    with problem_store.connect(vault) as db:
        receipt = db.execute("SELECT result FROM receipts WHERE request_id=?", (request_id,)).fetchone() if db else None
    return json.loads(receipt[0]) if receipt else None


def _labels_applied(vault, question, names):
    from .content_history import read_question_file
    from .common import extract_labels, parse_yaml_frontmatter
    from .data_repository import resolve_question
    current = resolve_question(vault, question_id=question["question_id"])
    if not current:
        return False
    existing = set(extract_labels(parse_yaml_frontmatter(read_question_file(vault, current))))
    return set(names).issubset(existing)


def _session_receipt(vault, row, question, value):
    from .mcp.common import request_identity
    from .session_operations import _normalize_items, _session_view
    from .ledger import connect
    review = value if isinstance(value, dict) else {}
    items = _normalize_items([{"question_id": question["question_id"],
                               "source": review.get("source", "due")}])
    key_id = f"workflow:{row['operation_id']}"
    request_id = f"{row['operation_id']}:review"
    identity, _ = request_identity(key_id, "create_review_session", request_id, items)
    with connect(vault) as db:
        saved = db.execute("SELECT result_json FROM op_results WHERE op_id=?", ("mcp:session:" + identity,)).fetchone()
        if not saved:
            return None
        return _session_view(vault, db, json.loads(saved[0]), True)


def _board_receipt(vault, row):
    identity = f"workflow:{row['operation_id']}:board"
    receipt = boards.load_boards(vault)["mcp_receipts"].get(identity)
    return receipt.get("result") if receipt else None


def verify(vault, row):
    payload = row["payload"]
    result = row.get("result") or {}
    if result.get("question"):
        problem = payload.get("problem")
        if (problem and "existing_problem_id" in problem and not result.get("problem")
                and _problem_snapshot(vault, problem) != row["snapshot"]["problem"]):
            raise ValueError("关联的问题版本已变化，请重新核对")
        return
    current = snapshot(vault, payload["draft_id"], payload["draft_revision"], payload.get("problem"),
                       payload.get("reflection"), payload.get("problem_asset"), payload.get("post_actions"))
    if current != row["snapshot"]:
        raise ValueError("草稿或问题已变化，请重新提交组合任务")
    return current


def _public(row, web_url=""):
    value = ai_review.public(row, web_url)
    value["review_status"] = row["status"]
    value.update(workflow_result(row))
    value["draft_id"] = row["payload"].get("draft_id")
    return value


def create_agent(vault, args, ctx, web_url=""):
    from .agent.tools.drafts import create_draft_tool
    from .agent import permissions

    identity = "agent:" + ai_review.fingerprint([ctx["run_id"], ctx["tool_call_id"]])
    existing = ai_review.by_identity(vault, identity)
    if existing:
        return {**_public(existing, web_url), "reused": True,
                "pending_review": existing["status"] in ai_review.ACTIVE,
                "executed": existing["status"] in ("applied", "unchanged")}
    # 先校验整个组合请求，再建立草稿。字段错误不能遗留一份脱离工作流的待审草稿。
    problem = _problem_payload(vault, args.get("problem"))
    reflection = _reflection_payload(args.get("reflection"), args.get("cause"), args.get("cause_statement"))
    raw_asset = args.get("problem_asset")
    if isinstance(raw_asset, dict) and raw_asset.get("image"):
        from .agent.tools.problems import prepare_asset
        prepared = prepare_asset({**ctx, "vault": vault}, {**raw_asset, "request_id": "workflow"})
        asset = _asset_payload({"data_base64": prepared["data_base64"]})
    else:
        asset = _asset_payload(raw_asset)
    if asset and not problem:
        raise ValueError("问题附件需要选择关联的问题")
    post_actions = _post_actions(vault, args.get("post_actions"))
    draft_args = {key: args.get(key) for key in ("subject", "category", "difficulty", "blocks", "knowledge_points",
                                                  "images", "cause", "cause_statement", "labels") if key in args}
    draft_out = create_draft_tool({**ctx, "vault": vault}, draft_args)
    draft = drafts.get_draft(vault, draft_out["result"]["draft_id"], readonly=True)
    payload = {"draft_id": draft["id"], "draft_revision": draft["revision"], "problem": problem,
               "reflection": reflection, "problem_asset": asset, "post_actions": post_actions}
    if problem and "new_problem" in problem:
        payload["problem_title"] = problem["new_problem"]["title"]
        payload["problem_description_md"] = problem["new_problem"].get("description_md", "")
    if reflection:
        payload["reflection_content_md"] = reflection["content_md"]
        payload["reflection_occurred_at"] = reflection["occurred_at"]
    editable = _editable_fields(problem, reflection)
    editable.extend("include_" + name for name, value in post_actions.items() if value)
    payload.update({field: False for field in editable if field.startswith("include_")})
    preview_value = preview(vault, draft["id"], problem, reflection, asset, post_actions)
    snap = snapshot(vault, draft["id"], draft["revision"], problem, reflection, asset, post_actions)
    row = ai_review.create(vault, "agent", TOOL, identity, payload,
                           actor={"conversation_id": ctx["conversation_id"], "run_id": ctx["run_id"],
                                  "tool_call_id": ctx["tool_call_id"]}, preview=preview_value,
                           snapshot=snap, pending=False, editable_fields=editable)
    row = ai_review.prepare(vault, row["operation_id"], payload, preview_value, snap,
                            pending=True, editable_fields=editable,
                            permission={"mode": "manual", "channel": "chat"})
    row = permissions.transfer(vault, row, "question_workflow")
    return {**_public(row, web_url), "reused": False, "pending_review": True, "executed": False,
            "draft": draft_out["result"]}


def create_mcp(vault, key_id, request_id, draft_payload, problem, create_draft, web_url=""):
    # 请求指纹必须覆盖所有组合字段。先复制再拆出工作流专属字段，避免同一
    # request_id 改了错因、附件或后续动作却错误复用旧任务。
    stable_payload = _stable_mcp_payload(draft_payload)
    reflection = _reflection_payload(draft_payload.pop("reflection", None),
                                     draft_payload.get("cause"), draft_payload.get("cause_statement"))
    asset = _asset_payload(draft_payload.pop("problem_asset", None))
    raw_actions = draft_payload.pop("post_actions", None)
    identity, digest = request_identity(key_id, TOOL, request_id,
                                        {"draft": stable_payload,
                                         "problem": problem})
    existing = ai_review.by_identity(vault, identity)
    if existing:
        if existing["digest"] != digest:
            raise RequestError("request_conflict", "同一 request_id 的内容不同")
        return {**_public(existing, web_url), "reused": True,
                "pending_review": existing["status"] in ai_review.ACTIVE,
                "executed": existing["status"] in ("applied", "unchanged")}
    normalized_problem = _problem_payload(vault, problem)
    post_actions = _post_actions(vault, raw_actions)
    if asset and not normalized_problem:
        raise ValueError("问题附件需要选择关联的问题")
    draft = create_draft(draft_payload)
    draft_id = draft["draft_id"]
    current = drafts.get_draft(vault, draft_id, readonly=True)
    payload = {"draft_id": draft_id, "draft_revision": current["revision"], "problem": normalized_problem,
               "reflection": reflection, "problem_asset": asset, "post_actions": post_actions}
    if normalized_problem and "new_problem" in normalized_problem:
        payload["problem_title"] = normalized_problem["new_problem"]["title"]
        payload["problem_description_md"] = normalized_problem["new_problem"].get("description_md", "")
    if reflection:
        payload["reflection_content_md"] = reflection["content_md"]
        payload["reflection_occurred_at"] = reflection["occurred_at"]
    editable = _editable_fields(normalized_problem, reflection)
    editable.extend("include_" + name for name, value in post_actions.items() if value)
    payload.update({field: False for field in editable if field.startswith("include_")})
    preview_value = preview(vault, draft_id, normalized_problem, reflection, asset, post_actions)
    snap = snapshot(vault, draft_id, current["revision"], normalized_problem, reflection, asset, post_actions)
    row = ai_review.create(vault, "mcp", TOOL, identity, payload,
                           actor={"key_id": key_id, "request_id": request_id}, preview=preview_value,
                           snapshot=snap, pending=True, digest=digest,
                           editable_fields=editable)
    return {**_public(row, web_url), "reused": False, "pending_review": True, "executed": False,
            "draft": draft}
