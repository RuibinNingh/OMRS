"""用当前练习量和记忆估计生成有约束的复习批次。"""

from bisect import bisect_left
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from datetime import date, datetime
from heapq import heappop, heappush
from math import ceil, floor

from .common import business_time, parse_date
from .labels import label_priority_bonus
from .memory_model import calibrate, interval, kill_stage, next_review_date, recall

_HORIZON = 14
_INTAKE_WINDOW = 28
_KIND_ORDER = {
    "relearn": 0, "review": 1, "killed_review": 1,
    "new_fresh": 2, "new_backlog": 3, "early": 4,
}


@dataclass
class ReviewPlan:
    """同一次读取共享的控制器结果与全量题目估计。"""

    today: date
    tuning: dict
    state: dict
    items: list
    pending_uids: frozenset
    forecast: list


def _round(value):
    return floor(value + 0.5)


def _as_date(value):
    if isinstance(value, datetime):
        return business_time(value).date() if value.tzinfo else value.date()
    if isinstance(value, date):
        return value
    return parse_date((value or "").strip()[:10])


def entry_day(item):
    entered = _as_date(item.get("entry_date"))
    if entered:
        return entered
    created = item.get("created_at")
    if isinstance(created, str) and "T" in created:
        try:
            created = datetime.fromisoformat(created.replace("Z", "+00:00"))
        except ValueError:
            return None
    return _as_date(created)


def _day(today, offset):
    return date.fromordinal(max(1, min(date.max.toordinal(), today.toordinal() + offset)))


def _capacity(today, tuning, daily_counts, observed_since):
    oldest = _as_date(observed_since) if observed_since else min(daily_counts, default=today)
    weekend_days = [
        _day(today, -offset)
        for offset in range(1, tuning["capacity_window_days"] + 1)
        if _day(today, -offset) >= oldest and _day(today, -offset).weekday() >= 5
    ]
    weekend_source = "history" if len(weekend_days) >= 2 else "default"
    weekend = (
        min(60, sum(daily_counts.get(day, 0) for day in weekend_days) / len(weekend_days))
        if weekend_source == "history" else tuning["weekend_capacity_default"]
    )
    weekday = tuning["weekday_capacity"]
    forecast = [
        {"date": day.isoformat(), "cap": weekday if day.weekday() < 5 else weekend}
        for day in (_day(today, offset) for offset in range(_HORIZON))
    ]
    return {
        "weekday": weekday,
        "weekend": weekend,
        "weekend_source": weekend_source,
        "today_done": daily_counts.get(today, 0),
        "horizon_total": sum(point["cap"] for point in forecast),
        "recent": [
            {"date": day.isoformat(), "done": daily_counts.get(day, 0)}
            for day in (_day(today, -offset) for offset in range(14))
        ],
        "next": forecast[:7],
    }, forecast


def _target(future_recalls, new_count, intake, capacity, tuning):
    new_need = _HORIZON * (intake + new_count / tuning["new_backlog_clear_days"])
    limit = tuning["target_recall_min"]
    target = tuning["target_recall_max"]
    while True:
        old_need = bisect_left(future_recalls, target)
        share = new_need / (new_need + old_need) if new_need else 0
        if new_need:
            share = max(tuning["new_share_min"], min(tuning["new_share_max"], share))
        if target == limit or old_need <= capacity * (1 - share):
            return target, share, old_need
        target = max(limit, round(target - 0.01, 10))


def _derived(item, today, target, kappa, tuning):
    last = _as_date(item.get("last_review_at") or item.get("last_review"))
    stability = item["stability"]
    if not item.get("attempts") and not last:
        return {
            **item, "recall": None, "due_date": "", "next_review_date": "",
            "mastery": None, "decayed_mastery": None, "mastery_semantics": "answer-v1", "revive_stage": 0,
            "is_revived": False, "dormant_days": 0, "next_revive_date": "",
        }
    effective_stability = (stability or 0.1) * kappa
    probability = recall(max(0, (today - last).days), effective_stability) if last else 0
    days = ceil(interval(effective_stability, target))
    due_date = next_review_date(last, days) if last else today.isoformat()
    killed = "已击杀" in (item.get("tag") or "")
    return {
        **item, "recall": probability, "due_date": due_date, "next_review_date": due_date,
        "mastery": item.get("mastery", 0), "decayed_mastery": item.get("mastery", 0),
        "mastery_semantics": "answer-v1",
        "revive_stage": kill_stage(effective_stability, tuning["kill_stage_thresholds_days"]) if killed else 0,
        "is_revived": killed and probability < target,
        "dormant_days": days if killed else 0,
        "next_revive_date": due_date if killed else "",
    }


