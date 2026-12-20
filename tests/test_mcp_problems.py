"""问题工具的真实权限、审核、CAS与原生回执链。"""
import tempfile
import unittest
from omrs import ai_review, problems, problem_review
from omrs.mcp.keys import create_key, revoke_key
from omrs.agent.tools import build_registry


class ProblemReviewTests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(prefix='problem-review-')
        self.addCleanup(self.t.cleanup)
        self.v = self.t.name
        self.key = create_key(self.v,scopes=['omrs:read','problem:read','problem:write'])

    def propose(self, action, payload, request='proposal'):
        return problem_review.propose(self.v,self.key['key_id'],action,{**payload,'request_id':request},'http://127.0.0.1:9876')

    def test_pending_readback_apply_retry_and_receipt(self):
        op = self.propose('create_problem',{'title':'模型假设','basis':'user_confirmed'})
        self.assertEqual(problems.search(self.v)['total'],0)
        row = ai_review.decide(self.v,op['operation_id'],1,'approve')
        self.assertEqual(row['status'],'applied')
        self.assertEqual(row['result']['problem']['basis'],'ai_hypothesis')
        self.assertEqual(problems.search(self.v)['total'],1)
        self.assertEqual(self.propose('create_problem',{'title':'模型假设','basis':'user_confirmed'})['operation_id'],op['operation_id'])
        self.assertIsNotNone(ai_review._auto_receipt(self.v,row))

    def test_ai_limits_unicode_and_correction_before_review(self):
        title = '错' * 13 + ' 🙂。'
        detail = '注' * 114 + ' $x^2$'
        for data, error in [
                ({'title': title + '！'}, '标题共 17 字，最多 16 字'),
                ({'title': '上下\n两行'}, '只能写一行'),
                ({'title': '上下\u2028两行'}, '只能写一行'),
                ({'title': '   '}, '标题不能为空'),
                ({'title': title, 'description_md': detail + '。'}, '说明共 121 字，最多 120 字')]:
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                self.propose('create_problem', data)
        self.assertEqual(ai_review.counts(self.v)['pending'], 0)
        original = {'title': ' ' * 200 + title + ' ', 'description_md': '  ' + detail + '  '}
        op = self.propose('create_problem', original)
        self.assertEqual(self.propose('create_problem', original)['operation_id'], op['operation_id'])
        with self.assertRaises(problems.ProblemConflict):
            self.propose('create_problem', {'title': title + '！'})
        issue = ai_review.decide(self.v, op['operation_id'], 1, 'approve')['result']['problem']
        self.assertEqual((issue['title'], issue['description_md']), (title, detail))
        target = {'id': issue['id'], 'expected_revision': 1}
        for data in ({'title': title + '！'}, {'description_md': detail + '。'}):
            with self.assertRaisesRegex(ValueError, '最多'):
                self.propose('update_problem', {**target, **data}, 'rewrite')
        op = self.propose('update_problem', {**target, 'description_md': ''}, 'rewrite')
        issue = ai_review.decide(self.v, op['operation_id'], 1, 'approve')['result']['problem']
        self.assertEqual((issue['title'], issue['description_md']), (title, ''))

    def test_only_managed_attachments_are_excluded_from_ai_length(self):
        import base64
        from tests.test_schedule_banner import SVG
        data = {'request_id': 'asset', 'data_base64': base64.b64encode(SVG.encode()).decode()}
        ref = problems.execute(self.v, 'add_problem_asset', data)['asset']['markdown']
        content = '文' * 120
        for extra in (ref + '！', ref.replace('PA-', 'PA-' + 'a'), ref.replace('[]', '[图]'),
                      '![](PA-' + 'a' * 64 + '.png)', '![](https://example.org/image.png)'):
            with self.assertRaisesRegex(ValueError, '最多 120 字'):
                self.propose('create_problem', {'title': '含图问题', 'description_md': content + extra})
        description = content + '\n\n' + ref
        op = self.propose('create_problem', {'title': '含图问题', 'description_md': description})
        issue = ai_review.decide(self.v, op['operation_id'], 1, 'approve')['result']['problem']
        self.assertEqual(issue['description_md'], description)

    def test_human_review_historical_replay_and_partial_update(self):
        from unittest.mock import patch
        long_text = {'title': '旧' * 56, 'description_md': '人' * 320}
        issue = problems.execute(self.v, 'create_problem', {**long_text, 'request_id': 'web'})['problem']
        change = self.propose('update_problem', {'id': issue['id'], 'expected_revision': 1,
                              'status': 'working', 'reason': '用户明确要求'}, 'explicit')
        changed = ai_review.decide(self.v, change['operation_id'], 1, 'approve')['result']['problem']
        self.assertEqual(changed['title'], long_text['title'])
        update = self.propose('update_problem', {'id': issue['id'], 'expected_revision': 2,
                              'description_md': '只改说明'}, 'note')
        changed = ai_review.decide(self.v, update['operation_id'], 1, 'approve')['result']['problem']
        self.assertEqual(changed['title'], long_text['title'])
        op = self.propose('create_problem', {'title': '改前', 'description_md': '短说明'}, 'manual')
        edited = ai_review.update(self.v, op['operation_id'], 1, long_text)
        applied = ai_review.decide(self.v, op['operation_id'], edited['revision'], 'approve')
        self.assertEqual(applied['result']['problem']['description_md'], long_text['description_md'])
        with patch('omrs.problem_writing.prepare', side_effect=lambda vault, tool, data: data):
            old = self.propose('create_problem', long_text, 'legacy')
        self.assertEqual(self.propose('create_problem', long_text, 'legacy')['operation_id'], old['operation_id'])
        applied = ai_review.decide(self.v, old['operation_id'], 1, 'approve')
        self.assertEqual(applied['result']['problem']['title'], long_text['title'])
        self.assertEqual(self.propose('create_problem', long_text, 'legacy')['status'], 'applied')

    def test_scope_revocation_and_manual_conflict(self):
        old = create_key(self.v)
        with self.assertRaises(PermissionError):
            problem_review.propose(self.v,old['key_id'],'create_problem',{'title':'无权','request_id':'old'},'http://127.0.0.1:9876')
        p = problems.execute(self.v,'create_problem',{'title':'人工原文','request_id':'human'})['problem']
        op = self.propose('update_problem',{'id':p['id'],'expected_revision':1,'title':'AI修改'})
        problems.execute(self.v,'update_problem',{'id':p['id'],'expected_revision':1,'title':'人工新文','request_id':'human2'})
        self.assertEqual(ai_review.decide(self.v,op['operation_id'],1,'approve')['status'],'conflict')
        pending = self.propose('create_problem',{'title':'撤权后不能执行'},'revoked')
        revoke_key(self.v,self.key['key_id'])
        self.assertEqual(ai_review.decide(self.v,pending['operation_id'],1,'approve')['status'],'conflict')

    def test_assistant_tools_registered_as_confirm(self):
        r = build_registry()
        for name in problems.ACTIONS:
            self.assertEqual(r.get(name).level,'confirm')
        self.assertEqual(r.get('search_problems').level,'read')

    def test_review_preview_contains_actual_before_and_safe_attachment(self):
        import base64
        from tests.test_schedule_banner import SVG
        p=problems.execute(self.v,'create_problem',{'title':'用户原文','request_id':'preview-original'})['problem']
        op=self.propose('update_problem',{'id':p['id'],'expected_revision':1,'title':'模型新文'},'preview')
        title=next(c for c in op['preview']['changes'] if c['field']=='title')
        self.assertEqual(title['before'],'用户原文')
        asset=self.propose('add_problem_asset',{'data_base64':base64.b64encode(SVG.encode()).decode()},'preview-asset')
        self.assertTrue(asset['preview']['asset']['src'].startswith('data:image/svg+xml;base64,'))

    def test_real_mcp_sdk_and_original_assistant_center_execution(self):
        import asyncio
        import json
        import os
        from unittest.mock import patch
        from mcp.server.auth.provider import AccessToken
        from omrs.mcp.server import build_server
        from omrs.common import save_config
        from omrs.agent import runtime
        token=AccessToken(token=self.key['secret'],client_id=self.key['key_id'],scopes=self.key['scopes'])
        server=build_server(self.v)
        async def call(name,args):
            with patch('omrs.mcp.server.get_access_token',return_value=token):
                result=await server.call_tool(name,args)
            if isinstance(result,tuple):return result[1]
            return json.loads(next(item.text for item in result if getattr(item,'text',None)))
        op=asyncio.run(call('create_problem',{'title':'MCP真实适配','request_id':'sdk'}))
        self.assertEqual(op['status'],'pending_confirmation')
        row=ai_review.decide(self.v,op['operation_id'],1,'approve')
        self.assertEqual(row['status'],'applied')
        pid=row['result']['problem']['id']
        readback=asyncio.run(call('get_problem',{'id':pid}))
        self.assertEqual(readback['title'],'MCP真实适配')
        change=asyncio.run(call('update_problem',{'id':pid,'expected_revision':1,'request_id':'sdk-change','status':'working','reason':'已制定检查流程'}))
        self.assertEqual(ai_review.decide(self.v,change['operation_id'],1,'approve')['status'],'applied')
        save_config(self.v,{'agent_enabled':True})
        rt=runtime.get_runtime(self.v)
        self.addCleanup(lambda:runtime._RUNTIMES.pop(os.path.abspath(self.v),None))
        conv=rt.create_conversation()['id']
        rt.set_permission_mode(conv,'hold',{'kind':'web'})
        run=runtime.Run('run_problem_synthetic',conv,'synthetic',rt.store)
        rt.store.create_run(run.id,conv,'synthetic');rt.runs[run.id]=run
        hooks=runtime.Hooks(rt,run,build_registry())
        tool=build_registry().get('create_problem')
        synthetic={'id':'problem_synthetic_call','name':tool.name,'args':{'title':'助手真实审核链','request_id':'agent-sdk'}}
        for name, args, message in (
            ('create_problem', {'title': '错' * 17}, '标题共 17 字'),
            ('update_problem', {'id': pid, 'expected_revision': 2, 'description_md': '文' * 121}, '说明共 121 字')
        ):
            bad = {**synthetic, 'name': name, 'args': {**args, 'request_id': 'agent-sdk'}}
            error = hooks.before_tool_call(bad, build_registry().get(name))
            self.assertEqual(error['status'], 'error')
            self.assertIn(message, error['error'])
            self.assertIsNone(ai_review.by_identity(self.v, runtime._review_identity(run.id, bad['id'])))
        verdict=hooks.before_tool_call(synthetic,tool)
        self.assertEqual(verdict['status'],'deferred')
        proposed=ai_review.by_identity(self.v,runtime._review_identity(run.id,synthetic['id']))
        final=ai_review.decide(self.v,proposed['operation_id'],1,'approve',{'kind':'web'})
        self.assertEqual(final['status'],'applied')
        self.assertEqual(final['result']['problem']['title'],'助手真实审核链')
        self.assertEqual(final['result']['problem']['basis'],'ai_hypothesis')
        self.assertIsNotNone(ai_review._auto_receipt(self.v,final))


