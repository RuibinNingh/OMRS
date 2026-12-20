"""工作台轻量图谱和关联写入。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from omrs import problems, problem_store
from omrs.creation import create_question
from omrs.data_repository import mastery_rows
from omrs.question_ops import suspend_question, delete_question


class ProblemGraphTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='omrs-atlas-')
        self.addCleanup(tmp.cleanup)
        self.vault = tmp.name
        self.count = 0

    def write(self, action='create_problem', **values):
        self.count += 1
        values.setdefault('request_id', f'graph-test-{self.count}')
        return problems.execute(self.vault, action, values)

    def questions(self):
        for stem in ('函数区间', '比较端点', '相似比'):
            create_question(self.vault, '数学', '合成题', 5, question_text=stem)
        self.rows = mastery_rows(self.vault)
        return [r['question_id'] for r in self.rows]

    def test_empty_read_is_side_effect_free(self):
        self.assertEqual(problems.graph(self.vault, light=True)['total'], 0)
        self.assertFalse(Path(problem_store.path(self.vault)).exists())

    def test_light_read_without_history(self):
        q = self.questions()
        self.write(title='孤立')
        a = self.write(title='甲', question_ids=q)['problem']
        self.write(title='乙', question_ids=q[:1])
        c = self.write(title='丙', question_ids=q)['problem']
        self.write('manage_problems', operation='trash', items=[{'id': c['id'], 'expected_revision': 1}])
        suspend_question(self.vault, self.rows[0]['UID'])
        delete_question(self.vault, self.rows[2]['UID'])
        before = mastery_rows(self.vault)
        with patch('omrs.problem_progress.attach', side_effect=AssertionError('不应读取成绩')):
            graph = problems.graph(self.vault, light=True)
            self.assertEqual((graph['total'], len(graph['links'])), (3, 4))
            self.assertEqual({v['title'] for v in graph['problems']}, {'孤立', '甲', '乙'})
            self.assertTrue(all('status' not in v and 'progress' not in v for v in graph['problems']))
            nodes = {v['question_id']: v for v in graph['questions']}
            self.assertTrue(nodes[q[0]]['available'])
            self.assertFalse(nodes[q[2]]['available'])
            self.assertEqual(nodes[q[0]]['problem_count'], 2)
            self.assertEqual(nodes[q[1]]['problem_count'], 1)
            self.assertNotIn('killed', nodes[q[0]])
            self.assertEqual(problems.graph(self.vault, light=True, query='甲')['questions'][0]['problem_count'], 2)
        self.assertEqual(mastery_rows(self.vault), before)
        self.assertIn('progress', problems.graph(self.vault)['problems'][0])
        self.assertEqual(problems.get(self.vault, a['id'])['revision'], 1)

    def test_latest_500(self):
        with problem_store.connect(self.vault, write=True) as db:
            for i in range(501):
                problem_store.save(db, 'problem', {'id': f'PRB-{i}', 'title': str(i), 'revision': 1,
                                                  'description_md': '', 'updated_at': i})
        data = problems.graph(self.vault, light=True)
        self.assertEqual((data['total'], len(data['problems']), data['truncated']), (501, 500, True))
        self.assertEqual([p['id'] for p in data['problems']], [f'PRB-{i}' for i in range(500, 0, -1)])

    def test_local_keeps_complete_counts_and_induced_edges(self):
        q = self.questions()
        a = self.write(title='甲', question_ids=q[:2])['problem']['id']
        b = self.write(title='乙', question_ids=q[1:])['problem']['id']
        isolated = self.write(title='孤立')['problem']['id']
        local = problems.graph(self.vault, light=True, center=a)
        self.assertEqual({p['id']: p['question_count'] for p in local['problems']}, {a: 2, b: 2})
        self.assertEqual({tuple(e) for e in local['links']}, {(a, q[0]), (a, q[1]), (b, q[1])})
        for center, depth, problems_count, question_count in (
            (a, 1, 1, 2), (q[1], 1, 2, 1), (q[1], 2, 2, 3), (isolated, 2, 1, 0)
        ):
            data = problems.graph(self.vault, light=True, center=center, depth=depth)
            self.assertEqual((len(data['problems']), len(data['questions'])), (problems_count, question_count))
            self.assertFalse(data['truncated'])
        with self.assertRaises(ValueError):
            problems.graph(self.vault, light=True, center='missing')
        with self.assertRaises(ValueError):
            problems.graph(self.vault, light=True, center=a, depth=3)

    def test_preview_only_fetches_neighbors_and_description(self):
        q = self.questions()
        a = self.write(title='区间', description_md='先找端点', question_ids=q)['problem']
        self.write(title='顶点', question_ids=q[1:2])
        with patch('omrs.problem_progress.attach', side_effect=AssertionError('不应读取成绩')), \
                patch('omrs.problems._entries', side_effect=AssertionError('不应读取错因')):
            issue = problems.graph(self.vault, light=True, preview=a['id'])
            self.assertEqual(issue['problem']['description_md'], '先找端点')
            self.assertNotIn('status', issue['problem'])
            self.assertEqual([v['question_id'] for v in issue['questions']], q)
            paper = problems.graph(self.vault, light=True, preview=q[1])
            self.assertEqual(paper['question']['problem_count'], 2)
            self.assertEqual({v['title'] for v in paper['problems']}, {'区间', '顶点'})
            self.assertTrue(all(v['revision'] == 1 for v in paper['problems']))
        self.write('manage_problems', operation='trash', items=[{'id': a['id'], 'expected_revision': 1}])
        for identity in (a['id'], q[0]):
            with self.assertRaises(ValueError):
                problems.graph(self.vault, light=True, preview=identity)
        self.assertEqual(len(problems.graph(self.vault, light=True, preview=q[1])['problems']), 1)