def _warnings(daily_counts, today, state, old_need, tuning):
    warnings = []
    target, share = state["target_recall"], state["new_share"]
    backlog, capacity = state["backlog"], state["capacity"]["horizon_total"]
    if target == tuning["target_recall_min"] and old_need > 1.2 * capacity * (1 - share):
        warnings.append(("capacity_short", "warn", "练习量跟不上，积压会上升。可以调高周末题量或整理题目。"))
    new_per_day = capacity / _HORIZON * share
    if state["intake_per_day"] > new_per_day:
        warnings.append(("intake_high", "warn",
                         f"近 28 天日均录入 {state['intake_per_day']:.1f} 道，每天约能练 {new_per_day:.1f} 道新题。"))
    last = max((day for day, count in daily_counts.items() if count and day <= today), default=None)
    if last and (today - last).days >= 2:
        warnings.append(("welcome_back", "info",
                         f"欢迎回来。旧题积压 {backlog['old']} 道，今天建议练 {state['suggested_count']} 道。"))
    if backlog["leech"]:
        warnings.append(("leech_pending", "info", f"有 {backlog['leech']} 道题反复答错，可以整理。"))
    if state["pending_in_plans"]:
        warnings.append(("plans_pending", "info",
                         f"已有计划还剩 {state['pending_in_plans']} 题，今天建议再加 {state['suggested_count']} 题。"))
    return [{"code": code, "level": level, "text": text} for code, level, text in warnings]


def build_plan(items, today, tuning, *, daily_counts=None, calibration_samples=(),
               pending_uids=(), pending_count=None, label_bonuses=None, observed_since=None):
    """用所有在用题目计算排期，不受批次筛选条件影响。"""
    today = _as_date(today)
    daily_counts = daily_counts or {}
    pending_uids = frozenset(pending_uids)
    pending_count = len(pending_uids) if pending_count is None else pending_count
    items = [item for item in items if not (item.get("suspended") or item.get("archived"))]
    samples = list(calibration_samples)[-tuning["calibration_window"]:]
    kappa = calibrate(samples, tuning["kappa_min"], tuning["kappa_max"])
    capacity, forecast = _capacity(today, tuning, daily_counts, observed_since)
    horizon_capacity = capacity["horizon_total"]

    future_recalls = []
    recent_intake = 0
    for item in items:
        created = entry_day(item)
        if created and 0 <= (today - created).days < _INTAKE_WINDOW:
            recent_intake += 1
        last = _as_date(item.get("last_review_at") or item.get("last_review"))
        if last:
            ahead = max(0, (today - last).days) + _HORIZON
            future_recalls.append(recall(ahead, (item["stability"] or 0.1) * kappa))
        elif item.get("attempts"):
            future_recalls.append(0)
    intake = recent_intake / _INTAKE_WINDOW
    new_count = len(items) - len(future_recalls)
    target, share, old_need = _target(sorted(future_recalls), new_count, intake, horizon_capacity, tuning)
    annotated = []
    old_count = leech_count = 0
    for item in items:
        derived = _derived(item, today, target, kappa, tuning)
        leech = bool(item.get("wrong_streak", 0) >= tuning["leech_fail_threshold"])
        bonus = label_priority_bonus(item.get("labels") or (), label_bonuses, tuning["label_bonus_cap"])
        value = 0
        if derived["recall"] is not None and derived["recall"] < target:
            value = (target - derived["recall"]) / target
            if leech:
                value *= tuning["leech_value_factor"]
            old_count += 1
        leech_count += leech
        annotated.append({**derived, "is_leech": leech, "_value": value + bonus, "_bonus": bonus})
    new_rate = horizon_capacity / _HORIZON * share - intake
    state = {
        "date": today.isoformat(), "is_weekend": today.weekday() >= 5,
        "suggested_count": max(0, _round(forecast[0]["cap"]) - pending_count),
        "pending_in_plans": pending_count, "capacity": capacity,
        "target_recall": target, "target_range": [tuning["target_recall_min"], tuning["target_recall_max"]],
        "new_share": share, "kappa": kappa, "kappa_samples": len(samples),
        "backlog": {
            "old": old_count, "new": new_count, "leech": leech_count,
            "old_days": old_count / max(0.1, horizon_capacity / _HORIZON * (1 - share)),
            "new_days": new_count / new_rate if new_rate > 0 else None,
        },
        "intake_per_day": intake,
    }
    state["warnings"] = _warnings(daily_counts, today, state, old_need, tuning)
    plan = ReviewPlan(today, tuning, state, annotated, pending_uids, forecast)
    _assign_values(plan)
    return plan


