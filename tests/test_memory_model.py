import datetime
import math
import unittest

from omrs import memory_model as memory


class MemoryModelTests(unittest.TestCase):
    def test_spec_reference_sequences(self):
        cases = [
            ([(0, 8, True), (26, 9, True)],
             [(None, 20.5610, 5.2824), (.8782, 120.9347, 5.2730)]),
            ([(0, 2, False), (3, 5, True), (13, 8, True)],
             [(None, 1.0347, 7.1949), (.7715, 3.2398, 7.6297), (.7616, 27.4201, 7.6095)]),
            ([(0, 10, True), (40, 3, False), (43, 7, True)],
             [(None, 60.0, 3.2245), (.9299, 11.3611, 5.4133), (.9704, 24.84, 5.4032)]),
            ([(0, 2, False), (0, 8, True)],
             [(None, 1.0347, 7.1949), (1.0, 1.4567, 7.1766)]),
        ]
        for reviews, expected in cases:
            with self.subTest(reviews=reviews):
                previous_day = None
                for (day, score, correct), values in zip(reviews, expected):
                    grade = memory.grade_review(score, correct)
                    if previous_day is None:
                        stability, difficulty = memory.initial_memory(grade)
                        pre_recall = None
                    else:
                        pre_recall, stability, difficulty = memory.update_memory(
                            stability, difficulty, day - previous_day, grade,
                        )
                    self.assertEqual(
                        (None if pre_recall is None else round(pre_recall, 4),
                         round(stability, 4), round(difficulty, 4)),
                        values,
                    )
                    previous_day = day

    def test_grade_boundaries(self):
        self.assertEqual([memory.grade_review(score, True) for score in (6, 7, 9, 10)], [2, 3, 3, 4])
        self.assertEqual([memory.grade_review(score, False) for score in (6, 7, 9, 10)], [1, 1, 1, 1])
        self.assertEqual([memory.grade_review(score, True, 9, 11) for score in (6, 7, 9, 10)], [2, 2, 3, 3])

    def test_intervals_and_difficulty(self):
        for grade, expected in enumerate((7.1949, 6.4883, 5.2824, 3.2245), 1):
            self.assertAlmostEqual(memory.initial_difficulty(grade), expected, places=4)
        for stability, expected in ((20.561, [68.18, 49.31, 33.67, 20.56, 15.91]),
                                    (1.0347, [3.43, 2.48, 1.69, 1.03, .8])):
            targets = (.75, .8, .85, .9, .92)
            self.assertEqual([round(memory.interval(stability, r), 2) for r in targets], expected)
            for target in targets:
                self.assertAlmostEqual(memory.recall(memory.interval(stability, target), stability), target)

    def test_calibration_and_its_boundaries(self):
        for kappa, expected in ((.5, [.8250, .4685, .2171]), (2, [.9461, .7276, .4064])):
            results = [round(memory.recall(memory.interval(1, value), kappa), 4) for value in (.9, .6, .3)]
            self.assertEqual(results, expected)
        self.assertEqual(memory.calibrate([(.9, False)] * 29), 1)
        self.assertEqual(memory.calibrate([(1, True)] * 30), 1)
        self.assertEqual(memory.calibrate([(.5, False)] * 30), .4)
        self.assertEqual(memory.calibrate([(.5, True)] * 30), 2.5)

    def test_stability_and_dates_are_bounded(self):
        weights = [*memory.DEFAULT_WEIGHTS]
        weights[:4] = [.001, .01, 1e6, 1e12]
        self.assertEqual(memory.initial_memory(1, weights)[0], .1)
        self.assertEqual(memory.initial_memory(4, weights)[0], 36500)
        self.assertEqual(memory.update_memory(36500, 1, 1, 4, weights)[1], 36500)
        self.assertEqual(memory.update_memory(.1, 10, 0, 1, weights)[1], .1)
        self.assertEqual([memory.kill_stage(stability) for stability in (0, 14, 45, 90, 150)], [1, 2, 3, 4, 5])
        self.assertEqual(memory.next_review_date(datetime.date(9999, 12, 30), 50), '9999-12-31')
        self.assertEqual(memory.next_review_date("1970/1/1", math.ceil(memory.interval(1, .9))), "1970-01-02")
