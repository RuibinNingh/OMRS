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


_SCRIPTS = {**{ord(a): "^" + b for a, b in zip("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿ", "0123456789+-n")},
            **{ord(a): b for a, b in zip("₀₁₂₃₄₅₆₇₈₉₊₋ₙ", "0123456789+-n")}}
_SYMBOLS = {
    "triangle": "△", "angle": "∠", "geqslant": "≥", "geq": "≥", "ge": "≥", "leqslant": "≤", "leq": "≤", "le": "≤",
    "neq": "≠", "ne": "≠", "times": "×", "cdot": "·", "div": "÷", "pm": "±", "infty": "∞", "circ": "°", "degree": "°",
    "perp": "⊥", "parallel": "∥", "in": "∈", "cup": "∪", "cap": "∩", "subseteq": "⊆", "to": "→", "rightarrow": "→",
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "theta": "θ", "lambda": "λ", "mu": "μ", "pi": "π",
    "rho": "ρ", "sigma": "σ", "varphi": "φ", "phi": "φ", "omega": "ω",
    **dict.fromkeys(("left", "right", "displaystyle", "mathrm", "text", "mathbf", "mathit", "rm", "operatorname",
                     "quad", "qquad", "limits"), ""),
}
_VARIANTS = str.maketrans({"⩾": "≥", "≧": "≥", "⩽": "≤", "≦": "≤", "∆": "δ", "⋅": "·", "•": "·", "∙": "·", "ϕ": "φ",
                           "º": "°", "µ": "μ", "−": "-", "–": "-"})
_BRACED = r"\{([^{}]*)\}"


def _wrapped(value):
    """单个数或字母不加括号，其余加括号，与手写的 1/2、√(x+1) 一致。"""
    value = value.strip()
    return value if re.fullmatch(r"√?\w+|\([^()]*\)", value) else f"({value})"


def search_text(value):
    """搜题用的规范写法：LaTeX、Unicode 符号和上下标归到同一种形式，再去空白。

    √3 与 \\sqrt{3}、1/2 与 \\frac{1}{2}、x² 与 x^{2}、H₂O 与 H_2O、Na⁺ 与 Na+ 分别相同。只用于匹配，不用于展示或保存。"""
    value = str(value or "").translate(_VARIANTS)
    # 连续上标改成 ^{…}，后面与 LaTeX 上标走同一条规则。
    value = re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿ]+", lambda m: "^{" + m[0].translate(_SCRIPTS).replace("^", "") + "}", value)
    value = unicodedata.normalize("NFKC", value.translate(_SCRIPTS)).translate(_VARIANTS).lower()
    value = re.sub(r"\\[,;:! ]", "", value)
    # 离子电荷不带 ^，与手写的 Na+、SO4 2- 一致；普通指数保留 ^。
    value = re.sub(r"\^\s*\{\s*(\d*[+-])\s*\}|\^([+-])(?![0-9a-z({\\])", lambda m: m[1] or m[2], value)
    # 先归一符号再拆分式，避免 \\frac 的参数里残留命令；由内向外最多展开六层。
    value = re.sub(r"\\([a-z]+)", lambda m: _SYMBOLS.get(m[1], m[0]), value)
    for _ in range(6):
        before = value
        value = re.sub(r"\\[dt]?frac\s*" + _BRACED + r"\s*" + _BRACED,
                       lambda m: _wrapped(m[1]) + "/" + _wrapped(m[2]), value)
        value = re.sub(r"\\sqrt\s*" + _BRACED, lambda m: "√" + _wrapped(m[1]), value)
        value = re.sub(r"([\^_])\s*" + _BRACED, r"\1\2", value)
        if value == before:
            break
    value = re.sub(r"\\[dt]?frac\s*(\d)\s*(\d)", r"\1/\2", value)
    value = re.sub(r"\\sqrt\s*(\w)", r"√\1", value)
    value = re.sub(r"\\([a-z]+)", r"\1", value).replace("^°", "°")
    return re.sub(r"[\s{}\\$_]", "", value)


def split_terms(keyword):
    """把「二次函数 最值」拆成词；公式和含单个字母、符号的写法不拆，返回空列表。"""
    parts = [part for part in re.split(r"[\s、]+", str(keyword).strip()) if part]
    if len(parts) < 2 or "$" in keyword or "\\" in keyword or any(len(search_text(part)) < 2 for part in parts):
        return []
    return list(dict.fromkeys(parts))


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
