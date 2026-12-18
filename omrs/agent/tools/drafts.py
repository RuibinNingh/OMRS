"""草稿工具：看图追问、查草稿、建草稿和按版本修订草稿，不进 Ledger。

- describe_image / list_drafts / get_draft：read，自动执行；
- create_draft：rev，自动执行，不写 Ledger，所以不需要确认；工具结果带 ``wrote: True``，循环照样计入写入预算；
  草稿不产生 commit，天然不在按运行撤销的范围里。
- update_draft：rev，按版本和块 ID 修改待审草稿，block_ops 可增删、移动、设框、换类型和增减来源；人工改过的目标只返回建议。
- discard_draft：rev，丢弃本对话的待审草稿，需带 expected_revision。

错因规则写在服务端：带 cause 就必须带 cause_statement，且它必须是本对话某条用户消息里的原话。
"""
import base64
import re
import unicodedata

from ... import drafts
from ...draft_prepare import merge_answer_text_runs as _merge_answer_text_runs
from ...ai_assist import describe_image as ask_image
from ...markdown_text import plain_emphasis
from ..config import settings
from ..store import AgentStore

DESCRIBE_CAP = 2000
_SPACE_RE = re.compile(r"\s+")


def _norm(text):
    return _SPACE_RE.sub("", unicodedata.normalize("NFKC", str(text or ""))).lower()


def _user_texts(vault, conv_id):
    out = []
    for msg in AgentStore(vault).messages(conv_id):
        if msg.get("role") != "user":
            continue
        content = msg.get("content")
        if isinstance(content, list):
            content = "".join(p.get("text") or "" for p in content if isinstance(p, dict))
        out.append(content or "")
    return out


def _preview(draft, n=60):
    text = "".join(plain_emphasis(b.get("text") or "") for b in draft["blocks"] if b["section"] == "题目" and b["kind"] == "text")
    if not text:
        text = "（题目是图片）"
    return text[:n] + ("…" if len(text) > n else "")


def _summary(draft):
    return {"draft_id": draft["id"], "status": draft["status"], "subject": draft["subject"], "category": draft["category"],
            "question_preview": _preview(draft), "created_at": draft["created_at"], "revision": draft.get("revision", 1)}


def _blocks_out(draft, conv_id, vault, editable=False):
    refs = drafts.conversation_refs(vault, conv_id) if conv_id else {}
    return [{**({"block_id": b["id"], "box": b.get("box"), "box_origin": b.get("box_origin")} if editable else {}),
             "section": b["section"], "kind": b["kind"], **({"text": b["text"], **({"note": b.get("note") or ""} if editable else {})} if b["kind"] == "text" else
                                                               {'svg': {k: v for k, v in b['svg'].items() if k != 'src'}, 'note': b.get('note') or ''}
                                                               if b['kind'] == 'svg' else
                                                               {"image": refs.get(b["image_sha"]), "note": b.get("note") or ""})}
            for b in draft["blocks"]]




# ── read ──
def describe_image_tool(ctx, args):
    vault = ctx["vault"]
    image = args.get("image")
    if image and ("uid" in args or "image_index" in args):
        raise ValueError("对话图片和正式题图只能选择一种")
    if image:
        row = drafts.resolve_image(vault, ctx["conversation_id"], image)
        ref = row["ref"]
        data_url = drafts.image_data_url(vault, row["sha256"])
    else:
        from ...question_images import read_question_image
        uid, index = args.get("uid"), args.get("image_index")
        raw, fmt = read_question_image(vault, uid, index)
        ref = f"{uid.strip()} · 图片 {index + 1}"
        data_url = f"data:image/{fmt};base64," + base64.b64encode(raw).decode("ascii")

    def record(usage):
        ctx["emit_usage"]({"kind": "describe", "ref": ref, "request_id":
                           f"{ctx['run_id']}:describe:{ctx['tool_call_id']}", "usage": usage})
    options = {"usage_callback": record} if ctx.get("emit_usage") else {}
    answer = ask_image(vault, data_url, args["question"].strip(), **options)
    if len(answer) > DESCRIBE_CAP:
        answer = answer[:DESCRIBE_CAP] + "…（已截断）"
    return {"result": {"image": ref, "answer": answer}, "summary": ref}


def list_drafts_tool(ctx, args):
    conv = None if args.get("all_conversations") else ctx["conversation_id"]
    status = args.get("status") or None
    items = drafts.list_drafts(ctx["vault"], status=status, conversation_id=conv, limit=30)
    if not status:
        items = [d for d in items if d["status"] in ("cropping", "review")]
    return {"result": {"total": len(items), "items": [_summary(d) for d in items]}, "summary": f"{len(items)} 份"}


