from .common import business_today
from .data_repository import mastery_rows, history_rows, resolve_question
from .vault_lifecycle import storage
from .data_repository import storage_read

import datetime
import os
import re

from .common import extract_category, extract_images, extract_labels, extract_knowledge_tags, extract_tag, is_suspended_row, load_tuning, parse_date, parse_yaml_frontmatter, split_sections
from .ledger import connect
from .scheduling import (
    _row_to_item,
    _safe_float,
    _safe_int,
    build_fail_counts,
    build_wrong_streaks,
    compute_priority,
    days_since_review,
    is_killed_state,
    is_revive_eligible,
    resolve_review_fields,
    is_leech,
)


def _activity_summary(history, items, today):
    """按有效作答的业务日期汇总；题目样本有界，改名按稳定身份解析。"""
    by_id = {item["question_id"]: item for item in items if item.get("question_id")}
    by_uid = {item["uid"]: item for item in items}
    days = {}
    questions = {}
    identities = {}
    for offset in range(29, -1, -1):
        key = (today - datetime.timedelta(days=offset)).isoformat()
        days[key] = {"count": 0, "correct": 0, "subjects": {}, "question_count": 0, "questions": []}
        questions[key] = {}
        identities[key] = set()
    for log in reversed(history):
        date = parse_date((log.get("review_date") or log.get("Date", ""))[:10])
        key = date.isoformat() if date else ""
        if key not in days:
            continue
        item = by_id.get(log.get("Question_ID")) if log.get("Question_ID") else by_uid.get(log.get("UID"))
        if item is None:
            continue
        row = days[key]
        correct = int(_safe_int(log.get("Is_Correct"), 0) == 1)
        row["count"] += 1
        row["correct"] += correct
        subject = item["subject"] or "未分类"
        row["subjects"][subject] = row["subjects"].get(subject, 0) + 1
        identity = item.get("question_id") or item["uid"]
        identities[key].add(identity)
        if identity not in questions[key] and len(questions[key]) < 5:
            questions[key][identity] = {
                "uid": item["uid"], "question_id": item.get("question_id", ""),
                "subject": item["subject"], "category": item["category"], "count": 0, "correct": 0,
            }
        if identity in questions[key]:
            questions[key][identity]["count"] += 1
            questions[key][identity]["correct"] += correct
    for key, row in days.items():
        row["wrong"] = row["count"] - row["correct"]
        row["question_count"] = len(identities[key])
        row["questions"] = list(questions[key].values())
    return days


