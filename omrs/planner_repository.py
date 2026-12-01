"""从同一份 SQL 投影读取推荐所需的题目、反馈与活动计划。"""

from datetime import date
import json
import math

from . import planner
from .common import business_today, load_tuning, parse_date
from .data_repository import mastery_rows, session_rows
from .labels import label_priority_map
from .ledger import connect
from .scheduling import _normalize_uid_list, _row_to_item, _safe_int
from .sessions import _entries, _submitted_by_session, _submitted_rows


def _session_capacity(vault, db, items):
    active = [session for session in session_rows(vault, db, closeout=True) if session["Status"] == "active"]
    if not active:
        return set(), 0
    questions = {
        item["question_id"]: {**item, "archived": False} for item in items
    }
    occupied, pending = set(), 0
    for session in active:
        submitted = _submitted_by_session(_submitted_rows(db, session["Session_ID"])).get(session["Session_ID"], {})
        skipped = session.get("_closeout", {}).get("skipped", {})
        for entry in _entries(vault, session, questions, submitted):
            if entry["availability"] == "active":
                occupied.add(entry["uid"])
                pending += not entry["feedback_submitted"] and entry["entry_id"] not in skipped
    return occupied, pending


def load_plan(vault, today=None, *, db=None, rows=None, tuning=None):
    """读取一次控制器快照，可复用调用方已打开的投影事务。"""
    today = today or business_today()
    if db is None:
        with connect(vault) as db:
            db.execute("BEGIN")
            return load_plan(vault, today, db=db, rows=rows, tuning=tuning)
    if tuning is None:
        from .config_repository import normalized_tuning
        active = db.execute("SELECT config_json FROM active_config WHERE id=1").fetchone()
        tuning = normalized_tuning(json.loads(active[0])) if active else load_tuning(vault)
    rows = mastery_rows(vault, db=db) if rows is None else rows
    items = [_row_to_item(row, today, _safe_int(row.get("Lapses")), tuning, _safe_int(row.get("Wrong_Streak")), planner_input=True)
             for row in rows]
    start = date.fromordinal(max(1, today.toordinal() - tuning["capacity_window_days"])).isoformat()
    daily = {
        parse_date(row["review_date"]): row["total"]
        for row in db.execute("""SELECT review_date, COUNT(*) total FROM history_projection
                              WHERE review_date BETWEEN ? AND ? GROUP BY review_date""",
                              (start, today.isoformat()))
        if parse_date(row["review_date"])
    }
    observed = db.execute("""SELECT MIN(review_date), MAX(review_date) FROM history_projection
                           WHERE review_date > '' AND review_date <= ?""", (today.isoformat(),)).fetchone()
    last = parse_date(observed[1])
    if last and last not in daily:
        daily[last] = 1
    samples = [
        (row["pre_recall"], bool(row["is_correct"])) for row in db.execute(
            """SELECT pre_recall, is_correct FROM history_projection
               WHERE pre_recall IS NOT NULL AND review_date <= ?
               ORDER BY rowid DESC LIMIT ?""", (today.isoformat(), tuning["calibration_window"]))
    ]
    occupied, pending = _session_capacity(vault, db, items)
    return planner.build_plan(items, today, tuning, daily_counts=daily, calibration_samples=reversed(samples),
                              pending_uids=occupied, pending_count=pending, label_bonuses=label_priority_map(vault),
                              observed_since=observed[0])


def _date_bounds(filters):
    start, stop = (filters.get(key) for key in ("entry_from", "entry_to"))
    lower, upper = parse_date(start), parse_date(stop)
    if (start and not lower) or (stop and not upper) or (lower and upper and lower > upper):
        raise ValueError("录入日期范围无效")
    return lower, upper


def _range(filters, field, minimum, maximum):
    lower, upper = (float(fallback if filters.get(f"{field}_{key}") is None else filters[f"{field}_{key}"])
                    for key, fallback in (("min", minimum), ("max", maximum)))
    if not minimum <= lower <= upper <= maximum:
        raise ValueError("筛选范围无效")
    return lower, upper


def _matches_due(item, plan, option):
    if option in ("due", "new"):
        probability = item["recall"]
        return probability is None if option == "new" else probability is not None and probability < plan.state["target_recall"]
    due = parse_date(item["due_date"])
    if not due:
        return False
    days = (due - plan.today).days
    return {
        "overdue": days < 0, "today": days == 0, "3days": 0 <= days <= 3,
        "7days": 0 <= days <= 7, "future": days > 0,
    }.get(option, True)


