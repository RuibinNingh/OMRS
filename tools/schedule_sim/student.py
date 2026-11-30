"""用反馈概率和分数组合模拟学习者。"""

from dataclasses import dataclass
from datetime import date

from omrs.memory_model import DEFAULT_WEIGHTS, grade_review, initial_memory, recall, update_memory

# FSRS-5 公开默认参数，来源 https://github.com/open-spaced-repetition/fsrs4anki/wiki/The-Algorithm
DEFAULT_FSRS_WEIGHTS = (
    0.40255, 1.18385, 3.173, 15.69105, 7.1949, 0.5345, 1.4604, 0.0046, 1.54575, 0.1192,
    1.01925, 1.9395, 0.11, 0.29605, 2.2698, 0.2315, 2.9898, 0.51655, 0.6621,
)
PROFILES = {
    "fit": (DEFAULT_WEIGHTS, 1.0),
    "faster": (DEFAULT_WEIGHTS, 0.6),
    "default": (DEFAULT_FSRS_WEIGHTS, 1.0),
}


@dataclass(frozen=True)
class Feedback:
    question_id: str
    day: date
    score: int
    correct: bool
    source: str = "due"


class Student:
    def __init__(self, profile):
        self.weights, self.stability_factor = PROFILES[profile]
        self.memory = {}

    def probability(self, question_id, day):
        previous = self.memory.get(question_id)
        if previous is None:
            return None
        last_day, stability, _ = previous
        return recall((day - last_day).days, stability * self.stability_factor)

    def respond(self, question_id, day, draws, source="due"):
        probability = self.probability(question_id, day)
        correctness, grade_draw, score_draw = draws
        if probability is None:
            correct = correctness >= 0.47
            high = grade_draw < 38 / 53
        else:
            correct = correctness < probability
            high = grade_draw < 0.8
        if correct and high:
            score = 10 if score_draw < 0.06 else 7 + int((score_draw - 0.06) / 0.94 * 3)
        elif correct or grade_draw < 0.89:
            score = int(score_draw * 7)
        else:
            score = 7 + int(score_draw * 4)
        return Feedback(question_id, day, score, correct, source)

    def observe(self, feedback):
        question_id, day = feedback.question_id, feedback.day
        grade = grade_review(feedback.score, feedback.correct)
        previous = self.memory.get(question_id)
        if previous is None:
            stability, difficulty = initial_memory(grade, self.weights)
        else:
            last_day, stability, difficulty = previous
            _, stability, difficulty = update_memory(
                stability, difficulty, (day - last_day).days, grade, self.weights
            )
        self.memory[question_id] = (day, stability, difficulty)
