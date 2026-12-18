"""草稿内容写入与一次性入库；所有公开入口经 drafts.py 转发。"""
from .vault_lifecycle import storage, open_sqlite, lease, task, generation
import json
import hashlib
import math
import os
import sqlite3
import uuid

from . import locking
from . import drafts
from . import creation
from .common import questions_root
from .ledger import reserve_operation_id
from .projections import rebuild_projection
from .path_safety import safe_question_directory
from .math_text import normalize_math_delimiters

_FIELDS = {"subject", "category", "difficulty", "knowledge_points", "labels", "cause", "note"}
_BOX_KEYS = {"x", "y", "w", "h"}


def _row(db, draft_id):
    row = db.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
    if not row:
        raise drafts.DraftError(f"没有这份草稿：{draft_id}", 404, "not_found")
    return row


def _revision(row, revision):
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        raise drafts.DraftError("revision 必须是正整数")
    if row["revision"] != revision:
        raise drafts.DraftError("草稿已变化，请重新读取", 409, "revision_conflict", row["revision"])


def _editable(row):
    if row["status"] not in ("cropping", "review"):
        raise drafts.DraftError("这份草稿已结束，不能修改正文", 409, "state_conflict", row["revision"])


def _box(value):
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != _BOX_KEYS:
        raise drafts.DraftError("图片框坐标不完整")
    if any(isinstance(value[k], bool) or not isinstance(value[k], (int, float)) or
           not math.isfinite(value[k]) for k in _BOX_KEYS):
        raise drafts.DraftError("图片框坐标必须是有限数值")
    x, y, w, h = (value[k] for k in ("x", "y", "w", "h"))
    if not (0 <= x < 1 and 0 <= y < 1 and w > 0 and h > 0 and x + w <= 1 + 1e-9 and y + h <= 1 + 1e-9):
        raise drafts.DraftError("图片框坐标超出范围")
    return {k: float(value[k]) for k in _BOX_KEYS}


def _fields(row, supplied):
    if not isinstance(supplied, dict) or set(supplied) - _FIELDS:
        raise drafts.DraftError("fields 包含不允许的字段")
    values = {key: row[key] for key in ("subject", "category", "difficulty", "cause", "note")}
    values["knowledge_points"] = drafts._loads(row["knowledge_points"], [])
    values["labels"] = drafts._loads(row["labels"], [])
    values.update(supplied)
    for key in ("subject", "category"):
        if not isinstance(values[key], str) or not values[key].strip():
            raise drafts.DraftError(f"{key} 不能为空")
        values[key] = values[key].strip()
    if isinstance(values["difficulty"], bool) or not isinstance(values["difficulty"], int) or not 1 <= values["difficulty"] <= 10:
        raise drafts.DraftError("difficulty 必须是 1 到 10 的整数")
    for key in ("knowledge_points", "labels"):
        if not isinstance(values[key], list) or any(not isinstance(v, str) for v in values[key]):
            raise drafts.DraftError(f"{key} 必须是字符串数组")
        values[key] = [v.strip() for v in values[key] if v.strip()]
    if len(values["knowledge_points"]) > 8:
        raise drafts.DraftError("知识点最多 8 个")
    for key in ("cause", "note"):
        if not isinstance(values[key], str):
            raise drafts.DraftError(f"{key} 必须是文字")
        values[key] = values[key].strip()
    return values


def _blocks(db, row, supplied, source_shas):
    if not isinstance(supplied, list) or not supplied:
        raise drafts.DraftError("blocks 必须是非空数组")
    existing = {b["id"]: b for b in drafts._draft_blocks(db, row["id"])}
    used = set()
    prepared = []
    for index, raw in enumerate(supplied):
        if not isinstance(raw, dict) or set(raw) - {"id", "section", "kind", "text", "image_sha", "box", "box_origin", "ai_box", "note", "ord"}:
            raise drafts.DraftError(f"第 {index + 1} 块格式不对")
        block_id = raw.get("id") or f"blk_{uuid.uuid4().hex[:10]}"
        if not isinstance(block_id, str) or block_id in used or (raw.get("id") and block_id not in existing):
            raise drafts.DraftError(f"第 {index + 1} 块 id 不合法")
        used.add(block_id)
        section, kind = raw.get("section"), raw.get("kind")
        if section not in drafts.SECTIONS or kind not in drafts.KINDS:
            raise drafts.DraftError(f"第 {index + 1} 块 section 或 kind 不合法")
        previous = existing.get(block_id)
        if previous and previous['kind'] == 'svg' and kind != 'svg':
            raise drafts.DraftError('SVG块只能编辑说明、移动或删除，不能改写源码')
        note = raw.get("note") or ""
        if not isinstance(note, str):
            raise drafts.DraftError(f"第 {index + 1} 块 note 必须是文字")
        if kind == "text":
            value = raw.get("text")
            if not isinstance(value, str) or not value.strip():
                raise drafts.DraftError(f"第 {index + 1} 块没有有效文字")
            prepared.append((block_id, row["id"], section, index, kind, value.strip(), None,
                             None, None, None, None, None, None, note.strip()))
        elif kind == 'svg':
            if not previous or previous['kind'] != 'svg':
                raise drafts.DraftError('SVG块必须引用本草稿已有的稳定块编号')
            if any(raw.get(key) is not None for key in ('text', 'image_sha', 'box', 'box_origin', 'ai_box')):
                raise drafts.DraftError('SVG块不接受文字、来源图或裁框')
            prepared.append((block_id, row['id'], section, index, kind, None, None,
                             None, None, None, None, None, None, note.strip()))
        else:
            sha = raw.get("image_sha")
            if not isinstance(sha, str) or sha not in source_shas:
                raise drafts.DraftError(f"第 {index + 1} 块图片不在草稿来源中")
            box = _box(raw.get("box"))
            origin = raw.get("box_origin")
            if box and origin not in ("manual", "ai", "ai_edited", "original"):
                raise drafts.DraftError(f"第 {index + 1} 块 box_origin 不合法")
            ai_box = _box(raw.get("ai_box"))
            if origin == "original" and (box != {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0} or ai_box is not None):
                raise drafts.DraftError(f"第 {index + 1} 块 original 框必须是无 AI 框的全幅")
            coords = tuple(box[k] for k in ("x", "y", "w", "h")) if box else (None, None, None, None)
            prepared.append((block_id, row["id"], section, index, kind, None, sha,
                             *coords,
                             origin if box else None, json.dumps(ai_box) if ai_box else None, note.strip()))
    if not any(b[2] == "题目" for b in prepared):
        raise drafts.DraftError("草稿至少要有一个题目块")
    from .draft_svg import bytes_of
    return [(*b, bytes_of(existing[b[0]]) if b[4] == 'svg' else None,
             existing[b[0]]['svg']['sha256'] if b[4] == 'svg' else None) for b in prepared]


