"""数据复盘分析：从 SQL 题目及反馈读模型派生尽可能丰富的统计，
供前端「数据」页展示，并生成可导出的复盘报告（程序生成的复盘数据 + 给 AI 分析的原始数据）。

对应 API：
  GET /api/analytics       → get_analytics()
  GET /api/export-review   → build_review_markdown()
"""

from .common import business_today
from .data_repository import mastery_rows, history_rows, storage_read
from .vault_lifecycle import storage
import datetime
import io
import json
import os
import zipfile
import tempfile

from .common import extract_images, is_suspended_row, load_tuning, parse_date, split_sections
from .ledger import connect
from .scheduling import (
    _safe_float,
    _safe_int,
    build_fail_counts,
    build_wrong_streaks,
    days_since_review,
    ef_to_difficulty,
    is_killed_state,
    resolve_review_fields,
    _row_to_item,
    is_leech,
)

WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def _question_images(vault, file_path):
    """读取题目 md 的「题目」区，解析其引用的图片文件名（失败返回空）。"""
    if not file_path:
        return []
    # File_Path 可能含 Windows 反斜杠，归一化以跨平台命中
    rel = file_path.replace("\\", "/")
    full = os.path.join(vault, *rel.split("/"))
    if not os.path.isfile(full):
        return []
    try:
        with open(full, "r", encoding="utf-8") as f:
            content = f.read()
    except OSError:
        return []
    return extract_images(split_sections(content).get("题目", ""))


def _parse_dt(value):
    """解析 history 的 'YYYY-MM-DD HH:MM' → (date, hour) 或 (None, None)。"""
    if not value:
        return None, None
    text = str(value).strip()
    datepart = text[:10]
    d = parse_date(datepart)
    hour = None
    if len(text) >= 16 and ":" in text[10:]:
        try:
            hour = int(text[11:13])
        except ValueError:
            hour = None
    return d, hour


def _accuracy(correct, total):
    return round(correct / total, 4) if total else None


def _streaks(dates):
    """连续复习天数：返回 (current_streak, longest_streak, active_days)。"""
    uniq = sorted({d for d in dates if d})
    if not uniq:
        return 0, 0, 0
    longest = run = 1
    for i in range(1, len(uniq)):
        if (uniq[i] - uniq[i - 1]).days == 1:
            run += 1
            longest = max(longest, run)
        else:
            run = 1
    # 当前连续：从最后一个复习日往前数；若最后复习日不是今天/昨天则当前连续仍以最后一段计
    today = business_today()
    last = uniq[-1]
    if (today - last).days > 1:
        current = 0
    else:
        current = 1
        for i in range(len(uniq) - 1, 0, -1):
            if (uniq[i] - uniq[i - 1]).days == 1:
                current += 1
            else:
                break
    return current, longest, len(uniq)


def _bucket_label(value, edges, labels):
    for i, edge in enumerate(edges):
        if value < edge:
            return labels[i]
    return labels[-1]


def _distribution(values, edges, labels):
    counts = dict.fromkeys(labels, 0)
    for value in values:
        counts[_bucket_label(value, edges, labels)] += 1
    return counts



