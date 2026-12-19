"""问题击杀进度、疑似解决与重要程度：读时派生，不写问题库或学习状态。"""
import datetime
import sqlite3
import tempfile
import unittest
from pathlib import Path

from omrs import problems
from omrs import problem_progress as progress
from omrs.common import business_today
from omrs.creation import create_question
from omrs.data_repository import mastery_rows
from omrs.feedback import process_feedback
from omrs.question_ops import suspend_question, delete_question


class ProgressRuleTests(unittest.TestCase):
    def state(self, killed=False, available=True, wrong=0, error=0.0, weight=0.0, leech=False):
        return {'uid': 'x', 'killed': killed, 'available': available, 'wrong_30d': wrong,
                'error': error, 'weight': weight, 'leech': leech}

    def test_answer_weighting(self):
        self.assertEqual(progress.answer_weight(0), 1.0)
        self.assertAlmostEqual(progress.answer_weight(progress.HALF_LIFE_DAYS), 0.5)
        self.assertEqual(progress.answer_weight(-3), 1.0)
        self.assertEqual(progress.badness(9, False, 7), 1.0)
        self.assertEqual(progress.badness(6, True, 7), progress.SOFT_BADNESS)
        self.assertEqual(progress.badness(7, True, 7), 0.0)

    def test_importance_score_examples(self):
        w = progress.answer_weight
        self.assertEqual(progress.importance_score(0, 0, 3, 3), 30)  # 新问题、全未击杀、无作答
        self.assertEqual(progress.importance(30), 'low')
        one = w(1)
        self.assertEqual(progress.importance(progress.importance_score(one, one, 1, 1)), 'medium')
        week = w(0) + w(2) + w(5)
        self.assertEqual(progress.importance(progress.importance_score(week, week, 1, 1)), 'high')
        self.assertEqual(progress.importance(progress.importance_score(0, 2, 1, 3)), 'low')  # 两题高分击杀
        old = w(45)
        self.assertEqual(progress.importance(progress.importance_score(old, old, 1, 1)), 'low')
        self.assertEqual(progress.importance_score(0, 0, 0, 0), 10)
        self.assertEqual(progress.importance_score(0, 0, 1, 3, leech=True), progress.HIGH_SCORE)
        self.assertLess(progress.importance_score(week, week, 1, 1), 100)
        self.assertEqual((progress.importance(60), progress.importance(59), progress.importance(35), progress.importance(34)),
                         ('high', 'medium', 'medium', 'low'))

    def test_summary_branches(self):
        states = {'a': self.state(True, weight=1), 'b': self.state(False, wrong=1, error=1, weight=1),
                  'c': self.state(False, available=False, error=9, weight=9, leech=True), 'd': self.state(True)}
        value = progress.summarize('working', ['a', 'b', 'c'], states)
        self.assertEqual(value, {'killed': 1, 'total': 2, 'suspected_resolved': False, 'wrong_30d': 1,
                                 'score': progress.importance_score(1, 2, 1, 2), 'importance': 'medium'})
        done = progress.summarize('working', ['a', 'd', 'c', 'missing'], states)
        self.assertEqual((done['killed'], done['total'], done['suspected_resolved'], done['score'], done['importance']), (2, 2, True, None, None))
        empty = progress.summarize('analyzing', ['c'], states)
        self.assertEqual((empty['total'], empty['suspected_resolved'], empty['importance']), (0, False, 'low'))
        self.assertIsNone(progress.summarize('parked', ['b'], states)['importance'])
        self.assertIsNone(progress.summarize('resolved', [], states)['score'])
        self.assertTrue(progress.summarize('resolved', ['a'], states)['suspected_resolved'])
        states['b']['leech'] = True
        self.assertEqual(progress.summarize('working', ['a', 'b'], states)['importance'], 'high')


class ProblemProgressTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='problem-progress-')
        self.addCleanup(self.tmp.cleanup)
        self.vault = self.tmp.name
        for n in range(3):
            create_question(self.vault, '数学', '合成材料', 5, question_text=f'进度题{n}')
        rows = mastery_rows(self.vault)
        self.q = [r['question_id'] for r in rows]
        self.uid = {r['question_id']: r['UID'] for r in rows}
        self.n = 0

    def write(self, action, **data):
        self.n += 1
        data.setdefault('request_id', f'progress-{self.n}')
        return problems.execute(self.vault, action, data)

    def feedback(self, qid, correct, score=9):
        process_feedback(self.vault, [{'question_id': qid, 'sub_score': score, 'is_correct': correct}])

    def events(self):
        with sqlite3.connect(Path(self.vault) / '错题/.omrs/problems.db') as db:
            return db.execute('SELECT COUNT(*) FROM events').fetchone()[0]

    def test_kill_progress_suspected_and_revert(self):
        p = self.write('create_problem', title='变号', question_ids=self.q)['problem']
        start = problems.get(self.vault, p['id'])['progress']
        self.assertEqual((start['killed'], start['total'], start['score'], start['importance']), (0, 3, 30, 'low'))
        self.feedback(self.q[0], True)
        self.feedback(self.q[1], True)
        detail = problems.get(self.vault, p['id'])
        self.assertEqual((detail['progress']['killed'], detail['progress']['total']), (2, 3))
        self.assertFalse(detail['progress']['suspected_resolved'])
        self.assertEqual({q['question_id']: q['killed'] for q in detail['questions']}, {self.q[0]: True, self.q[1]: True, self.q[2]: False})
        events, revision = self.events(), detail['revision']
        self.feedback(self.q[2], True)
        done = problems.get(self.vault, p['id'])
        self.assertTrue(done['progress']['suspected_resolved'])
        self.assertIsNone(done['progress']['importance'])
        self.assertEqual((done['status'], done['revision'], self.events()), ('analyzing', revision, events))
        self.assertTrue(problems.search(self.vault)['items'][0]['progress']['suspected_resolved'])
        self.feedback(self.q[2], False, 3)
        back = problems.get(self.vault, p['id'])['progress']
        self.assertFalse(back['suspected_resolved'])
        self.assertEqual((back['killed'], back['wrong_30d'], back['importance']), (2, 1, 'medium'))
        self.feedback(self.q[2], False, 2)
        two = problems.get(self.vault, p['id'])['progress']
        self.assertEqual(two['importance'], 'medium')
        self.assertGreater(two['score'], back['score'])
        self.feedback(self.q[2], False, 2)  # 连错达顽固阈值，至少「重要」
        self.assertEqual(problems.get(self.vault, p['id'])['progress']['importance'], 'high')

    def test_history_weighting_and_soft_correct(self):
        p = self.write('create_problem', title='权重', question_ids=[self.q[0]])['problem']
        base = problems.get(self.vault, p['id'])['progress']['score']
        self.feedback(self.q[0], True, 5)  # 答对但未达高分：磨合中，算半错
        soft = problems.get(self.vault, p['id'])['progress']
        self.assertFalse(soft['suspected_resolved'])
        self.assertGreater(soft['score'], base)
        self.assertEqual(soft['wrong_30d'], 0)
        self.feedback(self.q[0], False, 2)
        today = business_today()
        later = today + datetime.timedelta(days=progress.HALF_LIFE_DAYS * 3)
        fresh = progress.question_states(self.vault, [self.q[0]], today)[self.q[0]]
        aged = progress.question_states(self.vault, [self.q[0]], later)[self.q[0]]
        self.assertAlmostEqual(fresh['error'], 1 + progress.SOFT_BADNESS)
        self.assertAlmostEqual(aged['error'], fresh['error'] / 8)
        gone = progress.question_states(self.vault, [self.q[0]], today + datetime.timedelta(days=progress.HISTORY_DAYS))[self.q[0]]
        self.assertEqual((gone['error'], gone['weight']), (0.0, 0.0))

    def test_unavailable_questions_leave_denominator(self):
        p = self.write('create_problem', title='停用', question_ids=self.q[:2])['problem']
        self.feedback(self.q[0], True)
        suspend_question(self.vault, self.uid[self.q[1]])
        value = problems.get(self.vault, p['id'])['progress']
        self.assertEqual((value['killed'], value['total'], value['suspected_resolved']), (1, 1, True))
        suspend_question(self.vault, self.uid[self.q[0]])
        value = problems.get(self.vault, p['id'])['progress']
        self.assertEqual((value['total'], value['suspected_resolved'], value['importance']), (0, False, 'low'))
        q = self.write('create_problem', title='归档', question_ids=[self.q[2]])['problem']
        delete_question(self.vault, self.uid[self.q[2]])
        self.assertEqual(problems.get(self.vault, q['id'])['progress']['total'], 0)

    def test_wrong_count_window(self):
        p = self.write('create_problem', title='窗口', question_ids=[self.q[0]])['problem']
        self.feedback(self.q[0], False, 2)
        today = business_today()
        later = today + datetime.timedelta(days=progress.WINDOW_DAYS)
        self.assertEqual(progress.question_states(self.vault, [self.q[0]], today)[self.q[0]]['wrong_30d'], 1)
        self.assertEqual(progress.question_states(self.vault, [self.q[0]], later - datetime.timedelta(days=1))[self.q[0]]['wrong_30d'], 1)
        self.assertEqual(progress.question_states(self.vault, [self.q[0]], later)[self.q[0]]['wrong_30d'], 0)
        self.assertEqual(problems.get(self.vault, p['id'])['progress']['wrong_30d'], 1)

    def test_graph_model(self):
        self.assertEqual(problems.graph(self.vault), {'problems': [], 'questions': [], 'links': [], 'total': 0, 'truncated': False})
        self.assertFalse((Path(self.vault) / '错题/.omrs/problems.db').exists())
        a = self.write('create_problem', title='符号', question_ids=self.q[:2])['problem']
        b = self.write('create_problem', title='端点', question_ids=self.q[1:])['problem']
        c = self.write('create_problem', title='已删除', question_ids=[self.q[0]])['problem']
        self.write('manage_problems', operation='trash', items=[{'id': c['id'], 'expected_revision': c['revision']}])
        self.feedback(self.q[1], True)
        data = problems.graph(self.vault)
        self.assertEqual({p['id'] for p in data['problems']}, {a['id'], b['id']})
        self.assertEqual(len(data['questions']), 3)
        self.assertEqual(sorted(map(tuple, data['links'])), sorted([(a['id'], self.q[0]), (a['id'], self.q[1]), (b['id'], self.q[1]), (b['id'], self.q[2])]))
        shared = next(q for q in data['questions'] if q['question_id'] == self.q[1])
        self.assertEqual((shared['killed'], shared['available'], shared['uid']), (True, True, self.uid[self.q[1]]))
        self.assertEqual([p['id'] for p in problems.graph(self.vault, query='端点')['problems']], [b['id']])
        self.assertEqual(problems.graph(self.vault, status='resolved')['problems'], [])
        with self.assertRaises(ValueError):
            problems.graph(self.vault, status='bogus')

    def test_graph_truncates(self):
        original = problems.GRAPH_LIMIT
        problems.GRAPH_LIMIT = 2
        self.addCleanup(setattr, problems, 'GRAPH_LIMIT', original)
        for n in range(3):
            self.write('create_problem', title=f'P{n}')
        data = problems.graph(self.vault)
        self.assertEqual((len(data['problems']), data['total'], data['truncated']), (2, 3, True))


if __name__ == '__main__':
    unittest.main()
