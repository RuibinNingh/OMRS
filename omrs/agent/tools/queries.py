"""助手分页工具。正文页保证完整送达模型，读取凭据只存在发起的运行内。"""
import json


def get_question_content(ctx, args):
    from ...question_queries import question_content
    filters = {"limit": 900, **args, "uid": args["uid"].strip()}
    result = question_content(ctx["vault"], **filters, editable_current=True)
    page = {key: result[key] for key in ("uid", "question_id", "section", "version", "content_hash",
                                        "content", "total_chars", "offset", "next_offset")}
    return {"result": page, "summary": f"已读{page['section']}，本页 {len(page['content'])} 字"}


def get_questions(ctx, args):
    from ...question_queries import questions
    result = questions(ctx["vault"], args["uids"])
    fields = ("uid", "question_id", "path", "summary", "due", "mastery", "error")
    result["items"] = [{key: item[key] for key in fields if key in item} for item in result["items"]]
    return {"result": result, "summary": f"已读取 {result['total']} 道题"}


def get_question_history(ctx, args):
    from ...question_queries import question_history
    filters = {"limit": 20, **args, "uid": args["uid"].strip()}
    return {"result": question_history(ctx["vault"], **filters)}


def get_learning_history(ctx, args):
    from ...question_queries import learning_history
    if any(len(args.get(field, "")) > 200 for field in ("subject", "uid", "since", "until")):
        raise ValueError("筛选值过长")
    return {"result": learning_history(ctx["vault"], **{"limit": 20, **args})}


def get_analytics(ctx, args):
    from ...question_queries import analytics_view
    return {"result": analytics_view(ctx["vault"], **args)}


def _history_for_model(result, cap):
    # 保留正式结果给界面；在模型预算内保留可继续翻页的完整 JSON。
    out = {**result, "items": []}
    for item in result["items"]:
        out["items"].append(item)
        if len(json.dumps(out, ensure_ascii=False)) > cap - 180:
            out["items"].pop()
            break
    shown = len(out["items"])
    if shown < len(result["items"]):
        if not shown:
            item = result["items"][0]
            out["items"] = [{key: item[key] for key in ("seq", "commit_id", "log_id", "date", "source")
                             if key in item}]
            shown = 1
        out["page_shortened"] = True
        if "next_offset" in result:
            out["next_offset"] = result["offset"] + shown
        else:
            out["next_before_seq"] = out["items"][-1]["seq"]
    return out


def _analytics_for_model(result, cap):
    if len(json.dumps(result, ensure_ascii=False)) <= cap:
        return result

    def clip(value, count):
        if isinstance(value, list):
            return [clip(child, count) for child in value[:count]]
        if isinstance(value, dict):
            return {key: clip(child, count) for key, child in value.items()}
        return value

    for size in (12, 6, 3, 1, 0):
        projected = {**clip(result, size), "series_sampled": size}
        if len(json.dumps(projected, ensure_ascii=False)) <= cap:
            return projected
    return {"view": result["view"], "scope": result["scope"], "hint": "请按科目、分类或日期缩小统计范围"}


_STRING = {"type": "string"}
_UID = {"type": "string", "minLength": 1}
_OFFSET = {"type": "integer", "minimum": 0}
_LIMIT = {"type": "integer", "minimum": 1, "maximum": 20}
_DATES = {"since": _STRING, "until": _STRING}


def _schema(props, required=()):
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


SPECS = [
    ("get_question_content", "read", "分页读题目、答案、错因、备注或整个 Markdown。按 next_offset 和 expected_hash 续读。",
     _schema({"uid": _UID, "section": {"type": "string", "enum": ["题目", "答案", "错因", "备注", "正文"]},
              "version": _STRING, "offset": _OFFSET, "limit": {"type": "integer", "minimum": 1, "maximum": 900},
              "expected_hash": _STRING}, ("uid",)), get_question_content),
    ("get_questions", "read", "按指定题号批量读取题目摘要和复习状态。",
     _schema({"uids": {"type": "array", "items": _UID, "minItems": 1, "maxItems": 20}}, ("uids",)),
     get_questions, None, 12000),
    ("get_question_history", "read", "分页读取一题的练习记录或可读正文版本。",
     _schema({"uid": _UID, "view": {"type": "string", "enum": ["reviews", "content_versions"]},
              "offset": _OFFSET, "limit": _LIMIT}, ("uid",)), get_question_history, None, 6000, _history_for_model),
    ("get_learning_history", "read", "按科目、题号、日期和提交游标读取学习时间线。",
     _schema({"subject": _STRING, "uid": _STRING, **_DATES, "limit": _LIMIT,
              "before_seq": {"type": "integer", "minimum": 1}}), get_learning_history, None, 6000, _history_for_model),
    ("get_analytics", "read", "读取总体、趋势、正确率、分布、薄弱项或预测统计。",
     _schema({"view": {"type": "string", "enum": ["overview", "trends", "accuracy", "distributions",
                                                 "weak_spots", "forecast"]},
              "subject": _STRING, "category": _STRING, **_DATES}), get_analytics, None, 10000, _analytics_for_model),
]