def _assign_values(plan):
    """全量基础顺位只描述题池，不改变受配额约束的批次。"""
    target = plan.state["target_recall"]
    new, review, early = [], [], []
    for item in plan.items:
        probability = item["recall"]
        (new if probability is None else review if probability < target else early).append(item)
    old_order, _ = _rank_old(review, len(review), len(review), plan)
    pools = {
        "new": sort_new(new, plan),
        "review": [item for item, _ in old_order],
        "early": sorted(early, key=lambda item: (item["recall"], item["question_id"])),
    }
    for pool, items in pools.items():
        scale = 30 if pool == "early" else 100
        for rank, item in enumerate(items, 1):
            item.update(value_pool=pool, value_rank=rank,
                        value_score=round(scale * (1 - (rank - 1) / len(items))),
                        value_reason=item_reason(item, plan)["text"],
                        in_plan=item["uid"] in plan.pending_uids)


def _age(item, today):
    created = entry_day(item)
    return max(0, (today - created).days) if created else today.toordinal()


def _wrong_age(item, today):
    last = _as_date(item.get("last_wrong_at"))
    return (today - last).days if last else -1


def _reason(item, kind, plan):
    days = _age(item, plan.today)
    percentage = _round((item["recall"] or 0) * 100)
    target = _round(plan.state["target_recall"] * 100)
    flags = []
    if item["is_leech"]:
        flags.append({"code": "leech", "text": f"连错 {item['wrong_streak']} 次 · 建议整理"})
    if item["_bonus"] > 0:
        flags.append({"code": "label", "text": "标记加成"})
    texts = {
        "new_fresh": "新错题 · 今天录入" if not days else f"新错题 · {days} 天前录入",
        "new_backlog": f"积压新题 · 已等 {days} 天" if entry_day(item) else "积压新题 · 录入日期未记录",
        "relearn": f"{_wrong_age(item, plan.today)} 天前答错 · 记忆预测约 {percentage}%",
        "review": f"记忆预测约 {percentage}% · 低于目标 {target}%",
        "killed_review": f"已击杀第 {item['revive_stage']} 档 · 记忆预测约 {percentage}%",
        "early": f"提前巩固 · 记忆预测约 {percentage}%",
    }
    return {"code": kind, "text": texts[kind], "flags": flags}


def _rank_new(items, plan):
    fresh, backlog = [], []
    for item in items:
        days = _age(item, plan.today)
        bucket = fresh if days <= plan.tuning["fresh_days"] else backlog
        bucket.append((item, days))
    fresh.sort(key=lambda entry: (-entry[0]["_bonus"], entry[1], entry[0]["question_id"]))
    backlog.sort(key=lambda entry: (-entry[0]["_bonus"], -entry[1], entry[0]["question_id"]))
    return [item for item, _ in fresh], [item for item, _ in backlog]


def _new_picks(fresh, backlog, slots):
    fresh_count = min(len(fresh), max(ceil(slots / 2), slots - len(backlog)))
    selected = [(item, "new_fresh") for item in fresh[:fresh_count]]
    selected.extend((item, "new_backlog") for item in backlog[:slots - fresh_count])
    return selected


def sort_new(items, plan):
    fresh, backlog = _rank_new(items, plan)
    selected = []
    for index in range(max(len(fresh), len(backlog))):
        if index < len(fresh):
            selected.append(fresh[index])
        if index < len(backlog):
            selected.append(backlog[index])
    return selected


