"""新 AI 问题提案共用的写作提示与字数校验。人工修订和历史回放不调用。"""
import re

from . import problem_assets


TITLE_LIMIT = 16
DESCRIPTION_LIMIT = 120
SHORT_TITLE = f'单行最多 {TITLE_LIMIT} 字'
SHORT_DESCRIPTION = f'最多 {DESCRIPTION_LIMIT} 字'
TITLE_RULE = f'标题只写一个具体、可复用的错误模式，建议 6–12 字，最多 {TITLE_LIMIT} 字。'
DESCRIPTION_RULE = f'说明用 1–2 句话概括表现和纠正动作，最多 {DESCRIPTION_LIMIT} 字。'
STATUS_RULE = '不要主动分配处理状态。仅按用户明确要求传入，变更时填写理由。'
RULES = (
    '创建问题前先搜索已有问题。能够复用时直接关联。' + TITLE_RULE + DESCRIPTION_RULE +
    '不要重复题干、完整解析、长篇学习建议，也不要主动分配处理状态。'
    '超长时重新提炼后再提交，不要截断、改写用户原话或拆成多个问题。'
)
TITLE_DOC = '只写一行，创建时必填，修改其他字段时省略。' + TITLE_RULE + '例如「最值漏看区间」。'
DESCRIPTION_DOC = '问题说明可省略。' + DESCRIPTION_RULE + '公式源码计入长度，受管附件引用另计。'
WORKFLOW_DOC = ('只选 existing_problem_id 或 new_problem。新问题可带 subject。'
                'title 为单行，' + TITLE_RULE + 'description_md 可省略，' + DESCRIPTION_RULE +
                '不要主动分配处理状态。')
_ATTACHMENT = re.compile(r'!\[\]\((PA-[0-9a-f]{64}\.[a-z]{3,4})\)')


def _prose(vault, description):
    # 只扣除系统生成且实际已保存的引用。带替代文字、外链、伪造的路径仍算正文。
    saved = {}

    def remove(match):
        name = match[1]
        if name not in saved:
            saved[name] = problem_assets.is_saved(vault, name)
        return '' if saved[name] else match[0]

    return _ATTACHMENT.sub(remove, description).strip()


def prepare(vault, tool, data):
    """只检查本次提交的文本。调用方先查重，原始请求仍用于幂等指纹。"""
    if tool not in ('create_problem', 'update_problem'):
        return data
    result = dict(data)
    if tool == 'create_problem' or 'title' in data:
        title = data.get('title')
        if not isinstance(title, str) or not title.strip():
            raise ValueError('问题标题不能为空。请用一行概括一个具体错误模式。')
        title = title.strip()
        if len(title.splitlines()) != 1:
            raise ValueError('问题标题只能写一行。请概括一个具体错误模式后重新提交。')
        if len(title) > TITLE_LIMIT:
            raise ValueError(f'问题标题共 {len(title)} 字，最多 {TITLE_LIMIT} 字。请压缩为一个具体错误模式后重新提交。')
        result['title'] = title
    if 'description_md' in data:
        description = data['description_md']
        if not isinstance(description, str):
            raise ValueError('问题说明须为文字，不写说明时可省略。')
        description = description.strip()
        if len(description) > 20000:
            raise ValueError(f'问题说明含附件引用共 {len(description)} 字，超过存储上限。' + DESCRIPTION_RULE)
        size = len(_prose(vault, description))
        if size > DESCRIPTION_LIMIT:
            raise ValueError(f'问题说明共 {size} 字，最多 {DESCRIPTION_LIMIT} 字。请用 1–2 句话写清表现和纠正动作后重新提交。')
        result['description_md'] = description
    return result