@storage
def _prepared_before_change(vault, db, row):
    op = db.execute("SELECT * FROM commit_operations WHERE draft_id=?", (row["id"],)).fetchone()
    if op is None:
        return
    if _ledger_result(vault, row["id"]):
        recovered = commit_draft(vault, row["id"], row["revision"])
        raise drafts.DraftError("题目已经入库，请重新读取草稿", 409, "state_conflict",
                                recovered["draft"]["revision"])
    artifacts = drafts._loads(op["artifacts_json"], None)
    if not isinstance(artifacts, dict):
        raise drafts.DraftError("上次入库未完成，请先重试通过以恢复暂存文件", 409,
                                "operation_pending", row["revision"])
    root = os.path.realpath(questions_root(vault))
    files = []
    prefix = f"{op['uid']}-{op['question_id'].replace('OP-', '')}-"
    for relative, expected_hash in artifacts.items():
        if not isinstance(relative, str) or not isinstance(expected_hash, str):
            raise drafts.DraftError("暂存文件记录不完整", 409, "operation_pending", row["revision"])
        path = os.path.realpath(os.path.join(vault, relative))
        svg_name = f"{op['question_id']}-svg-{expected_hash}.svg"
        if os.path.commonpath((root, path)) != root or not (
            relative == op["file_path"] or os.path.basename(path).startswith(prefix) or
            os.path.basename(path) == svg_name):
            raise drafts.DraftError("暂存文件路径不安全", 409, "operation_pending", row["revision"])
        if os.path.exists(path):
            with open(path, "rb") as file:
                actual_hash = hashlib.sha256(file.read()).hexdigest()
            if actual_hash != expected_hash:
                raise drafts.DraftError("暂存文件已被修改，不能自动清理", 409,
                                        "operation_pending", row["revision"])
            files.append(path)
    for path in files:
        os.remove(path)
    db.execute("DELETE FROM commit_operations WHERE draft_id=?", (row["id"],))


@storage
def update_draft(vault, draft_id, revision, fields, blocks, source_images=None):
    with locking.write_lock(), drafts._LOCK:
        db = drafts.connect(vault)
        try:
            row = _row(db, draft_id)
            _revision(row, revision)
            _editable(row)
            drafts._source_view(vault, db, row, drafts._draft_blocks(db, draft_id))
            row = _row(db, draft_id)
            values = _fields(row, fields)
            old_blocks = {b["id"]: b for b in drafts._draft_blocks(db, draft_id)}
            old_fields = {key: row[key] for key in ("subject", "category", "difficulty", "cause", "note")}
            old_fields.update({key: drafts._loads(row[key], []) for key in ("knowledge_points", "labels")})
            old_sources = [r[0] for r in db.execute(
                "SELECT image_sha FROM draft_images WHERE draft_id=? ORDER BY ord", (draft_id,))]
            if source_images is None:
                sources = old_sources
            else:
                if not isinstance(source_images, list) or any(not isinstance(v, str) for v in source_images):
                    raise drafts.DraftError("source_images 必须是图片 SHA 数组")
                sources = list(dict.fromkeys(source_images))
                for sha in sources:
                    if not db.execute("SELECT 1 FROM conv_images WHERE conversation_id=? AND sha256=?",
                                      (row["conversation_id"], sha)).fetchone():
                        raise drafts.DraftError(f"来源图片不属于本对话：{sha}")
                if row["source_channel"] == "mcp":
                    # MCP 原始来源是审核链的一部分，人工编辑可以追加来源，
                    # 但不能从草稿关系中抹掉服务端收到的完整原图。
                    sources = list(dict.fromkeys(old_sources + sources))
            prepared = _blocks(db, row, blocks, set(sources))
            status = "cropping" if any(b[4] == "image" and b[7] is None for b in prepared) else "review"
            _prepared_before_change(vault, db, row)
            db.execute("UPDATE drafts SET subject=?,category=?,difficulty=?,knowledge_points=?,labels=?,cause=?,note=?,status=?,revision=revision+1,updated_at=?,sources_complete=? WHERE id=?",
                       (values["subject"], values["category"], values["difficulty"], json.dumps(values["knowledge_points"], ensure_ascii=False),
                        json.dumps(values["labels"], ensure_ascii=False), values["cause"], values["note"], status,
                        drafts._now(), int(bool(row["sources_complete"]) or
                                           (source_images is not None and sources != old_sources)), draft_id))
            db.execute("DELETE FROM blocks WHERE draft_id=?", (draft_id,))
            db.executemany("INSERT INTO blocks(id,draft_id,section,ord,kind,text,image_sha,x,y,w,h,box_origin,ai_box,note,svg_data,svg_hash) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", prepared)
            protected = [f"field:{key}" for key, value in values.items() if old_fields[key] != value]
            for b in prepared:
                old = old_blocks.get(b[0])
                if old is None or old["text"] != b[5] or old["note"] != b[13] or old["section"] != b[2] or old["kind"] != b[4]:
                    protected.append(f"block:{b[0]}")
            db.executemany("INSERT OR IGNORE INTO draft_manual_edits(draft_id,target) VALUES(?,?)",
                           [(draft_id, target) for target in protected])
            if source_images is not None:
                db.execute("DELETE FROM draft_images WHERE draft_id=?", (draft_id,))
                db.executemany("INSERT INTO draft_images(draft_id,image_sha,ord) VALUES(?,?,?)",
                               [(draft_id, sha, i) for i, sha in enumerate(sources)])
            db.commit()
        finally:
            db.close()
    drafts._log(vault, "draft.update", {"draft_id": draft_id, "revision": revision + 1, "status": status})
    return drafts.get_draft(vault, draft_id)


