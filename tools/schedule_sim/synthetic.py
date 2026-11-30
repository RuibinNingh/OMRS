"""按双层调度规格生成可重复的合成题库、反馈与练习日历。"""

import heapq
import random
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from tools.schedule_sim.student import Student

START = date(2026, 11, 30)
SUBJECTS = {"数学": 180, "物理": 100, "化学": 57, "生物": 23, "政治": 20,
            "历史": 5, "道法": 3, "地理": 2}
UNSEEN = {"数学": 71, "物理": 60, "化学": 22, "生物": 2}
SCENARIOS = ("weekend_random", "weekend_busy", "weekend_full")


@dataclass(frozen=True)
class Snapshot:
    start: date
    questions: tuple
    feedbacks: tuple


def question(question_id, subject, day):
    return {"question_id": question_id, "uid": question_id, "subject": subject,
            "category": "模拟题型", "entry_date": day, "tag": "#状态/待攻克", "labels": []}


def _unseen_age(rank, count):
    points = ((0, 1), (0.1, 5), (0.5, 43), (0.9, 86), (1, 95))
    percentile = rank / (count - 1)
    for (left, younger), (right, older) in zip(points, points[1:]):
        if percentile <= right:
            return round(younger + (older - younger) * (percentile - left) / (right - left))
    return points[-1][1]


def _practice_history(first_practices, student, generator):
    feedbacks, queue = [], []
    repeats = 0
    history_days = 95
    for offset in range(history_days):
        day = START - timedelta(days=history_days - offset)
        for question_id in first_practices.get(day, ()):
            _practice(day, question_id, student, generator, feedbacks, queue)
        # 后半段在用题逐渐增多，为复习旧题分配更多名额。
        repeat_target = round(455 * ((offset + 1) / history_days) ** 1.5)
        while queue and queue[0][0] <= day and repeats < repeat_target:
            _, question_id = heapq.heappop(queue)
            _practice(day, question_id, student, generator, feedbacks, queue)
            repeats += 1
    return tuple(feedbacks)


def _practice(day, question_id, student, generator, feedbacks, queue):
    feedback = student.respond(question_id, day, [generator.random() for _ in range(3)])
    student.observe(feedback)
    feedbacks.append(feedback)
    median = 10 if not feedback.correct else 26 if feedback.score >= 7 else 14
    gap = max(1, round(generator.lognormvariate(0, 0.55) * median))
    heapq.heappush(queue, (day + timedelta(days=gap), question_id))


def make_snapshot(seed=7, profile="fit"):
    generator = random.Random(seed)
    student = Student(profile)
    ages = [_unseen_age(rank, 155) for rank in range(155)]
    generator.shuffle(ages)
    questions, first_practices = [], defaultdict(list)
    for subject, amount in SUBJECTS.items():
        for index in range(amount):
            question_id = f"Q{len(questions) + 1:04d}"
            if index < UNSEEN.get(subject, 0):
                entry_date = START - timedelta(days=ages.pop())
            else:
                first_day = START - timedelta(days=95 - generator.randrange(75))
                entry_date = max(START - timedelta(days=95), first_day - timedelta(days=generator.randrange(10)))
                first_practices[first_day].append(question_id)
            questions.append(question(question_id, subject, entry_date))
    return Snapshot(START, tuple(questions), _practice_history(first_practices, student, generator))


def calendar(start, days, seed, scenario):
    generator = random.Random(seed)
    for offset in range(days):
        day = start + timedelta(days=offset)
        if day.weekday() < 5:
            yield day, 10
        elif scenario == "weekend_busy":
            yield day, 0
        elif scenario == "weekend_full":
            yield day, 30
        else:
            yield day, generator.randint(20, 30) if generator.random() < 0.7 else 0


def incoming(day, offset, generator):
    subjects = generator.choices(list(SUBJECTS), weights=SUBJECTS.values(), k=3)
    return tuple(question(f"N{offset:03d}-{index}", subject, day)
                 for index, subject in enumerate(subjects))