def item_reason(item, plan):
    if item["recall"] is None:
        kind = "new_fresh" if _age(item, plan.today) <= plan.tuning["fresh_days"] else "new_backlog"
    elif item["recall"] >= plan.state["target_recall"]:
        kind = "early"
    elif 0 <= _wrong_age(item, plan.today) <= 7:
        kind = "relearn"
    else:
        kind = "killed_review" if item["is_revived"] else "review"
    return _reason(item, kind, plan)


def _rank_old(items, limit, relearn_limit, plan):
    by_subject = defaultdict(deque)
    for item in sorted(items, key=lambda row: (-row["_value"], row["question_id"])):
        by_subject[item.get("subject", "")].append(item)
    heap, selected, skipped = [], [], []
    subject_counts = Counter()
    relearn_count = 0

    def push_head(subject):
        if by_subject[subject]:
            item = by_subject[subject][0]
            rank = item["_value"] * plan.tuning["subject_decay"] ** subject_counts[subject]
            heappush(heap, (-rank, item["question_id"], subject))

    for subject in by_subject:
        push_head(subject)
    while heap and len(selected) < limit:
        _, _, subject = heappop(heap)
        item = by_subject[subject].popleft()
        relearn = 0 <= _wrong_age(item, plan.today) <= 7
        if relearn and relearn_count >= relearn_limit:
            skipped.append((item, "relearn"))
        else:
            kind = "relearn" if relearn else "killed_review" if item["is_revived"] else "review"
            selected.append((item, kind))
            relearn_count += relearn
            subject_counts[subject] += 1
        push_head(subject)
    return selected, skipped


def _batch_result(selected, plan, eligible):
    group_items = defaultdict(list)
    for item, kind in selected:
        group_items[item.get("subject", "")].append((item, kind))
    selection, groups = [], []
    composition = dict.fromkeys(_KIND_ORDER, 0)
    target = plan.state["target_recall"]
    for subject, group in group_items.items():
        minutes = 0
        for item, kind in sorted(group, key=lambda pair: _KIND_ORDER[pair[1]]):
            minutes += max(3, _round((item.get("difficulty") or 5) * 1.5))
            source = "due" if item["recall"] is None or item["recall"] < target else "proficiency"
            selection.append({**public_item(item), "group": subject, "kind": kind,
                              "_source": source, "reason": _reason(item, kind, plan)})
            composition[kind] += 1
        groups.append({"subject": subject, "count": len(group), "minutes": minutes})
    return {
        "items": selection, "plan": {**plan.state, "composition": composition},
        "groups": groups, "leech_items": [public_item(item) for item in eligible if item["is_leech"]],
    }


def public_item(item):
    return {
        "value_pool": None, "value_rank": None, "value_score": None, "value_reason": "", "in_plan": False,
        **{key: value for key, value in item.items() if key not in ("_value", "_bonus")},
    }


def plan_batch(plan, count=None, *, eligible_uids=None, exclude_uids=()):
    """在当前筛选结果内按配额、价值和科目编排选题。"""
    count = plan.state["suggested_count"] if count is None else count
    eligible_uids = None if eligible_uids is None else frozenset(eligible_uids)
    excluded = plan.pending_uids.union(exclude_uids)
    eligible = [
        item for item in plan.items
        if item["uid"] not in excluded and (eligible_uids is None or item["uid"] in eligible_uids)
    ]
    if not count:
        return _batch_result([], plan, eligible)
    target = plan.state["target_recall"]
    new, needed, early = [], [], []
    for item in eligible:
        probability = item["recall"]
        (new if probability is None else needed if probability < target else early).append(item)
    # 小批次向上分配新题名额，避免小数部分每天都被舍去。
    rounding = ceil if count <= plan.tuning["weekday_capacity"] else _round
    share_slots = rounding(count * plan.state["new_share"])
    maximum_new_slots = floor(count * plan.tuning["new_share_max"])
    new_slots = min(len(new), share_slots, maximum_new_slots)
    if new and count >= 3:
        new_slots = max(1, new_slots)
    selected, skipped = _rank_old(needed, count - new_slots, _round(count * plan.tuning["relearn_cap"]), plan)
    slots = count - len(selected)
    fresh, backlog = _rank_new(new, plan)
    selected.extend(_new_picks(fresh, backlog, slots))
    early.sort(key=lambda item: (item["recall"], item["question_id"]))
    selected.extend((item, "early") for item in early[:count - len(selected)])
    selected.extend(skipped[:count - len(selected)])
    return _batch_result(selected, plan, eligible)