@storage_read
def get_stats(vault, subject=None):
    rows = mastery_rows(vault)
    all_rows = rows
    history = history_rows(vault)
    with connect(vault) as db:
        projection_rows = db.execute(
            "SELECT * FROM question_projection"
        ).fetchall()
    if subject:
        rows = [row for row in rows if row.get("Subject", "") == subject]
        scoped_uids = {row.get("UID", "") for row in rows}
        projection_rows = [row for row in projection_rows if row["uid"] in scoped_uids]
        scoped_qids = {row["question_id"] for row in projection_rows if not row["archived"]}
        # 改名后的历史以稳定身份匹配，旧记录才退回 UID。
        history = [log for log in history if (
            log["Question_ID"] in scoped_qids if log.get("Question_ID")
            else log.get("UID", "") in scoped_uids
        )]
    projected_suspended_uids = {
        row["uid"] for row in projection_rows if not row["archived"] and row["suspended"]
    }
    active_rows = [
        row for row in rows
        if not is_suspended_row(row) and row.get("UID", "") not in projected_suspended_uids
    ]
    suspended_count = len(rows) - len(active_rows)
    active_uids = {row.get("UID", "") for row in active_rows}
    uid_by_qid = {row["question_id"]: row["uid"] for row in projection_rows if not row["archived"]}
    active_qids = {
        row["question_id"] for row in projection_rows
        if not row["archived"] and not row["suspended"]
    }
    active_history = [
        log for log in history
        if (
            log.get("Question_ID") in active_qids
            if log.get("Question_ID")
            else log.get("UID", "") in active_uids
        )
    ]
    all_fail_counts = build_fail_counts(history, uid_by_qid)
    today = business_today()
    from .planner import public_item
    from .planner_repository import load_plan, mastery_metrics, review_metrics
    plan = load_plan(vault, today, rows=all_rows)
    tuning = plan.tuning
    items_by_uid = {item["uid"]: item for item in plan.items}
    items = []
    for row in rows:
        uid = row["UID"]
        projected = items_by_uid.get(uid)
        if projected is not None:
            items.append(public_item(projected))
        else:
            items.append(public_item(_row_to_item(row, today, all_fail_counts.get(uid, 0), tuning,
                                                  _safe_int(row.get("Wrong_Streak"), 0))))
    active_items = [item for item in items if not item["suspended"]]
    reviewed = [item for item in active_items if item["recall"] is not None]
    alert, forecast = review_metrics(plan, active_items)

    total = len(active_rows)
    killed = sum(is_killed_state(0, item["tag"]) for item in active_items)
    avg_recall = sum(item["recall"] for item in reviewed) / len(reviewed) if reviewed else 0
    mastery = mastery_metrics(active_items)

    subject_dist = {}
    for item in active_items:
        data = subject_dist.setdefault(item["subject"] or "未分类", {"total": 0, "killed": 0, "sum_r": 0, "reviewed": 0, "items": []})
        data["total"] += 1
        data["killed"] += is_killed_state(0, item["tag"])
        data["items"].append(item)
        if item["recall"] is not None:
            data["sum_r"] += item["recall"]
            data["reviewed"] += 1
    for data in subject_dist.values():
        recall_sum, count = data.pop("sum_r"), data.pop("reviewed")
        data["avg_recall"] = round(recall_sum / count, 3) if count else 0
        data.update(mastery_metrics(data.pop("items")))
        data["avg_m"] = data["avg_mastery"]

    diff_dist = {}
    for item in reviewed:
        difficulty = str(round(item["difficulty"]))
        diff_dist[difficulty] = diff_dist.get(difficulty, 0) + 1

    activity = _activity_summary(active_history, active_items, today)
    recent = {day: row["count"] for day, row in activity.items() if row["count"]}

    recall_histogram = {f"{i * 10}-{(i + 1) * 10}": 0 for i in range(10)}
    mastery_histogram = dict.fromkeys(recall_histogram, 0)
    for item in reviewed:
        bucket = min(9, int(item["recall"] * 10))
        recall_histogram[f"{bucket * 10}-{(bucket + 1) * 10}"] += 1
        if item["mastery"] is not None:
            bucket = min(9, int(item["mastery"] * 10))
            mastery_histogram[f"{bucket * 10}-{(bucket + 1) * 10}"] += 1

    daily_trend = {day: row["count"] for day, row in activity.items()}

    scatter_data = [
        {key: item[key] for key in ("uid", "subject", "difficulty", "recall", "mastery", "decayed_mastery")}
        for item in active_items
    ]

    return {
        "total": total,
        "suspended": suspended_count,
        "killed": killed,
        "attacking": total - killed,
        "avg_recall": round(avg_recall, 3),
        **mastery,
        "subject_dist": subject_dist,
        "difficulty_dist": diff_dist,
        "recent_activity": recent,
        "recall_histogram": recall_histogram,
        "mastery_histogram": mastery_histogram,
        "daily_trend": daily_trend,
        "daily_activity": activity,
        "forecast": forecast,
        "scatter_data": scatter_data,
        "review_alert": alert,
        "items": items,
    }


@storage_read
def get_question_content(vault, uid="", question_id=""):
    if question_id:
        projection = resolve_question(vault, uid=uid, question_id=question_id)
        if not projection:
            return {"error": "题目不存在"}
        uid = projection["uid"]
    rows = mastery_rows(vault)
    row = next((item for item in rows if item["UID"] == uid), None)
    if not row:
        return {"error": "UID not found"}
    file_path = os.path.join(vault, *row["File_Path"].replace("\\", "/").split("/"))
    if not os.path.exists(file_path):
        return {"error": "File not found"}
    with open(file_path, "r", encoding="utf-8") as file:
        content = file.read()
    sections = split_sections(content)
    meta = parse_yaml_frontmatter(content)
    question_text = sections.get("题目", "")
    with connect(vault) as db:
        projection = db.execute(
            "SELECT created_at FROM question_projection WHERE uid = ? AND archived = 0", (uid,)
        ).fetchone()
    entry_date = row.get("Entry_Date", "")
    created_at = ""
    if projection:
        created_at = projection["created_at"] or ""
    from .planner import public_item
    from .planner_repository import load_plan
    plan = load_plan(vault, rows=rows)
    current = next((item for item in plan.items if item["uid"] == uid), None)
    if current is None:
        current = _row_to_item(row, plan.today, tuning=plan.tuning)
    return {
        **public_item(current),
        "uid": uid,
        "question_id": (resolve_question(vault, uid=uid) or {}).get("question_id", ""),
        "subject": meta.get("科目", ""),
        "category": extract_category(meta),
        "difficulty": meta.get("难度", "5"),
        "question": question_text,
        "notes": sections.get("备注", ""),
        "answer": sections.get("答案", ""),
        "history": sections.get("历史", ""),
        # 正式练习记录：来自 Ledger 投影（history_log.csv），不是上面那段 Markdown 遗留文本。
        "records": get_question_records(vault, uid),
        "tag": row.get("Current_Tag") or extract_tag(meta),
        "suspended": is_suspended_row(row),
        "knowledge_tags": extract_knowledge_tags(meta),
        "labels": extract_labels(meta),
        "images": extract_images(question_text),
        "entry_date": entry_date,
        "created_at": created_at,
    }