class ProblemTransportTests(unittest.TestCase):
    def test_all_problem_tools_over_real_http_mcp_and_web_review(self):
        import asyncio
        import base64
        import json
        import urllib.request
        from tests.test_mcp_protocol import MCPServerProcess, _session, _json_result, _png
        from omrs.data_repository import mastery_rows
        server=MCPServerProcess()
        try:
            server.start()
            key=create_key(server.vault,scopes=['omrs:read','problem:read','problem:write'])
            qids=[r['question_id'] for r in mastery_rows(server.vault)]
            before=mastery_rows(server.vault)
            def approve(op):
                self.assertEqual(op['status'],'pending_confirmation')
                body=json.dumps({'id':op['operation_id'],'expected_revision':op['revision'],'decision':'approve'}).encode()
                req=urllib.request.Request(f'http://127.0.0.1:{server.web_port}/api/ai-review/decide',data=body,headers={'Content-Type':'application/json'})
                with urllib.request.urlopen(req) as response:row=json.load(response)['item']
                self.assertEqual(row['status'],'applied',row)
                return row['result']
            async def run():
                async with _session(server.mcp_port,server.keys['read']['secret']) as old:
                    names={t.name for t in (await old.list_tools()).tools}
                    self.assertNotIn('search_problems',names)
                    self.assertTrue((await old.call_tool('create_problem',{'title':'无权','request_id':'old'})).isError)
                async with _session(server.mcp_port,key['secret']) as client:
                    async def call(name,**args):
                        result=await client.call_tool(name,args)
                        self.assertFalse(result.isError,result)
                        return _json_result(result)
                    bad = await client.call_tool('create_problem', {'title': '题' * 17, 'request_id': 'create-http'})
                    self.assertTrue(bad.isError)
                    self.assertIn('问题标题共 17 字，最多 16 字', bad.content[0].text)
                    asset=approve(await call('add_problem_asset',data_base64=base64.b64encode(_png()).decode(),request_id='asset-http'))['asset']
                    p=approve(await call('create_problem',title='MCP问题全链路',description_md='## 合成观察\n'+asset['markdown'],request_id='create-http'))['problem']
                    self.assertEqual(p['basis'],'ai_hypothesis')
                    p=approve(await call('link_problem_questions',id=p['id'],expected_revision=1,question_ids=qids,request_id='link-http'))['problem']
                    detail=await call('get_problem',id=p['id'])
                    self.assertEqual(len(detail['questions']),2)
                    self.assertEqual((detail['progress']['killed'],detail['progress']['total'],detail['progress']['suspected_resolved']),(0,2,False))
                    self.assertEqual([q['killed'] for q in detail['questions']],[False,False])
                    p=approve(await call('update_problem',id=p['id'],expected_revision=p['revision'],status='working',reason='人工批准合成分析',description_md='更新后的观察\n'+asset['markdown'],request_id='update-http'))['problem']
                    bad = await client.call_tool('update_problem', {'id': p['id'], 'expected_revision': p['revision'],
                                                 'description_md': '文' * 121, 'request_id': 'too-long'})
                    self.assertTrue(bad.isError)
                    self.assertIn('问题说明共 121 字，最多 120 字', bad.content[0].text)
                    e=approve(await call('add_reflection_entry',question_id=qids[0],content_md='模型推测，待用户确认',problem_ids=[p['id']],request_id='entry-http'))['entry']
                    e=approve(await call('revise_reflection_entry',id=e['id'],expected_revision=1,content_md='修订后仍是模型推测',reason='补充假设',request_id='revise-http'))['entry']
                    self.assertEqual(e['basis'],'ai_hypothesis')
                    self.assertEqual((await call('get_reflections',question_id=qids[0]))['items'][0]['revision'],2)
                    found=await call('search_problems',query='全链路')
                    self.assertEqual(found['total'],1)
                    self.assertEqual(found['items'][0]['progress']['total'],2)
                    p=approve(await call('unlink_problem_questions',id=p['id'],expected_revision=p['revision'],question_ids=[qids[1]],request_id='unlink-http'))['problem']
                    self.assertEqual(len((await call('get_problem',id=p['id']))['questions']),1)
                    self.assertEqual((await call('create_problem',title='MCP问题全链路',description_md='## 合成观察\n'+asset['markdown'],request_id='create-http'))['status'],'applied')
            asyncio.run(run())
            self.assertEqual(mastery_rows(server.vault),before)
        finally:
            server.stop()