def candidates(plan, subject, category, knowledge_tag, label, label_mode, filters):
    requested = [label] if isinstance(label, str) else list(label or ())
    if label_mode not in ("any", "all"):
        raise ValueError("标记匹配方式只能为 any 或 all")
    match_labels = all if label_mode == "all" else any
    lower, upper = _date_bounds(filters)
    difficulty_min, difficulty_max = _range(filters, "difficulty", 0, 10)
    recall_min, recall_max = _range(filters, "recall", 0, 1)
    mastery_min, mastery_max = _range(filters, "mastery", 0, 1)
    mastery_enabled = any(filters.get(f"mastery_{bound}") is not None for bound in ("min", "max"))
    text = (filters.get("text") or "").strip().lower()
    tag, due_filter = filters.get("tag"), filters.get("due_filter")
    for item in plan.items:
        if subject and item["subject"] != subject or category and item["category"] != category:
            continue
        if knowledge_tag and knowledge_tag not in item["knowledge_tags"]:
            continue
        if requested and not match_labels(value in item["labels"] for value in requested):
            continue
        if lower or upper:
            entered = planner.entry_day(item)
            if not entered or lower and entered < lower or upper and entered > upper:
                continue
        if tag and tag not in item["tag"] or due_filter and not _matches_due(item, plan, due_filter):
            continue
        if not difficulty_min <= (item["difficulty"] or 0) <= difficulty_max:
            continue
        if not recall_min <= (item["recall"] or 0) <= recall_max:
            continue
        if mastery_enabled and (item["mastery"] is None or not mastery_min <= item["mastery"] <= mastery_max):
            continue
        if text and text not in " ".join((item["uid"], item["subject"], item["category"], item["tag"],
                                           *item["knowledge_tags"], *item["labels"])).lower():
            continue
        yield item


def recommend(vault, due_count, prof_count, subject, category, knowledge_tag,
              label, exclude_uids, label_mode, count, filters):
    plan = load_plan(vault)
    excluded = plan.pending_uids.union(_normalize_uid_list(exclude_uids))
    eligible = [
        item for item in candidates(plan, subject, category, knowledge_tag, label, label_mode, filters)
        if item["uid"] not in excluded
    ]
    today = planner.plan_batch(plan, count, eligible_uids=(item["uid"] for item in eligible))
    target = plan.state["target_recall"]
    needs = sorted((item for item in eligible if item["recall"] is not None and item["recall"] < target),
                   key=lambda item: (-item["_value"], item["question_id"]))
    new = planner.sort_new([item for item in eligible if item["recall"] is None], plan)
    prof = sorted((item for item in eligible if item["recall"] is not None and item["recall"] >= target),
                  key=lambda item: (item["recall"], item["question_id"]))
    return {
        "today": today,
        "due": _compat_list(needs + new, due_count, "due", plan),
        "proficiency": _compat_list(prof, prof_count, "proficiency", plan),
    }


def _compat_list(items, count, source, plan):
    count = max(0, _safe_int(count, 0))
    result = []
    for item in (items if count >= 500 else items[:count]):
        public = {**planner.public_item(item), "_source": source, "reason": planner.item_reason(item, plan)}
        if source == "due":
            due = parse_date(item["due_date"])
            public["_overdue_days"] = max(0, (plan.today - due).days) if due else 0
        result.append(public)
    return result


def mastery_metrics(items):
    """掌握度只统计当前范围内已练且有数值的题，不把新题当零。"""
    items = list(items)
    values = [item["mastery"] for item in items if item.get("recall") is not None
              and isinstance(item.get("mastery"), (int, float)) and math.isfinite(item["mastery"])]
    return {
        "avg_mastery": round(sum(values) / len(values), 3) if values else None,
        "mastery_sample_count": len(values),
        "low_mastery": sum(value < 0.4 for value in values),
        "new_pending": sum(item.get("recall") is None for item in items),
    }


def review_metrics(plan, items=None):
    """统计和复盘使用同一批旧题、同一个目标与业务日期。"""
    items = plan.items if items is None else items
    target = plan.state["target_recall"]
    alert = dict.fromkeys((
        "total_due", "new_pending", "overdue", "due_today", "due_next_3_days",
        "due_next_7_days", "urgent", "warning", "cold", "low_mastery_not_due", "leech",
    ), 0)
    dates = {}
    for item in items:
        alert["leech"] += item["is_leech"]
        probability = item["recall"]
        if probability is None:
            alert["new_pending"] += 1
            continue
        alert["total_due"] += probability < target
        alert["urgent"] += probability < 0.5
        alert["warning"] += 0.5 <= probability < target
        last = parse_date(item["last_review"])
        alert["cold"] += bool(last and (plan.today - last).days > 30)
        due = parse_date(item["due_date"])
        if due:
            days = (due - plan.today).days
            alert["overdue"] += days < 0
            alert["due_today"] += days == 0
            alert["due_next_3_days"] += 1 <= days <= 3
            alert["due_next_7_days"] += 1 <= days <= 7
            mastery = item.get("mastery")
            alert["low_mastery_not_due"] += days > 0 and mastery is not None and mastery < 0.4
            dates[days] = dates.get(days, 0) + 1
    for days in (3, 7):
        alert[f"due_within_{days}_days"] = alert["overdue"] + alert["due_today"] + alert[f"due_next_{days}_days"]
    summary = planner.plan_batch(plan)["plan"]
    alert["plan"] = {
        **summary, "capacity": {key: value for key, value in summary["capacity"].items()
                                 if key not in ("recent", "next")},
    }
    forecast = {str(offset): dates.get(offset, 0) for offset in range(8)}
    forecast["overdue"] = alert["overdue"]
    forecast["7+"] = sum(total for days, total in dates.items() if days > 7)
    forecast["days"] = [{**point, "due": dates.get(offset, 0)} for offset, point in enumerate(plan.forecast)]
    return alert, forecast