@storage_read
def get_analytics(vault, subject="", category="", since="", until=""):
    from .mcp.common import date_bounds, within_date
    bounds = date_bounds(since, until)
    all_rows = mastery_rows(vault)
    all_rows = [r for r in all_rows if (not subject or r.get("Subject") == subject)
                and (not category or r.get("Category") == category)]
    scoped_uids = {r.get("UID") for r in all_rows}
    with connect(vault) as db:
        projection_rows = db.execute(
            "SELECT question_id, uid, suspended, archived FROM question_projection"
        ).fetchall()
    suspended_uids = {
        row.get("UID", "") for row in all_rows if is_suspended_row(row)
    }
    suspended_uids.update(
        row["uid"] for row in projection_rows if not row["archived"] and row["suspended"] and row["uid"] in scoped_uids
    )
    active_uids = {row.get("UID", "") for row in all_rows if row.get("UID", "") not in suspended_uids}
    uid_by_qid = {row["question_id"]: row["uid"] for row in projection_rows if not row["archived"]}
    qid_by_uid = {uid: qid for qid, uid in uid_by_qid.items()}
    active_qids = {
        row["question_id"] for row in projection_rows
        if not row["archived"] and not row["suspended"] and row["uid"] in scoped_uids
    }
    rows = [row for row in all_rows if row.get("UID", "") in active_uids]
    all_history = history_rows(vault)
    current_history = [
        row for row in all_history
        if (
            row.get("Question_ID") in active_qids
            if row.get("Question_ID")
            else row.get("UID", "") in active_uids
        )
    ]
    history = [row for row in current_history if within_date(row.get("Date", ""), bounds)]
    today = business_today()

    total = len(active_uids)

    # 全量决策与局部复盘共用同一个计划状态。
    from .planner import public_item
    from .planner_repository import load_plan, review_metrics
    plan = load_plan(vault, today, rows=all_rows if not (subject or category) else None)
    items = []
    for item in plan.items:
        if item["uid"] not in active_uids:
            continue
        items.append({
            **public_item(item),
            "eff_difficulty": round(item["difficulty"], 1),
            "is_killed": is_killed_state(0, item["tag"]),
            "days_since_review": days_since_review(item["last_review"], today, 0),
            "images": _question_images(vault, item["path"]),
        })
    killed = sum(item["is_killed"] for item in items)
    leech_total = sum(item["is_leech"] for item in items)
    never_reviewed = sum(item["recall"] is None for item in items)
    sum_m = sum_dm = sum(item["recall"] or 0 for item in items)
    sum_ef = sum(item["ef"] for item in items)
    sum_attempts = sum(item["attempts"] for item in items)

    # ── 历史派生 ──
    total_reviews = len(history)
    total_correct = sum(1 for h in history if str(h.get("Is_Correct", "")).strip() == "1")
    total_wrong = total_reviews - total_correct
    history_by_qid = {}
    for row in history:
        question_id = (row.get("Question_ID") or "").strip()
        if not question_id:
            question_id = qid_by_uid.get((row.get("UID") or "").strip(), "")
        if question_id:
            history_by_qid.setdefault(question_id, []).append(row)
    review_dates = []
    by_weekday = {w: 0 for w in WEEKDAYS}
    by_hour = {h: 0 for h in range(24)}
    by_score = {s: {"count": 0, "correct": 0} for s in range(11)}
    uid_reviews = {}        # uid -> [count, correct]
    weekly = {}             # iso year-week -> [count, correct]
    daily = {}
    for h in history:
        d, hour = _parse_dt(h.get("Date", ""))
        correct = str(h.get("Is_Correct", "")).strip() == "1"
        uid = uid_by_qid.get(h.get("Question_ID")) or (h.get("UID") or "").strip()
        score = _safe_int(h.get("Sub_Score", 0), 0)
        if 0 <= score <= 10:
            by_score[score]["count"] += 1
            by_score[score]["correct"] += 1 if correct else 0
        if uid:
            ur = uid_reviews.setdefault(uid, [0, 0])
            ur[0] += 1
            ur[1] += 1 if correct else 0
        if d:
            review_dates.append(d)
            by_weekday[WEEKDAYS[d.weekday()]] += 1
            iso = d.isocalendar()
            wk = f"{iso[0]}-W{iso[1]:02d}"
            w = weekly.setdefault(wk, [0, 0])
            w[0] += 1
            w[1] += 1 if correct else 0
            key = d.isoformat()
            daily[key] = daily.get(key, 0) + 1
        if hour is not None:
            by_hour[hour] += 1

    current_streak, longest_streak, active_days = _streaks(review_dates)
    first_review = min(review_dates).isoformat() if review_dates else ""
    last_review = max(review_dates).isoformat() if review_dates else ""

    reviews_last_7 = sum(1 for d in review_dates if (today - d).days < 7)
    reviews_last_30 = sum(1 for d in review_dates if (today - d).days < 30)

    # ── 科目维度 ──
    subj = {}
    for it in items:
        s = it["subject"] or "未分类"
        bucket = subj.setdefault(s, {"subject": s, "total": 0, "killed": 0, "attacking": 0,
                                     "leech": 0, "sum_m": 0.0, "sum_ef": 0.0, "reviewed": 0,
                                     "reviews": 0, "correct": 0})
        bucket["total"] += 1
        bucket["killed"] += 1 if it["is_killed"] else 0
        bucket["attacking"] += 0 if it["is_killed"] else 1
        bucket["leech"] += 1 if it["is_leech"] else 0
        bucket["sum_m"] += it["recall"] or 0
        bucket["reviewed"] += it["recall"] is not None
        bucket["sum_ef"] += it["ef"]
        ur = uid_reviews.get(it["uid"], [0, 0])
        bucket["reviews"] += ur[0]
        bucket["correct"] += ur[1]
    subjects = []
    for s, b in subj.items():
        subjects.append({
            "subject": s, "total": b["total"], "killed": b["killed"],
            "attacking": b["attacking"], "leech": b["leech"],
            "avg_recall": round(b["sum_m"] / b["reviewed"], 3) if b["reviewed"] else 0,
            "avg_mastery": round(b["sum_m"] / b["total"], 3) if b["total"] else 0,
            "avg_ef": round(b["sum_ef"] / b["total"], 2) if b["total"] else 0,
            "reviews": b["reviews"], "accuracy": _accuracy(b["correct"], b["reviews"]),
        })
    subjects.sort(key=lambda x: x["avg_recall"])

    # ── 分类维度 ──
    cat = {}
    for it in items:
        c = it["category"] or "未分类"
        bucket = cat.setdefault((it["subject"], c), {"category": c, "subject": it["subject"],
                                    "total": 0, "sum_m": 0.0, "reviewed": 0, "reviews": 0, "correct": 0,
                                    "leech": 0})
        bucket["total"] += 1
        bucket["sum_m"] += it["recall"] or 0
        bucket["reviewed"] += it["recall"] is not None
        bucket["leech"] += 1 if it["is_leech"] else 0
        ur = uid_reviews.get(it["uid"], [0, 0])
        bucket["reviews"] += ur[0]
        bucket["correct"] += ur[1]
    categories = []
    for (_, c), b in cat.items():
        categories.append({
            "category": c, "subject": b["subject"], "total": b["total"],
            "avg_recall": round(b["sum_m"] / b["reviewed"], 3) if b["reviewed"] else 0,
            "avg_mastery": round(b["sum_m"] / b["total"], 3) if b["total"] else 0,
            "reviews": b["reviews"], "accuracy": _accuracy(b["correct"], b["reviews"]),
            "leech": b["leech"],
        })
    categories.sort(key=lambda x: x["avg_recall"])

    # ── 分布 ──
    def hist10(getter):
        out = {f"{i*10}-{(i+1)*10}": 0 for i in range(10)}
        for it in items:
            v = max(0.0, min(1.0, getter(it)))
            idx = min(9, int(v * 10))
            out[f"{idx*10}-{(idx+1)*10}"] += 1
        return out

    mastery_histogram = hist10(lambda it: it["mastery"])
    decayed_histogram = hist10(lambda it: it["decayed_mastery"])

    ef_dist = {"1.3-1.7": 0, "1.7-2.1": 0, "2.1-2.5": 0, "2.5-3.0": 0}
    for it in items:
        ef_dist[_bucket_label(it["ef"], [1.7, 2.1, 2.5], list(ef_dist.keys()))] += 1

    difficulty_dist = {str(i): 0 for i in range(1, 11)}
    for it in items:
        difficulty_dist[str(max(1, min(10, round(it["difficulty"]))))] += 1

    repetition_dist = {"0": 0, "1": 0, "2": 0, "3": 0, "4": 0, "5+": 0}
    for it in items:
        r = it["repetition"]
        repetition_dist["5+" if r >= 5 else str(r)] += 1

    interval_dist = {"0-1": 0, "2-6": 0, "7-15": 0, "16-30": 0, "31-60": 0, "60+": 0}
    for it in items:
        interval_dist[_bucket_label(it["interval"], [2, 7, 16, 31, 61], list(interval_dist.keys()))] += 1

    # 主观分维度正确率
    score_accuracy = {}
    for s in range(11):
        c = by_score[s]["count"]
        score_accuracy[str(s)] = {"count": c, "correct": by_score[s]["correct"],
                                  "accuracy": _accuracy(by_score[s]["correct"], c)}

    # 周维度正确率（按时间升序，取最近 12 周）
    weekly_accuracy = []
    for wk in sorted(weekly.keys())[-12:]:
        cnt, cor = weekly[wk]
        weekly_accuracy.append({"week": wk, "reviews": cnt, "correct": cor,
                                "accuracy": _accuracy(cor, cnt)})

    # ── 标记维度 ──
    # 一次复习可以同时计入题目上的多个标记；这是有意的重叠统计，
    # 用来回答“带有某个标记的题复习表现如何”，而不是把题目强行归入单一桶。
    label_buckets = {}
    for item in items:
        for label in item.get("labels", []):
            bucket = label_buckets.setdefault(label, {
                "label": label,
                "question_ids": set(),
                "reviews": 0,
                "correct": 0,
                "score_sum": 0.0,
                "score_count": 0,
            })
            question_id = item.get("question_id") or qid_by_uid.get(item.get("uid", ""), "")
            if question_id:
                bucket["question_ids"].add(question_id)
                for review in history_by_qid.get(question_id, []):
                    bucket["reviews"] += 1
                    if str(review.get("Is_Correct", "")).strip() == "1":
                        bucket["correct"] += 1
                    try:
                        bucket["score_sum"] += float(review.get("Sub_Score", ""))
                        bucket["score_count"] += 1
                    except (TypeError, ValueError):
                        pass
    label_accuracy = []
    for bucket in label_buckets.values():
        label_accuracy.append({
            "label": bucket["label"],
            "questions": len(bucket["question_ids"]),
            "reviews": bucket["reviews"],
            "correct": bucket["correct"],
            "wrong": bucket["reviews"] - bucket["correct"],
            "accuracy": _accuracy(bucket["correct"], bucket["reviews"]),
            "avg_score": round(bucket["score_sum"] / bucket["score_count"], 2)
            if bucket["score_count"] else None,
        })
    label_accuracy.sort(key=lambda value: (-value["reviews"], value["label"]))

    # 每日趋势（近 30 天）
    daily_trend = {}
    for off in range(30):
        dt = (today - datetime.timedelta(days=29 - off)).isoformat()
        daily_trend[dt] = daily.get(dt, 0)

    alert, forecast = review_metrics(plan, items)
    recall_distribution = _distribution(
        (item["recall"] for item in items if item["recall"] is not None),
        [i / 10 for i in range(1, 10)], [f"{i * 10}-{(i + 1) * 10}" for i in range(10)],
    )
    stability_distribution = _distribution(
        (item["stability"] for item in items if item["stability"] is not None),
        [14, 45, 90, 150], ["0–14", "14–45", "45–90", "90–150", "150+"],
    )
    difficulty_distribution = _distribution(
        (item["difficulty"] for item in items if item["recall"] is not None),
        [3, 5, 7, 9], ["1–3", "3–5", "5–7", "7–9", "9–10"],
    )

    # ── 薄弱点 ──
    leeches = sorted([it for it in items if it["is_leech"]],
                     key=lambda x: (-x["wrong_streak"], x["mastery"]))[:20]
    struggling = sorted([it for it in items
                         if not it["is_killed"] and it["attempts"] >= 3 and it["mastery"] < 0.4],
                        key=lambda x: x["mastery"])[:20]
    traps = [it for it in items if "易错" in (it["tag"] or "")]
    recently_killed = sorted([it for it in items if it["is_killed"]],
                             key=lambda x: x["last_review"], reverse=True)[:20]

    return {
        "generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "overview": {
            "total": total, "killed": killed, "attacking": total - killed,
            "suspended_count": len(suspended_uids),
            "leech": leech_total, "never_reviewed": never_reviewed,
            "avg_recall": round(sum_m / (total - never_reviewed), 3) if total > never_reviewed else 0,
            "avg_mastery": round(sum_m / total, 3) if total else 0,
            "avg_decayed_mastery": round(sum_dm / total, 3) if total else 0,
            "avg_ef": round(sum_ef / total, 2) if total else 0,
            "avg_attempts": round(sum_attempts / total, 2) if total else 0,
            "total_reviews": total_reviews, "total_correct": total_correct,
            "total_wrong": total_wrong, "accuracy": _accuracy(total_correct, total_reviews),
            "first_review": first_review, "last_review": last_review,
            "active_days": active_days, "current_streak": current_streak,
            "longest_streak": longest_streak,
            "reviews_last_7": reviews_last_7, "reviews_last_30": reviews_last_30,
        },
        "subjects": subjects,
        "categories": categories,
        "distributions": {
            "recall_histogram": recall_distribution,
            "stability_histogram": stability_distribution,
            "difficulty_histogram": difficulty_distribution,
            "mastery_histogram": mastery_histogram,
            "decayed_histogram": decayed_histogram,
            "ef_dist": ef_dist,
            "difficulty_dist": difficulty_dist,
            "repetition_dist": repetition_dist,
            "interval_dist": interval_dist,
        },
        "accuracy": {
            "by_score": score_accuracy,
            "weekly": weekly_accuracy,
            "by_label": label_accuracy,
        },
        "behavior": {
            "by_weekday": by_weekday,
            "by_hour": by_hour,
            "daily_trend": daily_trend,
        },
        "forecast": forecast,
        "review_alert": alert,
        "weak_spots": {
            "leeches": leeches, "struggling": struggling,
            "traps": traps, "recently_killed": recently_killed,
        },
        "items": items,
    }


