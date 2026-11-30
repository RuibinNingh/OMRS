"""用合成题库比较双层调度与冻结的 v2.16.0。"""

import argparse
import json
import math
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
import random
from statistics import mean
import sys

if __package__ in ("", None):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from omrs.common import DEFAULT_TUNING
from omrs.planner import build_plan, plan_batch
from omrs import scheduling
from tools.schedule_sim import legacy_policy
from tools.schedule_sim.student import PROFILES, Student
from tools.schedule_sim.synthetic import SCENARIOS, calendar, incoming, make_snapshot


ACCEPTANCE = {
    ("fit", "weekend_random"): {
        "new_share": (0.35, None), "backlog_left": (None, 15),
        "inflow_unseen": (None, 17), "fresh_wait_p90": (None, 3),
        "retained_ratio": (1.5, None), "early_ratio": (None, 0.05),
    },
    ("fit", "weekend_busy"): {"first_warning_day": (None, 21), "retained_ratio": (1.3, None)},
    ("fit", "weekend_full"): {"backlog_left": (0, 0), "inflow_unseen": (None, 5)},
    ("faster", "weekend_random"): {"kappa_end": (0.5, 0.7), "retained_ratio": (1.3, None)},
    ("default", "weekend_random"): {"retained_ratio": (1.1, None)},
}


class ReviewState:
    def __init__(self, questions, history, profile, adaptive):
        self.questions = {item["question_id"]: item for item in questions}
        self.student = Student(profile)
        self.adaptive = adaptive
        self.mastery = {}
        self.wrong_streaks = {}
        self.calibration = []
        self.daily_counts = Counter()
        for feedback in history:
            self.observe(feedback)

    def observe(self, feedback):
        question_id, day = feedback.question_id, feedback.day
        self.daily_counts[day] += 1
        self.student.observe(feedback)
        question = self.questions.get(question_id, {})
        previous = self.mastery.get(question_id, {})
        record = {"review_date": day.isoformat(), "sub_score": feedback.score,
                  "is_correct": feedback.correct, "source": feedback.source}
        transition = scheduling.transition_review if self.adaptive else legacy_policy.transition_review
        tuning = DEFAULT_TUNING if self.adaptive else legacy_policy.DEFAULT_TUNING
        result, tag, _ = transition({"current_tag": previous.get("tag", question.get("tag", ""))},
                                    previous, record, tuning)
        self.mastery[question_id] = {**result, "tag": tag}
        self.wrong_streaks[question_id] = 0 if feedback.correct else self.wrong_streaks.get(question_id, 0) + 1
        if result.get("pre_recall") is not None:
            self.calibration.append((result["pre_recall"], feedback.correct))

    def recommend(self, day, count):
        if not self.adaptive:
            return legacy_policy.recommend(self.questions.values(), self.mastery, self.wrong_streaks, day, count), {}
        items = [{"stability": None, **item, **self.mastery.get(question_id, {})}
                 for question_id, item in self.questions.items()]
        plan = build_plan(items, day, DEFAULT_TUNING, daily_counts=self.daily_counts,
                          calibration_samples=self.calibration, observed_since=min(self.daily_counts, default=day))
        batch = plan_batch(plan, count)
        return [(item, item.get("_source", "due")) for item in batch["items"]], batch["plan"]


def _p90(values):
    return sorted(values)[math.ceil(len(values) * 0.9) - 1] if values else None


