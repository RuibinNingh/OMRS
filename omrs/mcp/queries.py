"""完整正文、批量读题和学习时间线；不恢复或回填历史内容。"""
from typing import Annotated, Literal
from pydantic import Field
from mcp.server.fastmcp import Image
from mcp.types import ToolAnnotations

from .. import drafts
from ..question_images import read_draft_image
from ..question_queries import questions, question_content, question_history, learning_history
from .tool_docs import TOOL_DESCRIPTIONS

SCOPES = {name: 'omrs:read' for name in ('get_questions', 'get_question_content',
          'get_draft_image', 'get_question_history', 'get_learning_history')}


def register(server, vault, require, threaded):
    def get_questions(uids: Annotated[list[str], Field(min_length=1, max_length=20)], detail: bool = False):
        require(vault, 'omrs:read')
        return questions(vault, uids, detail)
    def get_question_content(uid: Annotated[str, Field(min_length=1, max_length=200)],
                             section: Literal['题目', '答案', '错因', '备注', '正文'] = '题目', version: str = '',
                             offset: Annotated[int, Field(ge=0)] = 0,
                             limit: Annotated[int, Field(ge=1, le=8000)] = 4000, expected_hash: str = ''):
        require(vault, 'omrs:read')
        return question_content(vault, uid.strip(), section, version, offset, limit, expected_hash)
    def get_draft_image(draft_id: Annotated[str, Field(min_length=1, max_length=200)],
                        image_index: Annotated[int, Field(ge=0, strict=True)] | None = None,
                        block_id: Annotated[str, Field(min_length=1, max_length=200)] | None = None) -> Image:
        require(vault, 'omrs:read')
        if (image_index is None) == (block_id is None):
            raise ValueError('image_index与block_id必须二选一')
        if block_id is not None:
            from ..draft_svg import bytes_of
            from ..question_svg import to_png
            draft = drafts.get_draft(vault, draft_id.strip(), readonly=True)
            block = next((b for b in draft['blocks'] if b['id'] == block_id and b['kind'] == 'svg'), None)
            if block is None:
                raise ValueError('该草稿没有这个SVG配图块')
            raw, fmt = to_png(bytes_of(block)), 'png'
        else:
            raw, fmt = read_draft_image(vault, draft_id, image_index)
        require(vault, 'omrs:read')
        return Image(data=raw, format=fmt)
    def get_question_history(uid: Annotated[str, Field(min_length=1, max_length=200)],
                             view: Literal['reviews', 'content_versions'] = 'reviews',
                             offset: Annotated[int, Field(ge=0)] = 0, limit: Annotated[int, Field(ge=1, le=100)] = 50):
        require(vault, 'omrs:read')
        return question_history(vault, uid.strip(), view, offset, limit)
    def get_learning_history(subject: str = '', uid: str = '', since: str = '', until: str = '',
                             before_seq: Annotated[int, Field(ge=1)] | None = None,
                             limit: Annotated[int, Field(ge=1, le=100)] = 50):
        require(vault, 'omrs:read')
        if any(len(v) > 200 for v in (subject, uid, since, until)):
            raise ValueError('筛选值过长')
        return learning_history(vault, subject, uid, since, until, before_seq, limit)
    for fn in (get_questions, get_question_content, get_draft_image, get_question_history, get_learning_history):
        server.add_tool(threaded(fn), name=fn.__name__, description=TOOL_DESCRIPTIONS[fn.__name__],
                        structured_output=False if fn is get_draft_image else None,
                        annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
