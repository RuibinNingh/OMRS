"""助手消息的页面上下文：校验前端附带的对象引用，转成本条用户消息的结构化前缀。

只传标识（题号、Session、作业帮候选、题库筛选），不展开正文；模型需要内容时调用已有只读工具。
"""
import json
import re

KINDS = {"question": "题目", "session": "复习 Session", "zuoyebang_render": "作业帮候选", "filter": "题库筛选"}
MAX_REFS = 20
_PAGE = re.compile(r"^[a-z][a-z0-9-]{0,31}$")


def normalize(raw):
    """返回 {page, refs:[{kind, id}]} 或 None；不合法时抛 ValueError。"""
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) - {"page", "refs"}:
        raise ValueError("context 只能是含 page、refs 的对象")
    page = raw.get("page") or ""
    if page and (not isinstance(page, str) or not _PAGE.match(page)):
        raise ValueError("context.page 不合法")
    refs = raw.get("refs") or []
    if not isinstance(refs, list) or len(refs) > MAX_REFS:
        raise ValueError(f"context.refs 必须是数组，最多 {MAX_REFS} 项")
    out = []
    for ref in refs:
        if not isinstance(ref, dict) or set(ref) - {"kind", "id"}:
            raise ValueError("context.refs 的每一项只含 kind 与 id")
        kind, value = ref.get("kind"), ref.get("id")
        if kind not in KINDS:
            raise ValueError(f"不支持的上下文类型：{kind}")
        if not isinstance(value, str) or not value.strip() or len(value) > 200 or any(ord(ch) < 32 for ch in value):
            raise ValueError("context.refs 的 id 必须是 1–200 字的单行文本")
        item = {"kind": kind, "id": value.strip()}
        if item not in out:
            out.append(item)
    if not page and not out:
        return None
    return {"page": page, "refs": out}


def prefix(context):
    lines = ["[页面上下文] 用户发这条消息时界面上的对象，只是标识不是正文；需要内容时调用只读工具查询。"]
    if context.get("page"):
        lines.append(f"- 当前页面：{context['page']}")
    for ref in context.get("refs", []):
        lines.append(f"- {KINDS[ref['kind']]}：{json.dumps(ref['id'], ensure_ascii=False)}")
    return "\n".join(lines) + "\n\n"


def with_context(stored):
    """返回副本：带 _context 的用户消息在正文前加上下文前缀；其余消息原样（同一对象）。"""
    if not any(m.get("role") == "user" and m.get("_context") for m in stored):
        return stored
    return [{**m, "content": prefix(m["_context"]) + (m.get("content") or "")}
            if m.get("role") == "user" and isinstance(m.get("_context"), dict) else m for m in stored]
