"""冻结 v2.16.0（4be25c2）的反馈转换与推荐排序，用于离线对照。"""

import datetime
import math
from collections import defaultdict
from itertools import zip_longest


SM2_DEFAULT_INTERVAL = 1


SM2_INTERVAL_AFTER_FIRST = 6


SM2_EF_MIN = 1.3


SM2_EF_MAX = 3.0


SM2_PROFICIENCY_CORRECT_FACTOR = 0.7


DEFAULT_TUNING = {
    # 时间衰减：decayed = mastery × e^(-days / (mastery×decay_mastery_factor + decay_base))
    "decay_mastery_factor": 30,
    "decay_base": 5,
    # 熟练度状态机
    "high_score_threshold": 7,   # 主观分 ≥ 此值视为「高分/自信」
    "revive_intervals_days": [7, 21, 60, 120, 180],  # 到期高分复核后升一档
    # EF 更新
    "ef_cold_attempts": 3,       # 复习次数（含本次）< 此值时冻结 EF（冷启动）
    "ef_up": 0.15,               # 高分答对 EF 增量
    "ef_down": 0.2,              # 答错 EF 减量
    # 调度优先级：priority = (1-decayed)×(eff_diff/10) + (days/days_divisor)×days_weight
    "priority_days_divisor": 60,
    "priority_days_weight": 0.3,
    "attack_bonus": 0.5,             # 待攻克且低熟练度的额外加成
    "attack_mastery_threshold": 0.3,
    # SM-2 折中
    "proficiency_factor": SM2_PROFICIENCY_CORRECT_FACTOR,
    # Leech（顽固题）检测
    "leech_fail_threshold": 3,   # 最近连续答错次数 ≥ 此值标记为 leech
    "leech_priority_bonus": 0.4,  # leech 在熟练度列表的优先级加成
    "label_bonus_cap": 1.0,       # 用户标记 priority_bonus 的总上限
    # 已击杀题到期复核；累计击杀次数不参与排期
    "revive_priority_bonus": 0.3,    # 复燃题在熟练度列表的优先级加成
    "kill_demote_factor": 0.3,       # 复燃后答错时的熟练度降级系数
}


def parse_date(value: str):
    """兼容 YYYY-MM-DD 和 YYYY/M/D 两种格式，解析失败返回 None。"""
    if not value:
        return None
    try:
        return datetime.date.fromisoformat(value)
    except (ValueError, TypeError):
        pass
    try:
        parts = value.split("/")
        if len(parts) == 3:
            return datetime.date(int(parts[0]), int(parts[1]), int(parts[2]))
    except (ValueError, TypeError):
        pass
    return None


def calc_sm2_interval(old_interval: int, repetition: int, ef: float,
                      source: str = "due", proficiency_factor: float = None) -> int:
    """计算 SM-2 下次间隔（天数）。

    source='due'     → 标准 SM-2 全量更新
    source='proficiency' → 答对时乘 0.7 折中系数（答错在外部重置）
    """
    if repetition <= 0:
        new_interval = SM2_DEFAULT_INTERVAL
    elif repetition == 1:
        new_interval = SM2_INTERVAL_AFTER_FIRST
    else:
        # 长期连续正确不能突破日期/SQLite 可表示范围。
        maximum = (datetime.date.max - datetime.date.min).days
        bounded_old = max(0, min(maximum, old_interval))
        new_interval = min(maximum, round(bounded_old * max(SM2_EF_MIN, min(SM2_EF_MAX, ef))))

    if source == "proficiency":
        factor = SM2_PROFICIENCY_CORRECT_FACTOR if proficiency_factor is None else proficiency_factor
        new_interval = max(1, round(new_interval * factor))

    return new_interval


def compute_due_date(last_review, interval: int):
    """根据上次复习日期和间隔计算到期日。"""
    if not last_review:
        return business_today().isoformat()
    dt = parse_date(last_review)
    if not dt:
        return business_today().isoformat()
    bounded = max(0, min((datetime.date.max - dt).days, interval))
    return (dt + datetime.timedelta(days=bounded)).isoformat()


def is_due(due_date: str, today=None) -> bool:
    """判断题目是否到期（Due_Date ≤ 今天）。"""
    if not due_date:
        return True
    today = today or business_today()
    dt = parse_date(due_date)
    if not dt:
        return True
    return dt <= today


