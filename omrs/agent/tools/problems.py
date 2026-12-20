"""助手问题工具；写工具交给原运行的统一确认链。"""
import base64

from ... import drafts, problem_assets, problems, problem_review, problem_writing

S = {'type': 'string'}
STRINGS = {'type': 'array', 'items': S, 'maxItems': 100}
STATUS = {'type': 'string', 'enum': list(problems.STATUSES)}
TEXT_FIELDS = {'title': {**S, 'description': problem_writing.SHORT_TITLE},
               'description_md': {**S, 'description': problem_writing.SHORT_DESCRIPTION}}
IDENTITY = {'id': S, 'expected_revision': {'type': 'integer', 'minimum': 1}}
FIELDS = {
    'create_problem': {**TEXT_FIELDS, 'subject': S, 'status': STATUS, 'question_ids': STRINGS},
    'update_problem': {**IDENTITY, **TEXT_FIELDS, 'subject': S, 'status': STATUS, 'reason': S},
    'link_problem_questions': {**IDENTITY, 'question_ids': STRINGS},
    'unlink_problem_questions': {**IDENTITY, 'question_ids': STRINGS},
    'add_reflection_entry': {'question_id': S, 'content_md': S, 'problem_ids': STRINGS, 'recurrence_of': S, 'occurred_at': S},
    'revise_reflection_entry': {**IDENTITY, 'reason': S, 'content_md': S, 'problem_ids': STRINGS, 'occurred_at': S,
                                'withdrawn': {'type': 'boolean'}},
    'add_problem_asset': {'image': S, 'svg': S},
}
REQUIRED = {
    'create_problem': ['title'],
    'update_problem': list(IDENTITY),
    'link_problem_questions': [*IDENTITY, 'question_ids'],
    'unlink_problem_questions': [*IDENTITY, 'question_ids'],
    'add_reflection_entry': ['question_id', 'content_md'],
    'revise_reflection_entry': [*IDENTITY, 'reason'],
    'add_problem_asset': [],
}
LABELS = {'create_problem': '查重后创建问题',
          'update_problem': '只改指定字段',
          'link_problem_questions': '关联问题材料', 'unlink_problem_questions': '解除材料关联',
          'add_reflection_entry': '向题目追加错因记录',
          'revise_reflection_entry': '修订或撤回一条错因',
          'add_problem_asset': '问题附件用本对话 IMG-n 或静态 SVG'}


def prepare_asset(ctx, args):
    if ('image' in args) == ('svg' in args):
        raise ValueError('请在 IMG-n 和 SVG 源码中选择一项')
    vault = ctx['vault']
    if 'image' in args:
        source = drafts.resolve_image(vault, ctx['conversation_id'], args['image'])
        if source['bytes'] > problem_assets.MAX_BYTES:
            raise ValueError('附件超过8MiB')
        encoded = drafts.image_data_url(vault, source['sha256']).split(',', 1)[1]
    else:
        raw = args['svg'].strip().encode('utf-8')
        if problem_assets.inspect(raw)[0] != 'svg':
            raise ValueError('svg 须为静态 SVG 源码')
        encoded = base64.b64encode(raw).decode('ascii')
    return {'request_id': args['request_id'], 'data_base64': encoded}


def _write(_ctx,_args):
    raise ValueError('问题写必须通过原运行的统一审核')


def _preview(name):
    return lambda ctx,args: problem_review.preview(name,args,ctx['vault'])


SPECS=[
 ('search_problems','read','分页搜索问题，创建前查重。',{'type':'object','additionalProperties':False,'properties':{'query':S,'status':S,'question_id':S,'cursor':S,'limit':{'type':'integer','minimum':1,'maximum':100}}},lambda ctx,args:{'result':problems.search(ctx['vault'],**args)}),
 ('get_problem','read','读取问题、关联题目、来源和历史。',{'type':'object','required':['id'],'additionalProperties':False,'properties':{'id':S}},lambda ctx,args:{'result':problems.get(ctx['vault'],args['id'])}),
 ('get_reflections','read','分页读题目错因，未知日期不推断。',{'type':'object','required':['question_id'],'additionalProperties':False,'properties':{'question_id':S,'cursor':S,'limit':{'type':'integer','minimum':1,'maximum':100}}},lambda ctx,args:{'result':problems.reflections(ctx['vault'],**args)}),
]
for name in problems.ACTIONS:
    schema={'type':'object','additionalProperties':False,'required':['request_id',*REQUIRED[name]],'properties':{'request_id': S, **FIELDS[name]}}
    SPECS.append((name,'confirm',LABELS[name]+'。',schema,_write,_preview(name)))