_AI_FIELDS = {"subject", "category", "knowledge_points", "cause", "note"}


def _validate_patch(fields, block_patches):
    if not isinstance(fields, dict) or set(fields) - _AI_FIELDS:
        raise drafts.DraftError("AI 草稿字段不在白名单内")
    if not isinstance(block_patches, list):
        raise drafts.DraftError("block_patches 必须是数组")
    if not fields and not block_patches:
        raise drafts.DraftError("没有草稿修改")


def _patch_content(db, row, fields, block_patches, actor):
    """共享补丁校验与写 SQL；调用方负责授权、CAS 和原子事务。"""
    draft_id = row["id"]
    values = _fields(row, fields)
    if actor.get("source_channel") == "mcp":
        for key in ("cause", "note"):
            if key in fields:
                values[key] = normalize_math_delimiters(values[key])
    blocks = {b["id"]: b for b in drafts._draft_blocks(db, draft_id)}
    edits, changed, seen = [], {}, set()
    for index, patch in enumerate(block_patches):
        if not isinstance(patch, dict) or set(patch) - {"block_id", "text", "note"}:
            raise drafts.DraftError(f"第 {index + 1} 个块补丁格式不对")
        block_id = patch.get("block_id")
        if not isinstance(block_id, str) or block_id in seen or block_id not in blocks:
            raise drafts.DraftError(f"块不存在或重复：{block_id}")
        seen.add(block_id)
        old = blocks[block_id]
        if "text" in patch and old["kind"] != "text":
            raise drafts.DraftError("图片块只能修改说明，不能改图片或框")
        if "text" in patch and (not isinstance(patch["text"], str) or not patch["text"].strip()):
            raise drafts.DraftError("文字块内容不能为空")
        if "note" in patch and not isinstance(patch["note"], str):
            raise drafts.DraftError("图片说明必须是文字")
        new_text = patch["text"].strip() if "text" in patch else old["text"]
        new_note = patch["note"].strip() if "note" in patch else old["note"]
        if actor.get("source_channel") == "mcp":
            if "text" in patch:
                new_text = normalize_math_delimiters(new_text)
            if "note" in patch:
                new_note = normalize_math_delimiters(new_note)
        if new_text != old["text"] or new_note != old["note"]:
            edits.append((new_text, new_note, block_id, draft_id))
            changed[f"block:{block_id}"] = {"before": {"text": old["text"], "note": old["note"]},
                                               "after": {"text": new_text, "note": new_note}}
    for key in fields:
        old = drafts._loads(row[key], []) if key == "knowledge_points" else row[key]
        if values[key] != old:
            changed[f"field:{key}"] = {"before": old, "after": values[key]}
    statement = row["cause_statement"] or ""
    if "field:cause" in changed:
        statement = actor.get("cause_statement") or ""
        if values["cause"] and not statement:
            raise drafts.DraftError("AI 修改错因需要用户原话证据")
    targets = set(changed)
    if actor.get("source_channel") == "mcp":
        targets.update(f"field:{key}" for key in fields)
        targets.update(f"block:{patch['block_id']}" for patch in block_patches)
    protected = [target for target in sorted(targets) if db.execute(
        "SELECT 1 FROM draft_manual_edits WHERE draft_id=? AND target=?", (draft_id, target)).fetchone()]
    if protected:
        return {"wrote": False, "changes": changed,
                "suggestions": [{"target": target, **changed.get(target, {})} for target in protected]}
    if not changed:
        return {"wrote": False, "suggestions": [], "changes": changed}
    db.execute("UPDATE drafts SET subject=?,category=?,knowledge_points=?,cause=?,cause_statement=?,note=?,revision=revision+1,updated_at=? WHERE id=?",
               (values["subject"], values["category"], json.dumps(values["knowledge_points"], ensure_ascii=False),
                values["cause"], statement, values["note"], drafts._now(), draft_id))
    db.executemany("UPDATE blocks SET text=?,note=? WHERE id=? AND draft_id=?", edits)
    if actor.get("source_channel") == "mcp":
        identity = {key: actor.get(key) for key in ("source_channel", "key_id", "request_id")}
        db.execute("UPDATE drafts SET last_mcp_edit_json=? WHERE id=?", (json.dumps(identity), draft_id))
        if "field:cause" in changed:
            db.execute("UPDATE drafts SET cause_verification='client_asserted' WHERE id=?", (draft_id,))
    return {"wrote": True, "suggestions": [], "changes": changed}