# ──────────────────────────────────────────────────────────
# 复盘报告 Markdown 导出
# ──────────────────────────────────────────────────────────

def _md_table(headers, rows):
    if not rows:
        return "_（无数据）_\n"
    head = "| " + " | ".join(headers) + " |"
    sep = "| " + " | ".join("---" for _ in headers) + " |"
    body = "\n".join("| " + " | ".join(str(c) for c in row) + " |" for row in rows)
    return f"{head}\n{sep}\n{body}\n"


def _pct(value):
    return "—" if value is None else f"{value*100:.0f}%"


@storage
def build_review_markdown(vault):
    """生成复盘报告 Markdown：上半部分为程序生成的复盘数据，
    下半部分为给 AI 分析的原始历史 + 机器可读 JSON。

    返回 (bytes, filename)。
    """
    a = get_analytics(vault)
    active_uids = {item.get("uid", "") for item in a.get("items", [])}
    active_qids = {item.get("question_id", "") for item in a.get("items", []) if item.get("question_id")}
    history = [
        row for row in history_rows(vault)
        if (
            row.get("Question_ID") in active_qids
            if row.get("Question_ID")
            else row.get("UID", "") in active_uids
        )
    ]
    today = business_today().isoformat()
    ov = a["overview"]

    L = []
    L.append(f"# OMRS 错题复盘报告")
    L.append(f"\n> 生成时间：{a['generated_at']}　|　报告基准日：{today}\n")
    L.append("本报告分两部分：**一、复盘数据**（程序统计，供你阅读理解）；**二、历史数据**（原始记录 + 机器可读 JSON，供 AI 深入分析）。\n")

    L.append("\n---\n\n# 一、复盘数据\n")

    L.append("## 1. 总览\n")
    L.append(_md_table(
        ["指标", "值", "指标", "值"],
        [
            ["总题数", ov["total"], "总复习次数", ov["total_reviews"]],
            ["已击杀", f'{ov["killed"]}（{_pct(_accuracy(ov["killed"], ov["total"]))}）', "总体正确率", _pct(ov["accuracy"])],
            ["待攻克", ov["attacking"], "答对 / 答错", f'{ov["total_correct"]} / {ov["total_wrong"]}'],
            ["顽固题(leech)", ov["leech"], "从未复习", ov["never_reviewed"]],
            ["平均回忆", _pct(ov["avg_recall"]), "平均复习次数", ov["avg_attempts"]],
            ["活跃天数", ov["active_days"], "当前连续 / 最长连续", f'{ov["current_streak"]} / {ov["longest_streak"]} 天'],
            ["近 7 天复习", ov["reviews_last_7"], "近 30 天复习", ov["reviews_last_30"]],
            ["首次复习", ov["first_review"] or "—", "最近复习", ov["last_review"] or "—"],
        ],
    ))

    L.append("\n## 2. 科目维度（按平均回忆升序，最薄弱在前）\n")
    L.append(_md_table(
        ["科目", "题数", "已击杀", "待攻克", "leech", "平均回忆", "复习次数", "正确率"],
        [[s["subject"], s["total"], s["killed"], s["attacking"], s["leech"],
          _pct(s["avg_recall"]), s["reviews"], _pct(s["accuracy"])]
         for s in a["subjects"]],
    ))

    L.append("\n## 3. 分类维度（最薄弱 Top 20）\n")
    L.append(_md_table(
        ["分类", "科目", "题数", "平均回忆", "复习次数", "正确率", "leech"],
        [[c["category"], c["subject"], c["total"], _pct(c["avg_recall"]),
          c["reviews"], _pct(c["accuracy"]), c["leech"]]
         for c in a["categories"][:20]],
    ))

    dist = a["distributions"]
    L.append("\n## 4. 分布\n")
    for title, key in (("回忆", "recall_histogram"), ("稳定度（天）", "stability_histogram"),
                       ("难度", "difficulty_histogram")):
        L.append(f"**{title}分布**\n")
        L.append(_md_table(["区间", "题数"], list(dist[key].items())))

    L.append("\n## 5. 正确率分析\n")
    L.append("**按主观分**\n")
    L.append(_md_table(
        ["主观分", "次数", "答对", "正确率"],
        [[s, a["accuracy"]["by_score"][s]["count"], a["accuracy"]["by_score"][s]["correct"],
          _pct(a["accuracy"]["by_score"][s]["accuracy"])]
         for s in a["accuracy"]["by_score"] if a["accuracy"]["by_score"][s]["count"]],
    ))
    L.append("\n**按周（最近 12 周）**\n")
    L.append(_md_table(
        ["周", "复习次数", "答对", "正确率"],
        [[w["week"], w["reviews"], w["correct"], _pct(w["accuracy"])] for w in a["accuracy"]["weekly"]],
    ))

    beh = a["behavior"]
    L.append("\n## 6. 复习行为\n")
    L.append("**按星期**：" + "，".join(f"{k} {v}" for k, v in beh["by_weekday"].items()) + "\n")
    active_hours = {k: v for k, v in beh["by_hour"].items() if v}
    L.append("\n**按时段（有记录的小时）**：" +
             ("，".join(f"{h:02d}:00 = {c}" for h, c in active_hours.items()) if active_hours else "无") + "\n")

    fc = a["forecast"]
    al = a["review_alert"]
    L.append("\n## 7. 积压与未来负荷\n")
    L.append(f"- 旧题积压 **{al['total_due']}** 道，未练新题 **{al['new_pending']}** 道。\n")
    L.append(_md_table(["日期", "预计需复习旧题", "预计练习量"],
                       [[day["date"], day["due"], day["cap"]] for day in fc["days"]]))

    ws = a["weak_spots"]
    L.append("\n## 8. 薄弱点与顽固题\n")
    L.append("**顽固题 Leech（连续答错最多 Top 20）**\n")
    L.append(_md_table(
        ["UID", "科目", "分类", "连错次数", "回忆", "稳定度（天）", "复习次数"],
        [[it["uid"], it["subject"], it["category"], it["wrong_streak"],
          _pct(it["recall"]), round(it["stability"] or 0, 1), it["attempts"]] for it in ws["leeches"]],
    ))
    L.append("\n**屡练不熟（复习≥3次且回忆<40% Top 20）**\n")
    L.append(_md_table(
        ["UID", "科目", "分类", "回忆", "复习次数", "答错次数"],
        [[it["uid"], it["subject"], it["category"], _pct(it["mastery"]),
          it["attempts"], it["fail_count"]] for it in ws["struggling"]],
    ))
    L.append(f"\n**易错坑题数**：{len(ws['traps'])}（高分却答错过的题）\n")

    # ── 第二部分：历史数据（供 AI 分析）──
    L.append("\n\n---\n\n# 二、历史数据（供 AI 分析）\n")
    L.append("以下为原始数据，便于 AI 做更深入的个性化分析与建议。\n")

    L.append("\n## A. 全量题目快照\n")
    L.append(_md_table(
        ["UID", "科目", "分类", "难度", "回忆", "稳定度（天）", "复习", "答错", "下次复习", "状态", "上次复习"],
        [[it["uid"], it["subject"], it["category"], it["difficulty"], _pct(it["recall"]),
          round(it["stability"], 1) if it["stability"] is not None else "—", it["attempts"],
          it["fail_count"], it["next_review_date"] or "—",
          ("已击杀" if it["is_killed"] else ("leech" if it["is_leech"] else "待攻克")),
          it["last_review"] or "—"]
         for it in a["items"]],
    ))

    L.append("\n## B. 完整复习历史\n")
    L.append(_md_table(
        ["日期", "UID", "主观分", "对错", "Session", "备注"],
        [[h.get("Date", ""), h.get("UID", ""), h.get("Sub_Score", ""),
          "对" if str(h.get("Is_Correct", "")).strip() == "1" else "错",
          h.get("Session_ID", ""), (h.get("Note", "") or "").replace("|", "/").replace("\n", " ")]
         for h in history],
    ))

    L.append("\n## C. 机器可读数据（JSON）\n")
    L.append("> 包含全部派生指标、题目快照与原始历史，供 AI 精确解析。\n")
    payload = {
        "generated_at": a["generated_at"],
        "analytics": {k: v for k, v in a.items() if k != "items"},
        "items": a["items"],
        "history": history,
    }
    L.append("```json\n" + json.dumps(payload, ensure_ascii=False, indent=2) + "\n```\n")

    md = "\n".join(L)
    filename = f"OMRS-复盘-{today}.md"
    return md.encode("utf-8"), filename