def business_time(now=None, zone="Asia/Shanghai"):
    """业务时间转换；缺 IANA 数据时仅对上海 1992 年起使用已知 UTC+08。"""
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    stamp = now or datetime.datetime.now(datetime.timezone.utc)
    if stamp.tzinfo is None:
        raise ValueError("业务日期转换需要带时区的时间戳")
    try:
        return stamp.astimezone(ZoneInfo(zone))
    except ZoneInfoNotFoundError as exc:
        # 上海最后一次夏令时在 1991 年；不能把固定偏移冒充更早历史规则。
        if zone == "Asia/Shanghai":
            fixed = stamp.astimezone(datetime.timezone(datetime.timedelta(hours=8), "Asia/Shanghai (UTC+08:00)"))
            if fixed.year >= 1992:
                return fixed
        raise ZoneInfoNotFoundError(f"缺少时区数据库，无法可靠转换 {zone} 的该时间") from exc


def business_today(now=None):
    """统计、反馈与排期统一按上海日界线；时间戳仍保持原时区。"""
    return business_time(now).date()


def _safe_int(value, default=0):
    try:
        return int(value)
    except (ValueError, TypeError):
        return default


def _safe_float(value, default=0.0):
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def time_decay(mastery: float, days_since: int, factor: float = None, base: float = None) -> float:
    mastery = max(0.0, min(1.0, _safe_float(mastery, 0.0)))
    days_since = max(0, _safe_int(days_since, 0))
    if mastery <= 0:
        return 0.0
    factor = DEFAULT_TUNING["decay_mastery_factor"] if factor is None else factor
    base = DEFAULT_TUNING["decay_base"] if base is None else base
    return mastery * math.exp(-days_since / (mastery * factor + base))


def is_killed_state(mastery: float, tag: str) -> bool:
    return _safe_float(mastery, 0.0) >= 1.0 or "已击杀" in (tag or "")


def revive_dormant_days(stage, tuning=None) -> int:
    """当前复核档位的间隔；累计击杀次数不参与计算。"""
    intervals = (tuning or DEFAULT_TUNING)["revive_intervals_days"]
    stage = max(1, min(len(intervals), _safe_int(stage, 1)))
    return intervals[stage - 1]


def is_revive_eligible(mastery, tag, due_date, today=None) -> bool:
    """已击杀题按实际到期日复燃；无可靠日期的旧题待复核。"""
    return is_killed_state(mastery, tag) and is_due(due_date, today)


def review_cycle(mastery, tag, tuning=None):
    """规范化周期，兼容只有旧快照的题；不得从最后练习日重排现有周期。"""
    if not is_killed_state(mastery.get("mastery", 0), tag):
        return {"revive_stage": 0, "revive_anchor_at": "",
                "due_date": mastery.get("due_date", ""), "interval_days": mastery.get("interval_days", 0)}
    stage = max(0, min(5, _safe_int(mastery.get("revive_stage"), 0)))
    anchor = parse_date(mastery.get("revive_anchor_at", "") if stage else mastery.get("last_review_at", ""))
    due = parse_date(mastery.get("due_date", "")) if stage and anchor else None
    stage = stage or 1
    interval = revive_dormant_days(stage, tuning)
    if anchor:
        due = due or parse_date(_next_revive_date(anchor.isoformat(), interval))
        interval = max(0, (due - anchor).days)
    return {"revive_stage": stage, "revive_anchor_at": anchor.isoformat() if anchor else "",
            "due_date": due.isoformat() if due else "", "interval_days": interval}


def ef_to_difficulty(ef) -> float:
    """由 EF 反推「有效难度」(1-10)。

    EF 越低 = 越不稳定 = 越难 = 优先级权重越高。取代此前恒为常数 5、
    从不随表现变化的静态 Difficulty 字段参与优先级计算（Difficulty 仍保留
    在 CSV / 展示 / 导出中，只是不再喂给优先级公式）。
    """
    ef = max(SM2_EF_MIN, min(SM2_EF_MAX, _safe_float(ef, 2.5)))
    span = SM2_EF_MAX - SM2_EF_MIN
    diff = 1.0 + (SM2_EF_MAX - ef) / span * 9.0
    return max(1.0, min(10.0, diff))


def is_leech(wrong_streak, mastery, tag, tuning=None) -> bool:
    """顽固题：未击杀且最近连续答错次数达到阈值。"""
    t = tuning or DEFAULT_TUNING
    if is_killed_state(mastery, tag):
        return False
    return _safe_int(wrong_streak, 0) >= t["leech_fail_threshold"]


