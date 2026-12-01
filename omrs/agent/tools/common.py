"""工具共用：题目一览（统计快照 + 投影）、到期文字、正文分节与规范化。"""
import re
import unicodedata

from ...common import business_today, extract_images, parse_date, split_sections

SECTIONS = ("题目", "答案", "错因")


def due_info(item, today=None):
    today = today or business_today()
    next_date = parse_date(item.get("next_review_date") or item.get("due_date", ""))
    if not next_date:
        return ("需复习", 0) if item.get("recall") is not None else ("新题", None)
    days = (next_date - today).days
    if days <= 0:
        text = "积压" if days < 0 else "今天复习"
        return text, days
    return ("明天复习" if days == 1 else f"{days} 天后复习"), days


def mastery_of(item):
    """保留统一快照的作答掌握度与新题空值，不拿记忆预测补值。"""
    return item.get("mastery")


def answer_value_fields(item):
    """只透传统一读模型的公开字段，不重新计算或暴露内部排序权重。"""
    return {
        "mastery_semantics": item.get("mastery_semantics"),
        "value_pool": item.get("value_pool"), "value_rank": item.get("value_rank"),
        "value_score": item.get("value_score"), "value_reason": item.get("value_reason", ""),
        "in_plan": bool(item.get("in_plan")),
    }


def cause_of(notes):
    from ...reflection_markdown import summary
    return summary(notes or '')


PLACEHOLDER = "（请在 Obsidian 中编辑此题目内容）"


def sections_of(content):
    parts = split_sections(content)
    question = parts.get("题目", "").strip()
    return {"题目": "" if question == PLACEHOLDER else question, "答案": parts.get("答案", "").strip(),
            "错因": cause_of(parts.get("备注", ""))}


def text_only(value):
    return re.sub(r"!\[\[[^\]]*\]\]|!\[[^\]]*\]\([^)]*\)", "", value or "").strip()


def image_names(value):
    return extract_images(value or "")


def norm(value):
    """NFKC、转小写、LaTeX 命令去反斜杠、去空白与花括号和 $，让「sin2x」能命中 \\sin 2x。"""
    value = unicodedata.normalize("NFKC", str(value or "")).lower()
    value = re.sub(r"\\([a-z]+)", r"\1", value)
    return re.sub(r"[\s{}\\$]", "", value)


def snippet(text, keyword, width=80):
    """命中处前后各取一段（不切断 $…$ 公式），命中词用 ** 标出；没命中取开头。"""
    text = re.sub(r"\s+", " ", text_only(text))
    idx = text.lower().find(keyword.lower()) if keyword else -1
    if idx < 0:
        return text[:width] + ("…" if len(text) > width else "")
    a, b = max(0, idx - 18), min(len(text), idx + len(keyword) + 40)
    if text[a:idx].count("$") % 2:
        a = text.rfind("$", 0, idx)
    if text[idx + len(keyword):b].count("$") % 2:
        nxt = text.find("$", idx + len(keyword))
        b = nxt + 1 if nxt >= 0 else len(text)
    hit = text[idx:idx + len(keyword)]
    inside_math = text[:idx].count("$") % 2 == 1
    mark = hit if inside_math else f"**{hit}**"
    return ("…" if a > 0 else "") + text[a:idx] + mark + text[idx + len(keyword):b] + ("…" if b < len(text) else "")