_OPS = {"insert", "delete", "move", "set_box", "replace_kind", "add_source", "remove_source"}
_OP_KEYS = {"op", "block_id", "after", "before", "section", "kind", "text", "image_sha", "svg", "box", "note"}


def _op_block(db, row, raw, label, sources, svg_count):
    """按 op 里的内容构造一个新块（insert / replace_kind 共用）；返回块字典。"""
    kind = raw.get("kind")
    note = raw.get("note") or ""
    if not isinstance(note, str):
        raise drafts.DraftError(f"{label}：note 必须是文字")
    block = {"kind": kind, "text": None, "image_sha": None, "box": None, "box_origin": None, "ai_box": None,
             "note": note.strip(), "svg_data": None, "svg_hash": None}
    if kind == "text":
        text = raw.get("text")
        if not isinstance(text, str) or not text.strip():
            raise drafts.DraftError(f"{label}：文字块没有有效文字")
        block["text"] = text.strip()
    elif kind == "image":
        sha = raw.get("image_sha")
        if not isinstance(sha, str) or not db.execute(
                "SELECT 1 FROM conv_images WHERE conversation_id=? AND sha256=?",
                (row["conversation_id"], sha)).fetchone():
            raise drafts.DraftError(f"{label}：图片不属于本对话")
        block["image_sha"] = sha
        if sha not in sources:
            sources.append(sha)
        try:
            block.update(drafts._initial_box(raw, row["source_channel"], 0))
        except ValueError as exc:
            raise drafts.DraftError(f"{label}：{exc}") from None
    elif kind == "svg":
        from .draft_svg import prepare, MAX_DIAGRAMS
        if row["source_channel"] not in ("mcp", "agent"):
            raise drafts.DraftError("SVG草稿块须由MCP或AI助手创建")
        if svg_count >= MAX_DIAGRAMS:
            raise drafts.DraftError("一份草稿最多3个SVG配图块")
        try:
            block["svg_data"], block["svg_hash"] = prepare(raw.get("svg"))
        except ValueError as exc:
            raise drafts.DraftError(f"{label}：{exc}") from None
    else:
        raise drafts.DraftError(f"{label}：kind 必须是 text、image 或 svg")
    return block


def _place(blocks, block, raw, label):
    """按 after / before 定位插入；都不给时放到所属节末尾（题目节在答案节之前）。"""
    after, before = raw.get("after"), raw.get("before")
    if after is not None and before is not None:
        raise drafts.DraftError(f"{label}：after 和 before 只能给一个")
    anchor = after if after is not None else before
    if anchor is not None:
        index = next((i for i, b in enumerate(blocks) if b["id"] == anchor), None)
        if index is None:
            raise drafts.DraftError(f"{label}：定位块不存在：{anchor}")
        if block.get("section") is None:
            block["section"] = blocks[index]["section"]
        blocks.insert(index + 1 if after is not None else index, block)
        return
    section = block["section"]
    last = max((i for i, b in enumerate(blocks) if b["section"] == section), default=None)
    if last is not None:
        blocks.insert(last + 1, block)
    elif section == "题目":
        blocks.insert(0, block)
    else:
        blocks.append(block)