def run(snapshot, profile, scenario, seed, days=56, *, adaptive=True):
    state = ReviewState(snapshot.questions, snapshot.feedbacks, profile, adaptive)
    initial = state.questions.keys() - state.mastery.keys()
    generated_ids = set()
    fresh_waits, shares = [], []
    early_reviews = total_reviews = 0
    warning_day = None
    intake = random.Random(seed ^ 0xAC5C)
    draws = random.Random(seed ^ 0x6070)
    for offset, (day, available) in enumerate(calendar(snapshot.start, days, seed, scenario)):
        added = incoming(day, offset, intake)
        state.questions.update((item["question_id"], item) for item in added)
        generated_ids.update(item["question_id"] for item in added)
        candidates, plan = state.recommend(day, available)
        if warning_day is None and any(warning["code"] in ("capacity_short", "intake_high")
                                       for warning in plan.get("warnings", ())):
            warning_day = offset + 1
        new_count = 0
        # 两种策略每天使用同一组每题随机数。改变策略仅改变练习的题目及练前状态。
        sample = {question_id: tuple(draws.random() for _ in range(3)) for question_id in state.questions}
        for item, source in candidates:
            question_id = item["question_id"]
            pre_recall = state.student.probability(question_id, day)
            if pre_recall is None:
                if question_id in generated_ids:
                    fresh_waits.append((day - state.questions[question_id]["entry_date"]).days)
                new_count += 1
            elif pre_recall > 0.95:
                early_reviews += 1
            total_reviews += 1
            feedback = state.student.respond(question_id, day, sample[question_id], source)
            state.observe(feedback)
        if candidates:
            shares.append(new_count / len(candidates))
    end = snapshot.start + timedelta(days=days)
    _, final_plan = state.recommend(end, 0)
    return {
        "new_share": mean(shares) if shares else 0,
        "backlog_left": len(initial - state.mastery.keys()),
        "inflow_unseen": len(generated_ids - state.mastery.keys()),
        "fresh_wait_p90": _p90(fresh_waits),
        "retained": sum((state.student.probability(qid, end) or 0) >= 0.7 for qid in state.questions),
        "early_ratio": early_reviews / total_reviews if total_reviews else 0,
        "kappa_end": final_plan.get("kappa"),
        "first_warning_day": warning_day,
    }


def _mean_metrics(rows):
    return {key: mean(row[key] for row in rows) if all(row[key] is not None for row in rows) else None
            for key in rows[0]}


def evaluate(start_seed, seed_count, days, profiles, scenarios, snapshot=None):
    for profile in profiles:
        for scenario in scenarios:
            legacy_rounds, adaptive_rounds = [], []
            for seed in range(start_seed, start_seed + seed_count):
                data = snapshot if snapshot is not None else make_snapshot(seed, profile)
                legacy_rounds.append(run(data, profile, scenario, seed, days, adaptive=False))
                adaptive_rounds.append(run(data, profile, scenario, seed, days))
            legacy, adaptive = _mean_metrics(legacy_rounds), _mean_metrics(adaptive_rounds)
            adaptive["retained_ratio"] = adaptive["retained"] / legacy["retained"] if legacy["retained"] else None
            yield profile, scenario, legacy, adaptive


def check_metrics(profile, scenario, metrics):
    checks = []
    for name, (minimum, maximum) in ACCEPTANCE.get((profile, scenario), {}).items():
        actual = metrics[name]
        passed = (actual is not None and (minimum is None or actual >= minimum)
                  and (maximum is None or actual <= maximum))
        checks.append({"name": name, "actual": actual, "min": minimum, "max": maximum, "passed": passed})
    return checks


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="逐项检查规格约定的阈值")
    parser.add_argument("--snapshot", type=Path, help="隔离副本导出的 stats.json 和 commits.json 目录")
    parser.add_argument("--seed", type=int, default=7, help="首个随机种子，后续种子按整数递增")
    parser.add_argument("--seeds", type=int, default=8, help="每组重复次数")
    parser.add_argument("--days", type=int, default=56, help="模拟天数")
    parser.add_argument("--student", choices=PROFILES, action="append")
    parser.add_argument("--scenario", choices=SCENARIOS, action="append")
    args = parser.parse_args(argv)
    if args.days < 1 or args.seeds < 1:
        parser.error("模拟天数和种子数至少为 1")
    if args.check and (args.seed != 7 or args.days != 56 or args.seeds != 8 or args.student or args.scenario):
        parser.error("验收固定使用默认种子、轮数、天数和场景")
    snapshot = None
    if args.snapshot is not None:
        from tools.schedule_sim.snapshot import load_snapshot
        snapshot = load_snapshot(args.snapshot)
    passed = True
    for profile, scenario, legacy, adaptive in evaluate(
        args.seed, args.seeds, args.days, args.student or PROFILES, args.scenario or SCENARIOS, snapshot
    ):
        print(json.dumps({"student": profile, "scenario": scenario, "legacy": legacy, "adaptive": adaptive},
                         ensure_ascii=False, sort_keys=True), flush=True)
        if args.check:
            for check in check_metrics(profile, scenario, adaptive):
                print(json.dumps(check, ensure_ascii=False, sort_keys=True), flush=True)
                passed &= check["passed"]
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
