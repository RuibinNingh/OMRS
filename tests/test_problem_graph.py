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

    def test_missing_file_and_unknown_projection_remain_removable_without_rewriting_history(self):
        q = self.questions()
        a = self.write(title='丢失的材料', question_ids=q[:2])['problem']
        entry = self.write('add_reflection_entry', question_id=q[0], problem_ids=[a['id']], content_md='先核对区间')
        path = Path(self.vault, self.rows[0]['File_Path'])
        path.rename(path.with_suffix('.away'))
        with problem_store.connect(self.vault, write=True) as db:
            db.execute('INSERT INTO links VALUES (?,?,?)', (a['id'], 'OP-999999', '历史题号'))
        light = problems.graph(self.vault, light=True, preview=a['id'])
        self.assertEqual([item['available'] for item in light['questions']], [False, True, False])
        node = problems.graph(self.vault, light=True, preview='OP-999999')['question']
        self.assertEqual(node['uid'], '历史题号')
        self.assertFalse(node['available'])
        detail = problems.get(self.vault, a['id'])
        self.assertEqual(detail['entries'][0]['id'], entry['entry']['id'])
        self.assertNotIn('content_hash', detail['entries'][0])
        for find in ('questions', 'all'):
            results = problems.graph(self.vault, light=True, find=find, query=self.rows[0]['UID'])['items']
            self.assertFalse(results[0]['available'])
            self.assertNotIn('file_path', results[0])
        self.write('manage_problem_links', items=[{'id': a['id'], 'expected_revision': 1, 'remove': [q[0], 'OP-999999']}])
        self.assertEqual(len(problems.get(self.vault, a['id'])['questions']), 1)
        with self.assertRaisesRegex(ValueError, '无法读取'):
            self.write('manage_problem_links', items=[{'id': a['id'], 'expected_revision': 2, 'add': q[:1]}])

    def test_search_all_titles_description_and_stem_without_answer(self):
        extra = create_question(self.vault, '数学', '几何', 5, question_text=r'求弦长 $\sin 2x$',
                                answer_text='只在答案里', cause='只在错因里')
        free = create_question(self.vault, '数学', '几何', 5, question_text='未关联题')
        a = self.write(title='标题检索', description_md='只在说明里', question_ids=[extra['question_id']])['problem']
        def match(text, scope='all'):
            return problems.graph(self.vault, light=True, find=scope, query=text)['items']
        self.assertEqual(match('检索')[0]['id'], a['id'])
        self.assertEqual(match('只在说明里')[0]['revision'], 1)
        self.assertEqual(match('sin2x')[0]['question_id'], extra['question_id'])
        self.assertEqual(match(extra['uid'])[0]['question_id'], extra['question_id'])
        self.assertFalse(match('只在答案里') + match('只在错因里') + match('未关联题'))
        self.assertEqual(match('未关联题', 'questions')[0]['question_id'], free['question_id'])
        self.assertEqual(problems.search(self.vault, related=True, query='弦长')['items'][0]['id'], a['id'])
        self.assertEqual(problems.search(self.vault, query='弦长')['total'], 0)
        with patch('omrs.problem_search._text', side_effect=AssertionError('浏览时不读题干')):
            self.assertEqual(len(match('', 'questions')), 2)
            self.assertEqual(len(match('', 'problems')), 1)
            self.assertEqual(len(problems.graph(self.vault, light=True)['questions']), 1)

    def test_manage_links_once_audit_receipt_and_history(self):
        q = self.questions()
        a = self.write(title='甲', question_ids=q[:1], status='parked')['problem']
        b = self.write(title='乙')['problem']
        self.write('add_reflection_entry', question_id=q[0], problem_ids=[a['id']], content_md='历史分析')
        before = mastery_rows(self.vault)
        data = {'request_id': 'batch', 'items': [
            {'id': a['id'], 'expected_revision': 1, 'add': q[1:], 'remove': q[:1]},
            {'id': b['id'], 'expected_revision': 1, 'add': q[1:2]}]}
        result = self.write('manage_problem_links', **data)
        self.assertEqual([p['revision'] for p in result['problems']], [2, 2])
        self.assertTrue(self.write('manage_problem_links', **data)['reused'])
        detail = problems.get(self.vault, a['id'])
        self.assertEqual(detail['events'][0]['add'], q[1:])
        self.assertEqual(detail['events'][0]['remove'], q[:1])
        self.assertEqual(detail['entries'][0]['content_md'], '历史分析')
        self.assertEqual(detail['status'], 'parked')
        self.assertEqual(len(detail['events']), 2)
        self.assertEqual({x['question_id'] for x in detail['questions']}, set(q[1:]))
        self.assertEqual(mastery_rows(self.vault), before)
        noop = self.write('manage_problem_links', items=[{'id': b['id'], 'expected_revision': 2, 'add': q[1:2]}])
        self.assertEqual(noop['problems'], [])
        self.assertEqual(problems.get(self.vault, b['id'])['revision'], 2)
        with self.assertRaises(problems.ProblemConflict):
            self.write('manage_problem_links', **{**data, 'items': data['items'][1:]})

    def test_manage_links_checks_whole_batch_first(self):
        q = self.questions()
        a = self.write(title='甲')['problem']
        b = self.write(title='乙', question_ids=q[1:])['problem']
        good = {'id': a['id'], 'expected_revision': 1, 'add': q[:1]}
        other = {'id': b['id'], 'expected_revision': 1, 'remove': q[1:]}
        delete_question(self.vault, self.rows[2]['UID'])
        for invalid in ({**other, 'expected_revision': 2}, {**other, 'add': ['OP-999999']}, good,
                        {**other, 'add': [q[1]]}, {**other, 'remove': [], 'add': q[2:]},
                        {**other, 'remove': ['UID']}, {**other, 'remove': q[1:2] * 2},
                        {**other, 'remove': [f'OP-{i}' for i in range(100)]}):
            with self.assertRaises(ValueError):
                self.write('manage_problem_links', items=[good, invalid])
        for kind in ('agent', 'mcp'):
            with self.assertRaises(ValueError):
                problems.execute(self.vault, 'manage_problem_links', {'request_id': kind, 'items': [good]}, actor={'kind': kind})
        self.assertNotIn('manage_problem_links', problems.ACTIONS)
        self.assertEqual(problems.get(self.vault, a['id'])['revision'], 1)
        with problem_store.connect(self.vault) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM receipts').fetchone()[0], 2)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM events').fetchone()[0], 2)
        self.write('manage_problem_links', items=[good, other])
        self.assertEqual(problems.get(self.vault, b['id'])['questions'], [])
        self.assertEqual(len(problems.get(self.vault, a['id'])['questions']), 1)

    def test_100_differences_in_one_transaction(self):
        q = self.questions()
        with problem_store.connect(self.vault, write=True) as db:
            for i in range(100):
                problem_store.save(db, 'problem', {'id': f'PRB-{i}', 'title': str(i), 'revision': 1,
                                                  'basis': 'user_confirmed', 'description_md': '', 'updated_at': i})
        batch = [{'id': f'PRB-{i}', 'expected_revision': 1, 'add': [q[0]]} for i in range(100)]
        out = self.write('manage_problem_links', items=batch)
        self.assertEqual(len(out['problems']), 100)
        self.assertEqual(problems.graph(self.vault, light=True)['questions'][0]['problem_count'], 100)