def _split_history_date(value):
    """把 history_log.csv 的 Date（"YYYY-MM-DD" 或 "YYYY-MM-DD HH:MM"）拆成日期 + 时间两段。"""
    text = str(value or "").strip()
    match = re.match(r"(\d{4}-\d{2}-\d{2})(?:[ T](\d{2}:\d{2}))?", text)
    if not match:
        return text[:10], ""
    return match.group(1), match.group(2) or ""


@storage
def get_question_records(vault, uid):
    """返回一道题的正式练习记录（按 Ledger 提交顺序，旧到新）。

    数据源是 Ledger 的 SQL ``history_projection``；题目 Markdown 里的
    ``# 历史`` 只是早期遗留文本，反馈流程早已不再写它，所以这里不看它。
    优先按隐藏稳定身份 ``Question_ID`` 匹配（改名不断链），老行没有 Question_ID 时退回按 UID 匹配。
    """
    uid = str(uid or "").strip()
    if not uid:
        return []
    question_id = ""
    try:
        with connect(vault) as db:
            row = db.execute(
                "SELECT question_id FROM question_projection WHERE uid = ? AND archived = 0",
                (uid,),
            ).fetchone()
            if row:
                question_id = row["question_id"] or ""
    except Exception:
        question_id = ""
    records = []
    for row in history_rows(vault, question_id=question_id or None):
        row_qid = (row.get("Question_ID") or "").strip()
        row_uid = (row.get("UID") or "").strip()
        if question_id and row_qid:
            keep = row_qid == question_id
        else:
            keep = row_uid == uid
        if not keep:
            continue
        date_text, time_text = _split_history_date(row.get("Date"))
        records.append({
            "log_id": row.get("Log_ID", ""),
            "date": date_text,
            "time": time_text,
            "score": _safe_int(row.get("Sub_Score"), 0),
            "correct": str(row.get("Is_Correct", "")).strip() == "1",
            "note": row.get("Note", "") or "",
            "session_id": row.get("Session_ID", "") or "",
            "recorded_at": row.get("recorded_at", ""),
        })
    return records


@storage
def get_question_records_page(vault, uid, offset=0, limit=50):
    """单题正式历史按 SQL 分页，避免 MCP 后续页先载入全部反馈。"""
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("历史分页范围不合法")
    row = resolve_question(vault, uid=uid)
    if not row:
        return {"items": [], "total": 0, "offset": offset, "next_offset": None}
    with connect(vault) as db:
        total = db.execute("SELECT COUNT(*) FROM history_projection WHERE question_id=?", (row["question_id"],)).fetchone()[0]
        raw = db.execute("SELECT * FROM history_projection WHERE question_id=? ORDER BY rowid DESC LIMIT ? OFFSET ?",
                         (row["question_id"], limit, offset))
        items = []
        for record in raw:
            day, clock = _split_history_date(record["date"])
            items.append({"log_id": record["log_id"], "date": day, "time": clock,
                          "score": record["sub_score"], "correct": bool(record["is_correct"]),
                          "note": record["note"] or "", "session_id": record["session_id"] or "",
                          "recorded_at": record["recorded_at"] or ""})
    return {"items": items, "total": total, "offset": offset,
            "next_offset": offset + limit if offset + limit < total else None}