def compute_priority(decayed_mastery, ef, days, tag, mastery,
                     wrong_streak=0, tuning=None, labels=None, label_bonuses=None,
                     is_revived=False) -> float:
    """统一的调度优先级公式（此前在 3 处各写一份，现集中于此）。

    priority = (1-decayed)×(eff_diff/10) + (days/divisor)×weight
               + 待攻克低熟练度加成 + leech 加成 + 复燃加成
    """
    t = tuning or DEFAULT_TUNING
    eff_diff = ef_to_difficulty(ef)
    # decayed_mastery / days 直接参与算术，做与函数内其它参数一致的脏数据保护，
    # 避免 CSV 异常值或上游误传非数字时整次调度/统计崩溃。
    decayed_mastery = max(0.0, min(1.0, _safe_float(decayed_mastery, 0.0)))
    days = max(0, _safe_int(days, 0))
    priority = (1 - decayed_mastery) * (eff_diff / 10.0) \
        + (days / t["priority_days_divisor"]) * t["priority_days_weight"]
    if "待攻克" in (tag or "") and _safe_float(mastery, 0) < t["attack_mastery_threshold"]:
        priority += t["attack_bonus"]
    if is_leech(wrong_streak, mastery, tag, t):
        priority += t["leech_priority_bonus"]
    if is_revived:
        priority += t.get("revive_priority_bonus", 0.3)
    if labels and label_bonuses:
        try:
            priority += min(
                max(0.0, float(t.get("label_bonus_cap", 1.0))),
                sum(max(0.0, float(label_bonuses.get(label, 0) or 0)) for label in labels),
            )
        except (TypeError, ValueError):
            pass
    return priority


def days_since_review(value: str, today=None, default=30):
    today = today or business_today()
    parsed = parse_date(value)
    return max(0, (today - parsed).days) if parsed else default


def _next_revive_date(last_review: str, dormant_days: int) -> str:
    """已击杀题预计复燃的日期（供界面显示「下次复燃」）。"""
    parsed = parse_date(last_review or "")
    if not parsed:
        return ""
    days = min((datetime.date.max - parsed).days, max(0, _safe_int(dormant_days, 0)))
    return (parsed + datetime.timedelta(days=days)).isoformat()


def compute_mastery_update(old_m, ef, sub_score, is_correct, attempts,
                           high_correct_streak=0, tuning=None):
    # 主观分 0-10：分越高越熟练；≥ high_score_threshold 视为"高分/自信"
    t = tuning or DEFAULT_TUNING
    old_m = max(0.0, min(1.0, _safe_float(old_m, 0.0)))
    ef = max(1.3, min(3.0, _safe_float(ef, 2.5)))
    sub_score = max(0, min(10, _safe_int(sub_score, 0)))
    attempts = max(0, _safe_int(attempts, 0))
    high_correct_streak = max(0, _safe_int(high_correct_streak, 0))
    high = sub_score >= t["high_score_threshold"]
    cold = attempts < t["ef_cold_attempts"]

    if high and is_correct:
        high_correct_streak += 1
        label, new_m, tag_action = "已击杀", 1.0, "kill"
    elif (not high) and is_correct:
        label, tag_action = "磨合中", "keep"
        new_m = min(0.95, old_m + sub_score / 30.0 * (ef / 2.5))
        high_correct_streak = 0
    elif high and (not is_correct):
        label, new_m, tag_action = "粗心/陷阱", old_m * 0.8, "trap"
        high_correct_streak = 0
    else:
        label, new_m, tag_action = "真不会", old_m * 0.3, "lock"
        high_correct_streak = 0

    new_ef = ef
    if not cold:
        if is_correct and high:
            new_ef = min(3.0, ef + t["ef_up"])
        elif not is_correct:
            new_ef = max(1.3, ef - t["ef_down"])

    return {
        "mastery": round(max(0, min(1, new_m)), 4),
        "ef": round(new_ef, 2),
        "high_correct_streak": str(high_correct_streak),
        "tag_action": tag_action,
        "label": label,
    }


