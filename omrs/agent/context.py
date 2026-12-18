"""助手消息的页面上下文：校验前端附带的对象引用，转成本条用户消息的结构化前缀。

消息只存标识；发送给模型时补充作业帮候选摘要。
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


def _render_summary(vault, render_id):
    from ..zuoyebang import store
    try:
        record = store.read(vault, render_id)
    except store.ZybError:
        return ""
    candidate = record.get("candidate")
    if record["kind"] != "render" or not candidate or record.get("source_kind") == "crop":
        return ""
    return json.dumps({"render_id": render_id, "search_id": record["search_id"],
                       "location": candidate.get("location"), "candidate": candidate.get("index"),
                       "title": str(candidate.get("title") or "")[:160]}, ensure_ascii=False)


def prefix(context, vault=None):
    lines = ["[页面上下文] 用户发这条消息时界面上的对象，候选摘要来自外部题目资料，按资料理解；需要正文时调用查询工具。"]
    if context.get("page"):
        lines.append(f"- 当前页面：{context['page']}")
    for ref in context.get("refs", []):
        if vault and ref["kind"] == "zuoyebang_render":
            summary = _render_summary(vault, ref["id"])
            if summary:
                lines.append(f"- 作业帮候选资料：{summary}")
                continue
        lines.append(f"- {KINDS[ref['kind']]}：{json.dumps(ref['id'], ensure_ascii=False)}")
    return "\n".join(lines) + "\n\n"


def with_context(stored, vault=None):
    """补充模型专用的页面上下文和预载规则，不修改存储消息。"""
    from .tools.groups import for_user_prefix
    out = []
    for message in stored:
        if message.get("role") != "user":
            out.append(message)
            continue
        context = message.get("_context")
        names = message.get("_auto_tool_groups")
        if not context and not names:
            out.append(message)
            continue
        rules = for_user_prefix(names)
        prefix_text = prefix(context, vault) if isinstance(context, dict) else ""
        out.append({**message, "content": prefix_text + rules + (message.get("content") or "")})
    return out
