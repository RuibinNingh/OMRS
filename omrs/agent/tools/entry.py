"""助手作业帮预览与录入入口，沿用页面的任务队列和审核中心。"""
import html
import re
import time
from pathlib import Path
from threading import Event

from ... import drafts, entry_jobs
from ...vault_lifecycle import lease
from ...zuoyebang import jobs, store
from ...zuoyebang.validation import MAX_BYTES


def _wait(vault, kind, args, abort, **kwargs):
    if abort.is_set():
        raise ValueError("运行已中止")
    job = jobs.start_job(vault, kind, args, **kwargs)
    deadline = time.monotonic() + 120
    while job["status"] == "running":
        if abort.wait(.25):
            raise ValueError("已停止等待，可在作业帮页面查看结果")
        if time.monotonic() >= deadline:
            raise ValueError("等待作业帮超时，可在作业帮页面查看结果")
        job = jobs.get_job(vault, job["id"])
    if job["status"] != "done":
        raise ValueError(job.get("error") or "作业帮任务未完成")
    return job["result"]


def search(ctx, args):
    vault = ctx["vault"]
    with lease(vault):
        image = drafts.resolve_image(vault, ctx["conversation_id"], args["image"])
        if image["bytes"] > MAX_BYTES:
            raise ValueError("搜题图片不能超过8MB")
        raw = Path(drafts.image_path(vault, image["sha256"])).read_bytes()
    record = _wait(vault, "search", {}, ctx.get("abort") or Event(), conversation_image=raw)
    regions = record["regions"]
    candidates = record["candidates"]
    return {"result": {"search_id": record["id"], "region_count": len(regions),
                       "locations": [{"location": region["index"], "bounds": region.get("bounds"),
                                      "candidates": region.get("candidate_indices", [])[:10]}
                                     for region in regions[:entry_jobs.MAX_ITEMS]],
                       "candidates": [{key: c.get(key) for key in ("index", "location", "title")}
                                      for c in candidates[:20]]},
            "summary": f"定位到 {len(regions)} 道题，可按题框选择"}


def _excerpt(source, limit):
    parts = []
    for section in source:
        value = re.sub(r"<img\b[^>]*>", "［图片］", str(section.get("content") or ""), flags=re.I)
        value = html.unescape(re.sub(r"<[^>]*>", " ", value))
        parts.append(" ".join(value.split()))
    return " ".join(parts)[:limit]


def preview(ctx, args):
    vault = ctx["vault"]
    record = store.read(vault, args["search_id"])
    index = args["candidate"]
    candidates = record.get("candidates", [])
    if record["kind"] != "search" or not 0 <= index < len(candidates) or candidates[index]["location"] != args["location"]:
        raise ValueError("候选不属于所选题目位置")
    rendered = _wait(vault, "render", {"search_id": record["id"], "candidate_index": index},
                     ctx.get("abort") or Event())
    source = record["source"][index]
    return {"result": {"render_id": rendered["id"], "search_id": record["id"],
                       "location": args["location"], "candidate": index,
                       "question": _excerpt([source["question"]], 1200),
                       "answer": _excerpt(source.get("answer") or [], 1600)},
            "summary": "已生成作业帮候选预览"}


def start(ctx, args):
    result = entry_jobs.submit(ctx["vault"], {"search_id": args["search_id"],
                               "items": [{"location": pos} for pos in dict.fromkeys(args["locations"])]})
    return {"result": {"job_id": result["job_id"], "created": result["created"],
                       "selected": len(result["items"]), "review": "审核中心"},
            "summary": "已提交，生成的草稿在审核中心确认", "wrote": bool(result["created"])}


def status(ctx, args):
    items = entry_jobs.list_items(ctx["vault"], job_id=args["job_id"])
    if not items:
        raise ValueError("找不到这批录入任务")
    return {"result": {"job_id": args["job_id"], "items": [
                {key: item[key] for key in ("id", "location", "status", "step", "draft_id", "error")}
                for item in items]},
            "summary": f"已读取 {len(items)} 道题的录入进度"}


_ID = {"type": "string", "minLength": 1}
_INDEX = {"type": "integer", "minimum": 0}


def _schema(properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


SPECS = [
    ("zuoyebang_search", "prepare", "用本对话的 IMG-n 调用作业帮搜题，返回题目位置和候选摘要。",
     _schema({"image": _ID}), search, None, 10000, None, True),
    ("zuoyebang_preview", "prepare", "渲染指定位置的作业帮候选，读取题干、答案摘要和渲染编号。",
     _schema({"search_id": _ID, "location": _INDEX, "candidate": _INDEX}), preview, None, None, None, True),
    ("start_entry_job", "rev", "提交用户明确选中的位置；单题可直接提交，默认首个候选，结果进审核中心。",
     _schema({"search_id": _ID, "locations": {"type": "array", "items": _INDEX, "minItems": 1,
                                             "maxItems": entry_jobs.MAX_ITEMS}}), start),
    ("get_entry_job", "rev", "查询录入批次的逐题进度和草稿编号。",
     _schema({"job_id": _ID}), status, None, 10000),
]