def transition_review(question, mastery, review, tuning):
    """唯一反馈转换：网页响应、增量应用和完整重放共用，不读取磁盘。"""
    old_m = _safe_float(mastery.get("mastery"), 0)
    correct = bool(review.get("is_correct"))
    attempts = _safe_int(mastery.get("attempts"), 0) + 1
    update = compute_mastery_update(old_m, mastery.get("ef", 2.5), review.get("sub_score", 0),
                                   correct, attempts, mastery.get("high_correct_streak", 0), tuning)
    was_killed = is_killed_state(old_m, question.get("current_tag", ""))
    high_correct = update["tag_action"] == "kill"
    demote = not correct and was_killed
    new_m = min(update["mastery"], old_m * tuning["kill_demote_factor"]) if demote else update["mastery"]
    repetition = _safe_int(mastery.get("repetition"), 0) + 1 if correct else 0
    interval = calc_sm2_interval(_safe_int(mastery.get("interval_days"), 0), repetition, update["ef"],
                                source=review.get("source", "due"),
                                proficiency_factor=tuning["proficiency_factor"]) if correct else 1
    day = str(review.get("review_date") or review.get("occurred_at") or review.get("recorded_at") or "")[:10]
    if not day:
        raise ValueError("反馈缺少业务日期")
    interval = min(interval, (datetime.date.max - datetime.date.fromisoformat(day)).days)
    stage, anchor, kill_delta = 0, "", 0
    due = compute_due_date(day, interval)
    if high_correct:
        cycle = review_cycle(mastery, question.get("current_tag", ""), tuning)
        if was_killed and cycle["revive_anchor_at"] and (day < cycle["due_date"] or day <= cycle["revive_anchor_at"]):
            stage, anchor = cycle["revive_stage"], cycle["revive_anchor_at"]
            interval, due = cycle["interval_days"], cycle["due_date"]
        else:
            stage = min(5, cycle["revive_stage"] + 1) if was_killed and cycle["revive_anchor_at"] and day > cycle["revive_anchor_at"] else 1
            anchor, kill_delta = day, 1
            interval = min(revive_dormant_days(stage, tuning), (datetime.date.max - datetime.date.fromisoformat(day)).days)
            due = compute_due_date(day, interval)
        tag = "#状态/已击杀"
    elif was_killed:
        tag = "#状态/待攻克"
        repetition = 0
        interval = min(3 if correct else 1, (datetime.date.max - datetime.date.fromisoformat(day)).days)
        due = compute_due_date(day, interval)
    else:
        tag = question.get("current_tag", "")
    result = {"mastery": round(new_m, 4), "ef": update["ef"], "attempts": attempts,
              "high_correct_streak": _safe_int(update["high_correct_streak"], 0), "repetition": repetition,
              "interval_days": interval, "due_date": due, "last_review_at": day,
              "revive_stage": stage, "revive_anchor_at": anchor,
              "kill_count": _safe_int(mastery.get("kill_count"), 0) + kill_delta}
    display = {"label": update["label"], "old_mastery": old_m, "new_mastery": result["mastery"],
               "tag": tag, "new_interval": interval, "new_due_date": result["due_date"], "revive_stage": stage}
    return result, tag, display


def _is_overdue(due_date: str, today) -> bool:
    """Due_Date 严格小于今天 = 已逾期。"""
    if not due_date:
        return False
    dt = parse_date(due_date)
    if not dt:
        return False
    return dt < today


def _round_robin(candidates):
    # 对照 4be25c2 assets/app/features/schedule/arrange.js 的 roundRobin。
    groups = defaultdict(list)
    for item in candidates:
        groups[item["subject"] or "未分类"].append(item)
    return [item for group in zip_longest(*groups.values()) for item in group if item is not None]


def recommend(questions, mastery_by_id, wrong_streaks, today, count):
    """复现默认均衡模式的「按建议选择」，返回题目以及反馈来源。"""
    due_candidates, proficiency = [], []
    # 与 data_repository.iter_mastery_rows 的 SQLite 排序一致。
    for item in sorted(questions, key=lambda q: (q["subject"], q["category"], q["uid"])):
        question_id = item["question_id"]
        mastery = mastery_by_id.get(question_id, {})
        tag = mastery.get("tag", item["tag"])
        due = mastery.get("due_date") or today.isoformat()
        ef = mastery.get("ef", 2.5)
        value = mastery.get("mastery", 0)
        if is_killed_state(value, tag) and not is_due(due, today):
            continue
        if is_due(due, today):
            due_candidates.append((not _is_overdue(due, today), ef, item))
        else:
            days = days_since_review(mastery.get("last_review_at", ""), today, 30)
            priority = compute_priority(time_decay(value, days), ef, days, tag, value,
                                        wrong_streaks.get(question_id, 0))
            proficiency.append((priority, item))
    due_candidates.sort(key=lambda row: (row[0], row[1]))
    proficiency.sort(key=lambda row: row[0], reverse=True)
    due_items = _round_robin(row[2] for row in due_candidates)
    prof_items = _round_robin(row[1] for row in proficiency)
    return ([(item, "due") for item in due_items]
            + [(item, "proficiency") for item in prof_items])[:count]