def _apply_ops(db, row, ops):
    """在内存里依次执行块操作；返回 (块列表, 来源列表, 被人工保护的目标, 变化摘要)。"""
    if not isinstance(ops, list) or len(ops) > 20:
        raise drafts.DraftError("block_ops 必须是不超过 20 项的数组")
    draft_id = row["id"]
    raw_svg = {r["id"]: (r["svg_data"], r["svg_hash"]) for r in db.execute(
        "SELECT id,svg_data,svg_hash FROM blocks WHERE draft_id=? AND kind='svg'", (draft_id,))}
    blocks = []
    for b in drafts._draft_blocks(db, draft_id):
        data, digest = raw_svg.get(b["id"], (None, None))
        blocks.append({**b, "svg_data": data, "svg_hash": digest})
    sources = [r[0] for r in db.execute(
        "SELECT image_sha FROM draft_images WHERE draft_id=? ORDER BY ord", (draft_id,))]
    manual = {r[0] for r in db.execute("SELECT target FROM draft_manual_edits WHERE draft_id=?", (draft_id,))}
    protected, summary = [], []

    def find(block_id, label):  # n 取自外层循环，用于建议里标明是第几个操作
        index = next((i for i, b in enumerate(blocks) if b["id"] == block_id), None)
        if index is None:
            raise drafts.DraftError(f"{label}：块不存在：{block_id}")
        if f"block:{block_id}" in manual:
            protected.append({"target": f"block:{block_id}", "op": f"{label}（{ops[n]['op']}）"})
        return index

    for n, raw in enumerate(ops):
        label = f"第 {n + 1} 个块操作"
        if not isinstance(raw, dict) or raw.get("op") not in _OPS or set(raw) - _OP_KEYS:
            raise drafts.DraftError(f"{label}格式不对")
        op = raw["op"]
        svg_count = sum(b["kind"] == "svg" for b in blocks)
        if op == "insert":
            if raw.get("section") is not None and raw["section"] not in drafts.SECTIONS:
                raise drafts.DraftError(f"{label}：section 必须是「题目」或「答案」")
            if raw.get("section") is None and raw.get("after") is None and raw.get("before") is None:
                raise drafts.DraftError(f"{label}：insert 要给 section 或 after/before")
            block = {**_op_block(db, row, raw, label, sources, svg_count),
                     "id": f"blk_{uuid.uuid4().hex[:10]}", "section": raw.get("section")}
            _place(blocks, block, raw, label)
            summary.append({"op": op, "block_id": block["id"], "kind": block["kind"]})
        elif op == "delete":
            index = find(raw.get("block_id"), label)
            summary.append({"op": op, "block_id": blocks.pop(index)["id"]})
        elif op == "move":
            index = find(raw.get("block_id"), label)
            block = blocks.pop(index)
            if raw.get("section") is not None:
                if raw["section"] not in drafts.SECTIONS:
                    raise drafts.DraftError(f"{label}：section 必须是「题目」或「答案」")
                block["section"] = raw["section"]
            elif raw.get("after") is not None or raw.get("before") is not None:
                block["section"] = None
            if block["id"] in (raw.get("after"), raw.get("before")):
                raise drafts.DraftError(f"{label}：不能以自身定位")
            _place(blocks, block, raw, label)
            summary.append({"op": op, "block_id": block["id"], "section": block["section"]})
        elif op == "set_box":
            index = find(raw.get("block_id"), label)
            block = blocks[index]
            if block["kind"] != "image":
                raise drafts.DraftError(f"{label}：只有图片块能设置框")
            if block.get("box_origin") in ("manual", "ai_edited"):
                protected.append({"target": f"box:{block['id']}", "op": f"{label}（set_box）",
                                  "before": block.get("box"), "after": raw.get("box")})
            try:
                box = drafts.normalize_box(raw.get("box"), f"{label}的 box")
            except ValueError as exc:
                raise drafts.DraftError(str(exc)) from None
            blocks[index] = {**block, "box": box, "box_origin": "ai", "ai_box": None}
            summary.append({"op": op, "block_id": block["id"], "box": box})
        elif op == "replace_kind":
            index = find(raw.get("block_id"), label)
            old = blocks[index]
            fresh = _op_block(db, row, raw, label, sources, svg_count - (old["kind"] == "svg"))
            blocks[index] = {**fresh, "id": old["id"], "section": old["section"],
                             "note": fresh["note"] or old["note"]}
            summary.append({"op": op, "block_id": old["id"], "from": old["kind"], "to": fresh["kind"]})
        else:
            sha = raw.get("image_sha")
            if op == "add_source":
                if not isinstance(sha, str) or not db.execute(
                        "SELECT 1 FROM conv_images WHERE conversation_id=? AND sha256=?",
                        (row["conversation_id"], sha)).fetchone():
                    raise drafts.DraftError(f"{label}：图片不属于本对话")
                if sha not in sources:
                    sources.append(sha)
            else:
                if sha not in sources:
                    raise drafts.DraftError(f"{label}：这张图不是草稿来源")
                if any(b["image_sha"] == sha for b in blocks):
                    raise drafts.DraftError(f"{label}：还有图片块引用这张来源图，先删除或改写这些块")
                if row["source_channel"] == "mcp":
                    raise drafts.DraftError(f"{label}：MCP 草稿不能移除原始来源图")
                sources.remove(sha)
            summary.append({"op": op, "image_sha": sha})
    if not any(b["section"] == "题目" for b in blocks):
        raise drafts.DraftError("草稿至少要有一个题目块")
    return blocks, sources, protected, summary


def _write_ops(db, row, blocks, sources, revision):
    draft_id = row["id"]
    status = "cropping" if any(b["kind"] == "image" and not b.get("box") for b in blocks) else "review"
    db.execute("UPDATE drafts SET status=?,revision=?,updated_at=?,sources_complete=1 WHERE id=?",
               (status, revision + 1, drafts._now(), draft_id))
    db.execute("DELETE FROM blocks WHERE draft_id=?", (draft_id,))
    db.executemany(
        "INSERT INTO blocks(id,draft_id,section,ord,kind,text,image_sha,x,y,w,h,box_origin,ai_box,note,svg_data,svg_hash) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [(b["id"], draft_id, b["section"], i, b["kind"], b["text"], b["image_sha"],
          *((b.get("box") or {}).get(k) for k in ("x", "y", "w", "h")),
          b.get("box_origin") if b.get("box") else None,
          json.dumps(b["ai_box"]) if b.get("ai_box") else None, b["note"] or "",
          b.get("svg_data"), b.get("svg_hash")) for i, b in enumerate(blocks)])
    for sha in (b["image_sha"] for b in blocks if b["image_sha"]):
        if sha not in sources:
            sources.append(sha)
    db.execute("DELETE FROM draft_images WHERE draft_id=?", (draft_id,))
    db.executemany("INSERT INTO draft_images(draft_id,image_sha,ord) VALUES(?,?,?)",
                   [(draft_id, sha, i) for i, sha in enumerate(sources)])
    return status