def build_review_export(vault, include_images=False, file_artifact=False):
    """生成供 AI 分析的下载材料。

    默认返回轻量 Markdown；需要图片时返回 ZIP，内含同一份 Markdown 和题面实际
    引用的图片。图片文件名保持不变，以便 AI 生成报告时按 `/api/image?name=` 规则
    引用，而不是写入只能在 ZIP 内使用的相对路径。

    返回 (bytes, filename, content_type)；file_artifact=True 的 ZIP 返回临时路径，由发送方清理。
    """
    from .question_images import read_attachment_image
    from .vault_lifecycle import lease
    with tempfile.TemporaryDirectory(prefix="omrs-review-export-") as staging:
        captured = []
        with lease(vault):
            payload, markdown_name = build_review_markdown(vault)
            if not include_images:
                return payload, markdown_name, "text/markdown; charset=utf-8"
            analytics = get_analytics(vault)
            seen = set()
            for item in analytics.get("items", []):
                for raw_name in item.get("images", []):
                    name = os.path.basename(str(raw_name or "").replace("\\", "/"))
                    if not name or name in seen:
                        continue
                    seen.add(name)
                    try:
                        raw, _mime = read_attachment_image(vault, name)
                    except FileNotFoundError:
                        continue
                    except ValueError as exc:
                        if str(exc) == "题目引用的图片不存在":
                            continue
                        raise
                    path = os.path.join(staging, str(len(captured)))
                    with open(path, "wb") as file:
                        file.write(raw)
                    captured.append((name, path))
        if file_artifact:
            descriptor, output = tempfile.mkstemp(prefix="omrs-review-", suffix=".zip")
            os.close(descriptor)
        else:
            output = io.BytesIO()
        try:
            with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr(markdown_name, payload)
                for name, path in captured:
                    archive.write(path, f"images/{name}")
        except BaseException:
            if file_artifact:
                os.unlink(output)
            raise
        today = business_today().isoformat()
        return output if file_artifact else output.getvalue(), f"OMRS-AI数据-{today}-含图片.zip", "application/zip"