def get_draft_tool(ctx, args):
    draft = drafts.get_draft(ctx["vault"], args["draft_id"].strip())
    conv = draft.get("conversation_id") or ctx["conversation_id"]
    sources = [{"ref": image.get("ref"), "width": image.get("width"), "height": image.get("height")}
               for image in draft.get("source_images") or []]
    return {"result": {**_summary(draft), "knowledge_points": draft.get("knowledge_points") or [],
                       "cause": draft.get("cause") or "", "note": draft.get("note") or "", "uid": draft.get("uid"),
                       "source_images": sources,
                       "blocks": _blocks_out(draft, conv, ctx["vault"], editable=True)}, "summary": draft["id"]}


def update_draft_tool(ctx, args):
    vault, conv = ctx["vault"], ctx["conversation_id"]
    fields = args.get("fields") or {}
    if "cause" in fields:
        statement = str(args.get("cause_statement") or "").strip()
        if fields["cause"]:
            key = _norm(statement)
            if len(key) < 2 or not any(key in _norm(text) for text in _user_texts(vault, conv)):
                raise ValueError("错因只能引用用户原话，请重新读取对话并核对 cause_statement")
    else:
        statement = ""
    ops = []
    for op in args.get("block_ops") or []:
        op = dict(op)
        ref = op.pop("image", None)
        if ref is not None:
            op["image_sha"] = drafts.resolve_image(vault, conv, ref)["sha256"]
        ops.append(op)
    out = drafts.patch_draft(vault, args["draft_id"].strip(), args["expected_revision"],
                             fields, args.get("block_patches") or [],
                             {"conversation_id": conv, "run_id": ctx.get("run_id"),
                              "tool_call_id": ctx.get("tool_call_id"), "cause_statement": statement}, ops)
    draft = out["draft"]
    result = {**_summary(draft), "wrote": out["wrote"], "suggestions": out["suggestions"]}
    if out["suggestions"]:
        result["message"] = "这些位置曾由人工编辑，未覆盖；请让用户在草稿区核对并采纳建议。"
    return {"result": result, "summary": draft["id"], "wrote": out["wrote"]}


def discard_draft_tool(ctx, args):
    draft_id = args["draft_id"].strip()
    draft = drafts.get_draft(ctx["vault"], draft_id)
    if draft.get("conversation_id") != ctx["conversation_id"]:
        raise ValueError("只能丢弃本对话创建的草稿")
    if draft["status"] not in ("cropping", "review"):
        raise ValueError("草稿已入库或已丢弃，不能再丢弃")
    out = drafts.discard_draft(ctx["vault"], draft_id, args["expected_revision"])
    return {"result": {"draft_id": out["id"], "status": out["status"], "revision": out["revision"]},
            "summary": out["id"], "wrote": True}


# ── rev ──
def create_draft_tool(ctx, args):
    vault, conv = ctx["vault"], ctx["conversation_id"]
    shas = {}
    for ref in args.get("images") or []:
        shas[ref.strip()] = drafts.resolve_image(vault, conv, ref)["sha256"]
    blocks = []
    for i, b in enumerate(_merge_answer_text_runs(args["blocks"])):
        if b["kind"] == "image":
            ref = str(b.get("image") or "").strip()
            if not ref:
                raise ValueError(f"第 {i + 1} 块是图片块，要写 image（例如 IMG-1）")
            if ref not in shas:
                raise ValueError(f"第 {i + 1} 块引用的 {ref} 不在 images 列表里")
            blocks.append({"section": b["section"], "kind": "image", "image_sha": shas[ref], "note": b.get("note") or ""})
            if b.get("box") is not None:
                blocks[-1]["box"] = b["box"]
        elif b["kind"] == "svg":
            if not str(b.get("svg") or "").strip():
                raise ValueError(f"第 {i + 1} 块是 SVG 块，要写 svg 源码")
            blocks.append({"section": b["section"], "kind": "svg", "svg": b["svg"], "note": b.get("note") or ""})
        else:
            blocks.append({"section": b["section"], "kind": "text", "text": b.get("text") or "", "note": b.get("note") or ""})
    cause = str(args.get("cause") or "").strip()
    statement = str(args.get("cause_statement") or "").strip()
    if cause:
        key = _norm(statement)
        if len(key) < 2 or not any(key in _norm(t) for t in _user_texts(vault, conv)):
            raise ValueError("错因只能用用户说过的话：没在对话里找到 cause_statement。用户没说错因就先问，说「不填」就留空")
    elif statement:
        statement = ""
    draft = drafts.create_draft(vault, {
        "subject": args["subject"], "category": args["category"],
        "knowledge_points": args.get("knowledge_points") or [], "blocks": blocks,
        "source_images": list(shas.values()),
        "cause": cause, "cause_statement": statement,
    }, {"conversation_id": conv, "run_id": ctx.get("run_id"), "tool_call_id": ctx.get("tool_call_id")})
    result = {**_summary(draft), "blocks": _blocks_out(draft, conv, vault), "cause": cause}
    return {"result": result,
            "summary": draft["id"], "wrote": True}