@storage
def patch_draft(vault, draft_id, revision, fields, block_patches, actor, block_ops=None):
    """内置助手仍只允许修改有完整运行身份的本对话草稿。

    block_ops（插入、删除、移动、设框、换类型、增减来源）与字段、文字补丁在同一事务里执行，
    revision 只加 1；任一目标曾被人工编辑时整批不写，只返回建议。"""
    block_ops = block_ops or []
    if not block_ops:
        _validate_patch(fields, block_patches)
    elif not isinstance(fields, dict) or set(fields) - _AI_FIELDS or not isinstance(block_patches, list):
        raise drafts.DraftError("AI 草稿字段不在白名单内")
    if not isinstance(actor, dict) or not all(actor.get(k) for k in ("conversation_id", "run_id", "tool_call_id")):
        raise drafts.DraftError("缺少 AI 修改来源")
    with locking.write_lock(), drafts._LOCK:
        db = drafts.connect(vault)
        try:
            row = _row(db, draft_id)
            _revision(row, revision)
            _editable(row)
            if row["conversation_id"] != actor["conversation_id"]:
                raise drafts.DraftError("只能修改本对话草稿", 403, "forbidden")
            if db.execute("SELECT 1 FROM commit_operations WHERE draft_id=?", (draft_id,)).fetchone():
                raise drafts.DraftError("草稿正在入库，请先恢复入库结果", 409, "operation_pending", row["revision"])
            result = (_patch_content(db, row, fields, block_patches, actor) if fields or block_patches
                      else {"wrote": False, "suggestions": [], "changes": {}})
            if block_ops:
                blocks, sources, protected, summary = _apply_ops(db, row, block_ops)
                if protected or result["suggestions"]:
                    db.rollback()
                    result = {"wrote": False, "changes": result["changes"],
                              "suggestions": result["suggestions"] + protected}
                else:
                    _write_ops(db, row, blocks, sources, revision)
                    result = {**result, "wrote": True, "changes": {**result["changes"], "block_ops": summary}}
            db.commit()
        finally:
            db.close()
        if result["wrote"]:
            drafts._log(vault, "draft.ai_update", {"draft_id": draft_id, "actor": "agent",
                "conversation_id": actor["conversation_id"], "run_id": actor["run_id"],
                "tool_call_id": actor["tool_call_id"], "old_revision": revision,
                "new_revision": revision + 1, "changes": result["changes"]})
        return {"draft": drafts.get_draft(vault, draft_id), "wrote": result["wrote"], "suggestions": result["suggestions"]}


@storage
def patch_mcp_draft(vault, draft_id, revision, fields, block_patches, key_id, request_id,
                    cause_statement="", authorize=lambda: None):
    """MCP 独立授权入口；原来源不变，补丁和回执同事务提交。"""
    from .mcp.common import request_identity, RequestError
    _validate_patch(fields, block_patches)
    if len(block_patches) > 40 or any(isinstance(v, str) and len(v) > 20000 for v in fields.values()):
        raise drafts.DraftError("草稿补丁超过大小限制")
    if any(isinstance(fields.get(k), str) and len(fields[k]) > 200 for k in ('subject', 'category')):
        raise drafts.DraftError('科目和分类不能超过 200 字符')
    if isinstance(fields.get('knowledge_points'), list) and any(isinstance(v, str) and len(v) > 200 for v in fields['knowledge_points']):
        raise drafts.DraftError('知识点不能超过 200 字符')
    if len(json.dumps([fields, block_patches], ensure_ascii=False)) > 500000:
        raise drafts.DraftError('草稿补丁文字总量超过限制')
    if len(cause_statement) > 20000 or any(len(v) > 20000 for p in block_patches if isinstance(p, dict)
                                          for v in p.values() if isinstance(v, str)):
        raise drafts.DraftError("草稿补丁超过大小限制")
    if "cause" in fields and not cause_statement.strip():
        raise drafts.DraftError("MCP 修改错因必须提供 cause_statement")
    identity, digest = request_identity(key_id, 'update_draft', request_id,
        {'draft_id': draft_id, 'expected_revision': revision, 'fields': fields, 'block_patches': block_patches,
         'cause_statement': cause_statement})
    actor = {'source_channel': 'mcp', 'key_id': key_id, 'request_id': request_id,
             'cause_statement': cause_statement.strip()}
    with locking.write_lock(), drafts._LOCK:
        authorize()
        db = drafts.connect(vault)
        try:
            db.execute('BEGIN IMMEDIATE')
            receipt = db.execute('SELECT * FROM mcp_patch_requests WHERE identity=?', (identity,)).fetchone()
            if receipt:
                if receipt['digest'] != digest:
                    raise RequestError('request_conflict', '同一 request_id 的内容不同')
                authorize()
                return {**json.loads(receipt['result_json']), 'reused': True}
            row = _row(db, draft_id)
            _revision(row, revision)
            _editable(row)
            if db.execute('SELECT 1 FROM commit_operations WHERE draft_id=?', (draft_id,)).fetchone():
                raise drafts.DraftError('草稿正在入库，请先恢复入库结果', 409, 'operation_pending')
            authorize()
            result = _patch_content(db, row, fields, block_patches, actor)
            result = {'draft_id': draft_id, 'revision': revision + int(result['wrote']),
                      'wrote': result['wrote'], 'suggestions': result['suggestions'], 'reused': False}
            db.execute('INSERT INTO mcp_patch_requests(identity,digest,draft_id,actor_json,result_json,created_at) VALUES(?,?,?,?,?,?)',
                       (identity, digest, draft_id, json.dumps(actor), json.dumps(result, ensure_ascii=False), drafts._now()))
            from .ai_review import save_auto_receipt
            save_auto_receipt(db, result)
            authorize()
            db.commit()
        finally:
            db.close()
        drafts._log(vault, 'draft.mcp_update', {**actor, 'draft_id': draft_id, 'old_revision': revision,
                                              'new_revision': result['revision'], 'wrote': result['wrote']})
        authorize()
        return result


@storage
def discard_draft(vault, draft_id, revision):
    with locking.write_lock(), drafts._LOCK:
        db = drafts.connect(vault)
        try:
            row = _row(db, draft_id)
            if row["status"] == "discarded":
                return drafts.get_draft(vault, draft_id)
            _revision(row, revision)
            _editable(row)
            _prepared_before_change(vault, db, row)
            db.execute("UPDATE drafts SET status='discarded',revision=revision+1,updated_at=? WHERE id=?",
                       (drafts._now(), draft_id))
            db.commit()
        finally:
            db.close()
    drafts._log(vault, "draft.discard", {"draft_id": draft_id, "revision": revision + 1})
    return drafts.get_draft(vault, draft_id)


@storage
def set_boxes(vault, draft_id, revision, blocks=None):
    if blocks is None:
        raise drafts.DraftError("至少提交一种框选改动")
    if blocks is not None and not isinstance(blocks, list):
        raise drafts.DraftError("blocks 必须是数组")
    with locking.write_lock(), drafts._LOCK:
        db = drafts.connect(vault)
        try:
            row = _row(db, draft_id)
            _revision(row, revision)
            if row["status"] == "discarded" or (row["status"] == "done" and blocks is not None):
                raise drafts.DraftError("草稿状态不允许修改正文框", 409, "state_conflict", row["revision"])
            seen, prepared = set(), []
            for index, raw in enumerate(blocks or []):
                if not isinstance(raw, dict) or set(raw) - {"id", "box", "box_origin", "ai_box"}:
                    raise drafts.DraftError(f"第 {index + 1} 个正文框格式不对")
                block_id = raw.get("id")
                block = db.execute("SELECT * FROM blocks WHERE id=? AND draft_id=?", (block_id, draft_id)).fetchone()
                if not block or block["kind"] != "image" or block_id in seen:
                    raise drafts.DraftError(f"图片块不存在或重复：{block_id}")
                seen.add(block_id)
                box = _box(raw.get("box"))
                origin = raw.get("box_origin")
                if box and origin not in ("manual", "ai", "ai_edited", "original"):
                    raise drafts.DraftError("box_origin 不合法")
                ai_box = _box(raw.get("ai_box"))
                if origin == "original" and (box != {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0} or ai_box is not None):
                    raise drafts.DraftError("original 框必须是无 AI 框的全幅")
                prepared.append((block_id, box, origin if box else None, ai_box))
            if row["status"] in ("cropping", "review") and prepared:
                _prepared_before_change(vault, db, row)
            for block_id, box, origin, ai_box in prepared:
                coords = tuple(box[k] for k in ("x", "y", "w", "h")) if box else (None,) * 4
                db.execute("UPDATE blocks SET x=?,y=?,w=?,h=?,box_origin=?,ai_box=? WHERE id=?",
                           (*coords, origin, json.dumps(ai_box) if ai_box else None, block_id))
            changed = bool(prepared)
            if changed:
                missing = db.execute("SELECT 1 FROM blocks WHERE draft_id=? AND kind='image' AND x IS NULL LIMIT 1",
                                     (draft_id,)).fetchone()
                status = "cropping" if missing else "review"
                db.execute("UPDATE drafts SET status=CASE WHEN status='done' THEN 'done' ELSE ? END,"
                           "revision=revision+1,updated_at=? WHERE id=?", (status, drafts._now(), draft_id))
            db.commit()
        finally:
            db.close()
    if changed:
        drafts._log(vault, "draft.crop", {"draft_id": draft_id, "revision": revision + 1,
                                           "blocks": len(prepared)})
    return drafts.get_draft(vault, draft_id)


@storage
def _ledger_result(vault, draft_id):
    from .ledger import connect
    with connect(vault) as db:
        row = db.execute("SELECT payload_json FROM commits WHERE commit_type='question.create' AND json_extract(payload_json,'$._draft.draft_id')=? ORDER BY seq DESC LIMIT 1", (draft_id,)).fetchone()
    if row:
        q = json.loads(row[0])["question"]
        return {"uid": q["uid"], "question_id": q["question_id"], "file_path": q["file_path"]}
    return None