def _commit_target(ctx, args):
    """确认前和执行时均从持久配置及草稿重读，旧许可不能提交新版本。"""
    if settings(ctx["vault"])["draft_mode"] != "confirm":
        raise ValueError("AI 录题方式已改变，请在草稿区审核")
    draft_id = args["draft_id"].strip()
    revision = args["revision"]
    if type(revision) is not int or revision < 1:
        raise ValueError("草稿版本无效，请重新读取草稿")
    try:
        draft = drafts.get_draft(ctx["vault"], draft_id)
    except Exception as exc:
        raise ValueError("无法读取草稿，请在草稿区检查后重试") from exc
    if draft.get("conversation_id") != ctx["conversation_id"]:
        raise ValueError("只能提交本对话创建的草稿")
    if draft["status"] != "review":
        raise ValueError("草稿当前不是待审核状态，请在草稿区处理")
    if draft.get("revision") != revision:
        raise ValueError("草稿已经变化，请重新读取并重新请求确认")
    return draft


def commit_draft_preview(ctx, args):
    draft = _commit_target(ctx, args)
    blocks = [{"section": b["section"], "kind": b["kind"],
               "text": b.get("text") or "", "image_sha": b.get("image_sha") or "",
               "box": b.get("box"), "note": b.get("note") or "",
               **({'svg': b['svg']} if b['kind'] == 'svg' else {})} for b in draft["blocks"]]
    return {"draft_id": draft["id"], "revision": draft["revision"], "subject": draft["subject"],
            "category": draft["category"], "difficulty": draft["difficulty"],
            "knowledge_points": draft.get("knowledge_points") or [], "labels": draft.get("labels") or [],
            "cause": draft.get("cause") or "", "note": draft.get("note") or "", "blocks": blocks,
            "source_images": draft.get("source_images") or []}


def commit_draft_tool(ctx, args):
    _commit_target(ctx, args)
    try:
        out = drafts.commit_draft(ctx["vault"], args["draft_id"].strip(), args["revision"])
    except drafts.DraftError as exc:
        if exc.code == "revision_conflict":
            raise ValueError("草稿已变化，请重新读取并重新请求确认") from exc
        if exc.code == "state_conflict":
            raise ValueError("草稿状态已变化，请在草稿区检查后重新请求确认") from exc
        raise ValueError("草稿入库失败，请在草稿区查看并重试") from exc
    except Exception as exc:
        raise ValueError("草稿入库失败，请在草稿区查看并重试") from exc
    committed = out["draft"]
    result = out["result"]
    return {"result": {"draft_id": committed["id"], "revision": committed["revision"],
                       "status": committed["status"], "uid": result.get("uid"),
                       "question_id": result.get("question_id"), "reused": bool(out.get("reused"))},
            "summary": committed["id"], "wrote": not out.get("reused", False)}


_S = {"type": "string", "minLength": 1}
_IMG = {"type": "string", "pattern": "^IMG-[0-9]+$"}
_BOX = {"type": "object", "required": ["x", "y", "w", "h"], "additionalProperties": False,
        "properties": {k: {"type": "number", "minimum": 0, "maximum": 1} for k in ("x", "y", "w", "h")}}
_SVG = {"type": "string", "minLength": 20, "maxLength": 200000}
_SECTION = {"type": "string", "enum": ["题目", "答案"]}
_BLOCK = {"type": "object", "required": ["section", "kind"], "properties": {
    "section": _SECTION, "kind": {"type": "string", "enum": ["text", "image", "svg"]},
    "text": {"type": "string"}, "image": _IMG, "box": _BOX, "svg": _SVG, "note": {"type": "string"}}}
_BLOCK_OP = {"type": "object", "required": ["op"], "additionalProperties": False, "properties": {
    "op": {"type": "string", "enum": ["insert", "delete", "move", "set_box", "replace_kind", "add_source", "remove_source"]},
    "block_id": _S, "after": _S, "before": _S, "section": _SECTION,
    "kind": {"type": "string", "enum": ["text", "image", "svg"]}, "text": {"type": "string"},
    "image": _IMG, "svg": _SVG, "box": _BOX, "note": {"type": "string"}}}