@storage
def _render_blocks(vault, blocks, crops):
    rendered = []
    if crops is None:
        crops = {}
    if not isinstance(crops, dict) or any(not isinstance(k, str) for k in crops):
        raise drafts.DraftError("crops 必须是块 id 到图片 data URL 的映射")
    image_ids = {b["id"] for b in blocks if b["kind"] == "image"}
    if set(crops) - image_ids:
        raise drafts.DraftError("crops 包含不存在的图片区块")
    for block in blocks:
        if block["kind"] == "text":
            rendered.append({"section": block["section"], "kind": "text", "text": block["text"]})
            continue
        if block['kind'] == 'svg':
            from .draft_svg import bytes_of
            import base64
            raw = bytes_of(block)
            rendered.append({'section': block['section'], 'kind': 'image', 'mime': 'image/svg+xml',
                             'data': 'data:image/svg+xml;base64,' + base64.b64encode(raw).decode('ascii')})
            continue
        box = _box(block["box"])
        if box is None:
            raise drafts.DraftError(f"图片块 {block['id']} 还未框选", 409, "state_conflict")
        full = all(abs(box[k] - v) < 1e-8 for k, v in {"x": 0, "y": 0, "w": 1, "h": 1}.items())
        if block["id"] in crops:
            image_url = crops[block["id"]]
        elif full:
            image_url = drafts.image_data_url(vault, block["image_sha"])
        else:
            try:
                from .draft_jobs import _image_for
                image_url = _image_for(vault, block, None)
            except ValueError as exc:
                raise drafts.DraftError(f"图片块 {block['id']} 需要裁图数据：{exc}", 400, "crop_required") from exc
        try:
            mime, _width, _height, _data = drafts._decode_image_data_url(image_url)
        except ValueError as exc:
            raise drafts.DraftError(f"图片块 {block['id']} 的裁图不合法：{exc}") from exc
        if not image_url.startswith(f"data:{mime};base64,"):
            raise drafts.DraftError(f"图片区块 {block['id']} 的声明格式与实际内容不一致")
        rendered.append({"section": block["section"], "kind": "image", "data": image_url, "mime": mime})
    return rendered


@storage
def commit_draft(vault, draft_id, revision, crops=None, actor="api"):
    with locking.write_lock(), drafts._LOCK:
        db = drafts.connect(vault)
        try:
            row = _row(db, draft_id)
            existing = _ledger_result(vault, draft_id)
            if existing:
                # Ledger 是最终事实：先修复投影，再补草稿状态。
                rebuild_projection(vault)
                if row["status"] != "done":
                    db.execute("UPDATE drafts SET status='done',uid=?,question_id=?,revision=revision+1,updated_at=? WHERE id=?",
                               (existing["uid"], existing["question_id"], drafts._now(), draft_id))
                    db.commit()
                db.execute("UPDATE commit_operations SET phase='done',result_json=? WHERE draft_id=?",
                           (json.dumps(existing, ensure_ascii=False), draft_id))
                db.commit()
                return {"draft": drafts.get_draft(vault, draft_id), "result": existing,
                        "reused": True}
            _revision(row, revision)
            if row["status"] != "review":
                raise drafts.DraftError("只有待审核草稿可以入库", 409, "state_conflict", row["revision"])
            blocks = drafts._draft_blocks(db, draft_id)
            rendered = _render_blocks(vault, blocks, crops)
            op = db.execute("SELECT * FROM commit_operations WHERE draft_id=?", (draft_id,)).fetchone()
            if op is None:
                category_dir, _, _ = safe_question_directory(vault, row["subject"], row["category"])
                uid = creation._next_uid(questions_root(vault), row["category"])
                question_id = reserve_operation_id(vault)
                relpath = os.path.relpath(os.path.join(category_dir, f"{uid}.md"), vault)
                prepared_at = drafts._now()
                db.execute("INSERT INTO commit_operations(draft_id,revision,uid,question_id,file_path,phase,actor,created_at) VALUES(?,?,?,?,?,?,?,?)",
                           (draft_id, revision, uid, question_id, relpath, "prepared", actor, prepared_at))
                db.commit()
            else:
                if op["revision"] != revision:
                    raise drafts.DraftError("入库操作的草稿版本不一致", 409, "revision_conflict", row["revision"])
                uid, question_id, relpath, actor = op["uid"], op["question_id"], op["file_path"], op["actor"]
                prepared_at = op["created_at"]
            result = creation.create_question(
                vault, row["subject"], row["category"], row["difficulty"],
                related_tags=drafts._loads(row["knowledge_points"], []), cause=row["cause"],
                labels=drafts._loads(row["labels"], []), ordered_blocks=rendered,
                draft_origin={"draft_id": draft_id, "conversation_id": row["conversation_id"]},
                reserved_identity={"uid": uid, "question_id": question_id, "today": prepared_at[:10]}, actor=actor)
            db.execute("UPDATE drafts SET status='done',uid=?,question_id=?,revision=revision+1,updated_at=? WHERE id=?",
                       (result["uid"], result["question_id"], drafts._now(), draft_id))
            db.execute("UPDATE commit_operations SET phase='done',result_json=? WHERE draft_id=?",
                       (json.dumps(result, ensure_ascii=False), draft_id))
            db.commit()
        finally:
            db.close()
    drafts._log(vault, "draft.commit", {"draft_id": draft_id, "revision": revision + 1,
                                        "uid": result["uid"], "question_id": result["question_id"]})
    return {"draft": drafts.get_draft(vault, draft_id), "result": result,
            "reused": False}