SPECS = [
    ("describe_image", "read",
     "让识图模型回答一张图片的具体问题。对话图传 image=IMG-n；正式题图传 uid 和 get_question.images 从 0 开始的 image_index。"
     "裁剪正式题图前可让它估计目标范围在正向显示图上的归一化 x、y、w、h。",
     {"type": "object", "required": ["question"], "properties": {
         "image": _IMG, "uid": _S, "image_index": {"type": "integer", "minimum": 0},
         "question": {"type": "string", "minLength": 2, "maxLength": 300}}}, describe_image_tool),
    ("list_drafts", "read", "列出 AI 草稿区里的草稿。默认只列本对话、还没入库也没丢弃的；status 可筛 cropping（待框选）/ review（待审核）/ done / discarded。",
     {"type": "object", "properties": {
         "status": {"type": "string", "enum": list(drafts.STATUSES)}, "all_conversations": {"type": "boolean"}}},
     list_drafts_tool),
    ("get_draft", "read", "读一份草稿的全部内容：科目、分类、知识点、错因、各块（文字 / 图片）与状态。",
     {"type": "object", "required": ["draft_id"], "properties": {"draft_id": _S}}, get_draft_tool),
    ("update_draft", "rev", "按 get_draft 读到的 expected_revision 修改本对话待审草稿，不会入库。fields 改字段，block_patches 改已有块的文字/说明；"
     "block_ops 依次执行：insert（section 或 after/before 定位，内容同 create_draft 的块）、delete、move（after/before/section）、"
     "set_box（图片块归一化框）、replace_kind（原位换成 text/image/svg）、add_source/remove_source（image=IMG-n）。"
     "整次调用 revision 只加 1；人工编辑过的目标整批不写、只给建议，冲突后必须重新读取，不得盲目重试。",
     {"type": "object", "required": ["draft_id", "expected_revision"], "additionalProperties": False,
      "properties": {"draft_id": _S, "expected_revision": {"type": "integer", "minimum": 1},
                     "fields": {"type": "object", "additionalProperties": False,
                                "properties": {"subject": _S, "category": _S,
                                               "knowledge_points": {"type": "array", "maxItems": 8, "items": _S},
                                               "cause": {"type": "string"}, "note": {"type": "string"}}},
                     "cause_statement": {"type": "string"},
                     "block_patches": {"type": "array", "maxItems": 20,
                                       "items": {"type": "object", "required": ["block_id"], "additionalProperties": False,
                                                 "properties": {"block_id": _S, "text": {"type": "string"},
                                                                "note": {"type": "string"}}}},
                     "block_ops": {"type": "array", "maxItems": 20, "items": _BLOCK_OP}}}, update_draft_tool),
    ("discard_draft", "rev", "丢弃本对话一份还没入库的草稿（用户说不要了、或录错要重来时）。需带 get_draft 读到的 expected_revision。",
     {"type": "object", "required": ["draft_id", "expected_revision"], "additionalProperties": False,
      "properties": {"draft_id": _S, "expected_revision": {"type": "integer", "minimum": 1}}}, discard_draft_tool),
    ("create_draft", "rev",
     "把一道题录成草稿，放进录入页的 AI 草稿区，由用户审核后入库（不直接写题库，所以不需要用户允许）。"
     "blocks 按原题阅读顺序写题目和答案，可混排文字与图片：能完整转述的写 kind=text（公式用 $LaTeX$），独立且能准确框出的局部图写 kind=image。"
     "题干、图表和小问相互依赖，或不能确定拆开后仍完整时，整道题目写为一个图片块，框住题干、必要图表和全部小问；不要机械拆段。"
     "答案没有图片时必须只有一个 kind=text 块，所有步骤、公式和段落用换行写在一起，不能按段落拆块；只有图片夹在答案文字中间时才在图片两侧分块，图片在开头或结尾时也合并相邻文字。"
     "同一来源图确有多个独立局部时可引用多次。image 填 IMG-n；能估出范围时给 box（归一化 x、y、w、h），否则 note 写明要框的范围。"
     "原图里没有、需要自己画的示意图写 kind=svg（svg 填完整源码，最多 3 个）。images 列出这道题用到的全部截图。难度固定 5。"
     "错因只能用用户原话：带 cause 时 cause_statement 必须原样摘自用户消息；用户没说就先问，不要自己编。",
     {"type": "object", "required": ["subject", "category", "blocks"], "properties": {
         "subject": _S, "category": _S,
         "knowledge_points": {"type": "array", "maxItems": 8, "items": _S},
         "images": {"type": "array", "maxItems": 12, "items": _IMG},
         "blocks": {"type": "array", "minItems": 1, "maxItems": 20, "items": _BLOCK},
         "cause": {"type": "string"}, "cause_statement": {"type": "string"}}},
     create_draft_tool),
    ("commit_draft", "confirm",
     "在用户明确允许后，把本对话的一份待审核草稿入库。先用 get_draft 读取当前 revision；等待确认期间草稿变化时必须重新读取并重新申请。",
     {"type": "object", "required": ["draft_id", "revision"], "properties": {
         "draft_id": _S, "revision": {"type": "integer", "minimum": 1}}},
     commit_draft_tool, commit_draft_preview),
]
