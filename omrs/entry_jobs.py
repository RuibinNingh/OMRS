"""自动录入任务：用户在作业帮页选好题后，按固定步骤生成待审核草稿。

流程完全程序化，模型只作为函数调用（保真提取与科目分类）：

- candidate：按作业帮题框裁原图 → 渲染所选候选 → 提取 → 建草稿；
- crop：没有候选（用户画框或位置无结果）时只裁原图 → 提取题干 → 建草稿并标「待补答案」；
- switch：审核时换候选，重新渲染、提取，替换未被人工改过的题目/答案块。

任务与草稿同在 drafts.db；建草稿、写图片、任务完成在一个事务里提交。单个后台线程
串行处理队列，作业帮调用不并发；服务重启后 running 项回到 queued 继续。
"""
import json
import os
import threading
import uuid

from . import drafts, locking
from .math_text import normalize_math_delimiters
from .vault_lifecycle import storage, task

KINDS = ("candidate", "crop", "switch")
STATUSES = ("queued", "running", "done", "failed", "dismissed")
MAX_ITEMS = 30
_WORKERS = {}
_WORKERS_LOCK = threading.Lock()
PENDING_ANSWER = "待补答案：作业帮没有提供答案，入库前请补充或确认留空。"
CROP_NOTE = "待补答案：这道题按原图截取，没有作业帮答案，入库前请补充或确认留空。"


class EntryError(ValueError):
    def __init__(self, message, status=400, code="invalid"):
        super().__init__(message)
        self.status, self.code = status, code


def _zyb():
    # 延迟导入：作业帮渲染依赖较重，测试也可替换 jobs 模块函数。
    from .zuoyebang import jobs, store, service_config
    from .zuoyebang.geometry import crop_bounds
    return jobs, store, service_config, crop_bounds


def _bounds_key(bounds):
    return ",".join(str(int(round(float(bounds[k])))) for k in ("x", "y", "width", "height"))


def _item_view(row):
    return {"id": row["id"], "job_id": row["job_id"], "kind": row["kind"], "search_id": row["search_id"],
            "location": row["location"], "bounds": drafts._loads(row["bounds_json"], None),
            "candidate_index": row["candidate_index"], "draft_id": row["draft_id"], "status": row["status"],
            "step": row["step"] or "", "error": row["error"] or "", "attempts": row["attempts"],
            "result": drafts._loads(row["result_json"], None), "created_at": row["created_at"],
            "updated_at": row["updated_at"]}


def _candidates_at(search, location):
    return [c["index"] for c in search.get("candidates", []) if c.get("location") == location]


@storage
def submit(vault, data):
    """为一次搜题的若干题创建录入项；同一位置或同一画框重复提交时返回已有项。"""
    jobs, store, _config, crop_bounds = _zyb()
    data = data or {}
    search = store.read(vault, str(data.get("search_id") or ""))
    if search.get("kind") != "search":
        raise EntryError("请先完成作业帮搜题")
    raw_items = data.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        raise EntryError("请至少选择一道题")
    if len(raw_items) > MAX_ITEMS:
        raise EntryError(f"一次最多录入 {MAX_ITEMS} 道题")
    image = search.get("image") or {}
    regions = {r["index"]: r for r in search.get("regions", [])}
    planned = []
    for position, raw in enumerate(raw_items):
        if not isinstance(raw, dict):
            raise EntryError(f"第 {position + 1} 项格式不对")
        location = raw.get("location")
        if location is not None and (type(location) is not int or location < 0):
            raise EntryError(f"第 {position + 1} 项的题目位置不合法")
        bounds = raw.get("bounds")
        if bounds is None and location is not None:
            bounds = (regions.get(location) or {}).get("bounds")
        if bounds is not None:
            if not image:
                raise EntryError("这份搜题记录没有保存原图，不能按范围截取")
            if not isinstance(bounds, dict):
                raise EntryError(f"第 {position + 1} 项的题目范围不合法")
            bounds = {k: bounds.get(k) for k in ("x", "y", "width", "height")}
            crop_bounds(bounds, image["width"], image["height"])
        candidate = raw.get("candidate_index")
        available = _candidates_at(search, location) if location is not None else []
        if candidate is None and available:
            candidate = available[0]
        if candidate is not None and (type(candidate) is not int or candidate not in available):
            raise EntryError(f"第 {position + 1} 项的候选不属于这道题")
        if candidate is None and bounds is None:
            raise EntryError(f"第 {position + 1} 项没有搜索结果，请在原图上画出题目范围")
        if raw.get("drawn") or location is None:
            idem = f"{search['id']}:box:{_bounds_key(bounds)}"
        else:
            idem = f"{search['id']}:loc:{location}"
        planned.append({"kind": "candidate" if candidate is not None else "crop", "location": location,
                        "bounds": bounds, "candidate_index": candidate, "idem": idem})
    job_id = "entry-" + uuid.uuid4().hex[:16]
    now = drafts._now()
    with locking.write_lock(), drafts._LOCK:
        db = drafts.connect(vault)
        try:
            items, created = [], 0
            db.execute("INSERT INTO entry_jobs(id,search_id,created_at) VALUES(?,?,?)", (job_id, search["id"], now))
            for plan in planned:
                old = db.execute("SELECT * FROM entry_items WHERE idem=?", (plan["idem"],)).fetchone()
                if old and old["status"] != "dismissed":
                    if old["job_id"] != job_id:
                        db.execute("INSERT OR IGNORE INTO entry_job_reuses VALUES(?,?)", (job_id, old["id"]))
                    items.append(_item_view(old))
                    continue
                if old:
                    db.execute("UPDATE entry_items SET idem=NULL WHERE id=?", (old["id"],))
                item_id = "eit-" + uuid.uuid4().hex[:16]
                db.execute("INSERT INTO entry_items(id,job_id,kind,search_id,location,bounds_json,candidate_index,idem,"
                           "status,step,attempts,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (item_id, job_id, plan["kind"], search["id"], plan["location"],
                            json.dumps(plan["bounds"]) if plan["bounds"] else None, plan["candidate_index"],
                            plan["idem"], "queued", "", 0, now, now))
                items.append(_item_view(db.execute("SELECT * FROM entry_items WHERE id=?", (item_id,)).fetchone()))
                created += 1
            db.commit()
        finally:
            db.close()
    drafts._log(vault, "entry.submit", {"job_id": job_id, "search_id": search["id"], "created": created,
                                        "items": len(items)})
    wake(vault)
    return {"job_id": job_id, "created": created, "items": items}


@storage
def switch(vault, draft_id, expected_revision, candidate_index):
    """审核时换候选：排入 switch 项，后台重新渲染并替换未被人工改过的块。"""
    _jobs, store, _config, _crop = _zyb()
    draft = drafts.get_draft(vault, draft_id, readonly=True)
    if draft.get("source_channel") != "entry" or not draft.get("entry"):
        raise EntryError("只有自动录入的草稿可以换候选")
    if draft["status"] not in ("cropping", "review"):
        raise EntryError("草稿已入库或丢弃，不能换候选", 409, "state_conflict")
    if draft["revision"] != expected_revision:
        raise EntryError("草稿已变化，请刷新后再换候选", 409, "revision_conflict")
    origin = draft["entry"]
    search = store.read(vault, origin["search_id"])
    available = _candidates_at(search, origin.get("location"))
    if type(candidate_index) is not int or candidate_index not in available:
        raise EntryError("请选择这道题的其它候选")
    if candidate_index == origin.get("candidate_index"):
        raise EntryError("已经在使用这个候选")
    now = drafts._now()
    item_id = "eit-" + uuid.uuid4().hex[:16]
    with locking.write_lock(), drafts._LOCK:
        db = drafts.connect(vault)
        try:
            running = db.execute("SELECT * FROM entry_items WHERE draft_id=? AND kind='switch' AND status IN ('queued','running')",
                                 (draft_id,)).fetchone()
            if running:
                return {"item": _item_view(running)}
            db.execute("INSERT INTO entry_items(id,job_id,kind,search_id,location,bounds_json,candidate_index,draft_id,"
                       "status,step,attempts,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (item_id, origin.get("job_id") or "", "switch", search["id"], origin.get("location"),
                        json.dumps(origin.get("bounds")) if origin.get("bounds") else None, candidate_index,
                        draft_id, "queued", "", 0, now, now))
            db.commit()
            row = db.execute("SELECT * FROM entry_items WHERE id=?", (item_id,)).fetchone()
        finally:
            db.close()
    wake(vault)
    return {"item": _item_view(row)}


@storage
def list_items(vault, job_id=None, draft_id=None, limit=50):
    """默认列出进行中与失败项，以及最近完成的 20 项。"""
    with locking.write_lock(), drafts._LOCK:
        db = drafts.connect(vault)
        try:
            if job_id:
                rows = db.execute("SELECT * FROM entry_items WHERE job_id=? OR id IN "
                                  "(SELECT item_id FROM entry_job_reuses WHERE job_id=?) ORDER BY created_at, rowid",
                                  (job_id, job_id)).fetchall()
            elif draft_id:
                rows = db.execute("SELECT * FROM entry_items WHERE draft_id=? ORDER BY created_at DESC, rowid DESC LIMIT 10",
                                  (draft_id,)).fetchall()
            else:
                active = db.execute("SELECT * FROM entry_items WHERE status IN ('queued','running','failed') "
                                    "ORDER BY created_at, rowid LIMIT ?", (limit,)).fetchall()
                done = db.execute("SELECT * FROM entry_items WHERE status='done' ORDER BY updated_at DESC LIMIT 20").fetchall()
                rows = list(active) + list(done)
            return [_item_view(row) for row in rows]
        finally:
            db.close()


@storage
def counts(vault):
    with locking.write_lock(), drafts._LOCK:
        db = drafts.connect(vault)
        try:
            return {status: count for status, count in db.execute(
                "SELECT status,COUNT(*) FROM entry_items WHERE status IN ('queued','running','failed') GROUP BY status")}
        finally:
            db.close()


def _set_status(vault, item_id, allowed, status):
    with locking.write_lock(), drafts._LOCK:
        db = drafts.connect(vault)
        try:
            row = db.execute("SELECT * FROM entry_items WHERE id=?", (item_id,)).fetchone()
            if not row:
                raise EntryError("没有这个录入项", 404, "not_found")
            if row["status"] not in allowed:
                raise EntryError("录入项当前状态不能这样操作", 409, "state_conflict")
            db.execute("UPDATE entry_items SET status=?,error=CASE WHEN ?='queued' THEN NULL ELSE error END,updated_at=? WHERE id=?",
                       (status, status, drafts._now(), item_id))
            db.commit()
            return _item_view(db.execute("SELECT * FROM entry_items WHERE id=?", (item_id,)).fetchone())
        finally:
            db.close()


@storage
def retry(vault, item_id):
    item = _set_status(vault, item_id, ("failed",), "queued")
    wake(vault)
    return item


@storage
def dismiss(vault, item_id):
    return _set_status(vault, item_id, ("failed",), "dismissed")


@storage
def candidates(vault, draft_id):
    """审核中心用：草稿所在题目位置的全部候选摘要与当前候选。"""
    _jobs, store, _config, _crop = _zyb()
    draft = drafts.get_draft(vault, draft_id, readonly=True)
    origin = draft.get("entry") or {}
    if draft.get("source_channel") != "entry" or not origin.get("search_id"):
        raise EntryError("只有自动录入的草稿有候选")
    search = store.read(vault, origin["search_id"])
    rows = [c for c in search.get("candidates", []) if c.get("location") == origin.get("location")] \
        if origin.get("location") is not None else []
    return {"current": origin.get("candidate_index"), "location": origin.get("location"),
            "candidates": [{"index": c["index"], "title": c.get("title") or "图文题目"} for c in rows]}


# ────────────────────────── 执行器 ──────────────────────────

@storage
def resume(vault):
    """服务启动时调用：把上次遗留的 running 项放回队列并启动执行器。

    草稿库尚未建立时不触碰磁盘，保持「首次使用才建库」的不变量。"""
    from .common import omrs_data_dir
    if not os.path.exists(os.path.join(omrs_data_dir(vault), drafts.DRAFTS_DIR, "drafts.db")):
        return 0
    with locking.write_lock(), drafts._LOCK:
        db = drafts.connect(vault)
        try:
            db.execute("UPDATE entry_items SET status='queued',step='',updated_at=? WHERE status='running'",
                       (drafts._now(),))
            pending = db.execute("SELECT COUNT(*) FROM entry_items WHERE status='queued'").fetchone()[0]
            db.commit()
        finally:
            db.close()
    if pending:
        wake(vault)
    return pending


def wake(vault):
    key = os.path.realpath(vault)
    with _WORKERS_LOCK:
        worker = _WORKERS.get(key)
        if worker and worker.is_alive():
            worker.pending.set()
            return
        worker = threading.Thread(target=_loop, args=(vault, key), daemon=True, name="omrs-entry")
        worker.pending = threading.Event()
        worker.pending.set()
        _WORKERS[key] = worker
        worker.start()


def wait_idle(vault, timeout=60):
    """测试与运维用：等待当前执行器处理完队列。"""
    worker = _WORKERS.get(os.path.realpath(vault))
    if worker:
        worker.join(timeout)
    return not (worker and worker.is_alive())


def _claim(vault):
    with locking.write_lock(), drafts._LOCK:
        db = drafts.connect(vault)
        try:
            row = db.execute("SELECT * FROM entry_items WHERE status='queued' ORDER BY created_at, rowid LIMIT 1").fetchone()
            if not row:
                return None
            db.execute("UPDATE entry_items SET status='running',attempts=attempts+1,step='',error=NULL,updated_at=? WHERE id=?",
                       (drafts._now(), row["id"]))
            db.commit()
            return _item_view(db.execute("SELECT * FROM entry_items WHERE id=?", (row["id"],)).fetchone())
        finally:
            db.close()


def _loop(vault, key):
    worker = threading.current_thread()
    try:
        while True:
            worker.pending.clear()
            try:
                item = _claim(vault)
            except Exception:  # noqa: BLE001 - 题库正在恢复或锁繁忙时稍后由下一次提交唤醒
                return
            if not item:
                return
            try:
                with task(vault):
                    _process(vault, item)
            except Exception as exc:  # noqa: BLE001 - 单项失败不影响后续项
                _fail(vault, item["id"], exc)
    finally:
        with _WORKERS_LOCK:
            if _WORKERS.get(key) is worker:
                _WORKERS.pop(key, None)
        if getattr(worker, "pending", None) and worker.pending.is_set():
            wake(vault)


def _fail(vault, item_id, exc):
    message = str(exc) if isinstance(exc, ValueError) and str(exc) else "录入失败，原图与搜题结果已保留，可重试"
    try:
        with locking.write_lock(), drafts._LOCK:
            db = drafts.connect(vault)
            try:
                db.execute("UPDATE entry_items SET status='failed',error=?,updated_at=? WHERE id=? AND status='running'",
                           (message[:300], drafts._now(), item_id))
                db.commit()
            finally:
                db.close()
        drafts._log(vault, "entry.failed", {"item_id": item_id, "error": message[:300]})
    except Exception:  # noqa: BLE001 - 题库已恢复时旧项随旧世代废止
        pass


def _step(vault, item_id, step):
    with locking.write_lock(), drafts._LOCK:
        db = drafts.connect(vault)
        try:
            db.execute("UPDATE entry_items SET step=?,updated_at=? WHERE id=?", (step, drafts._now(), item_id))
            db.commit()
        finally:
            db.close()


def _process(vault, item):
    jobs, store, service_config, _crop = _zyb()
    config = service_config.snapshot(vault)
    search = store.read(vault, item["search_id"])
    crop = None
    if item["bounds"] and item["kind"] != "switch":
        _step(vault, item["id"], "crop")
        crop = jobs.render_source(vault, {"service_snapshot": config, "search_id": search["id"],
                                          "region_index": item["location"], "bounds": item["bounds"]})
    if item["kind"] == "crop":
        _step(vault, item["id"], "extract")
        record = jobs.extract(vault, {"service_snapshot": config, "render_id": crop["id"]})
    else:
        index = item["candidate_index"]
        if type(index) is not int or not 0 <= index < len(search.get("source", [])):
            raise EntryError("候选已不存在，请重新搜题")
        _step(vault, item["id"], "render")
        rendered = jobs.render(vault, {"service_snapshot": config, "search_id": search["id"],
                                       "source": search["source"][index], "candidate": search["candidates"][index],
                                       "source_service": search.get("service")})
        _step(vault, item["id"], "extract")
        record = jobs.extract(vault, {"service_snapshot": config, "render_id": rendered["id"]})
    _step(vault, item["id"], "draft")
    if item["kind"] == "switch":
        _apply_switch(vault, item, record)
    else:
        _create(vault, item, record, crop)


def _images_of(vault, record, crop):
    """按「原图截图 → 题目渲染 → 答案渲染」顺序取图片字节。"""
    jobs = _zyb()[0]
    out = {}
    if crop is not None:
        out["crop"] = jobs.image(vault, crop["id"], "question")
    for role in ("question", "answer"):
        if not record["images"][role].get("empty"):
            if crop is not None and record["id"] == crop["id"]:
                out[role] = out["crop"]
            else:
                out[role] = jobs.image(vault, record["id"], role)
    return out


def _blocks_for(record, shas):
    blocks = []
    for role, section in (("question", "题目"), ("answer", "答案")):
        if record["images"][role].get("empty"):
            continue
        part = record.get("extraction", {}).get(role) or {}
        text = normalize_math_delimiters(str(part.get("text") or "")).strip()
        if part.get("mode") == "text" and text:
            blocks.append({"section": section, "kind": "text", "text": text, "note": ""})
        else:
            note = "原图截取" if record.get("source_kind") == "crop" else "作业帮完整渲染图"
            blocks.append({"section": section, "kind": "image", "image_sha": shas[role], "note": note})
    return blocks


def _note_for(item, record):
    if record["images"]["answer"].get("empty"):
        return CROP_NOTE if item["kind"] == "crop" else PENDING_ANSWER
    return ""


def _write_images(db, vault, conversation, data):
    order = [key for key in ("crop", "question", "answer") if key in data]
    unique = list(dict.fromkeys(data[key] for key in order))
    entries = drafts._mcp_image_entries(unique)
    rows, created = drafts._mcp_write_images(db, vault, entries, conversation, None)
    by_bytes = {entry["data"]: entry["sha256"] for entry in entries}
    return {key: by_bytes[data[key]] for key in order}, created


def _create(vault, item, record, crop):
    images = _images_of(vault, record, crop)
    conversation = "entry-" + item["job_id"]
    classification = record.get("classification") or {}
    created_files = []
    with locking.write_lock(), drafts._LOCK:
        db = drafts.connect(vault)
        committed = False
        try:
            current = db.execute("SELECT status FROM entry_items WHERE id=?", (item["id"],)).fetchone()
            if not current or current["status"] != "running":
                return
            shas, created_files = _write_images(db, vault, conversation, images)
            sources = list(dict.fromkeys(shas.values()))
            data = {"subject": str(classification.get("subject") or "").strip() or "待定",
                    "category": str(classification.get("category") or "").strip() or "待定",
                    "knowledge_points": [str(t).strip() for t in classification.get("knowledge_tags") or [] if str(t).strip()][:8],
                    "blocks": _blocks_for(record, shas), "source_images": sources}
            result = drafts.create_draft(vault, data, {"source_channel": "entry", "conversation_id": conversation},
                                         _db=db)
            origin = {"job_id": item["job_id"], "item_id": item["id"], "search_id": item["search_id"],
                      "location": item["location"], "bounds": item["bounds"], "candidate_index": item["candidate_index"],
                      "render_id": record["id"], "crop_render_id": crop["id"] if crop else None,
                      "crop_sha": shas.get("crop")}
            note = _note_for(item, record)
            db.execute("UPDATE drafts SET entry_json=?,note=? WHERE id=?",
                       (json.dumps(origin, ensure_ascii=False), note, result["id"]))
            db.execute("UPDATE entry_items SET status='done',step='',draft_id=?,result_json=?,updated_at=? WHERE id=?",
                       (result["id"], json.dumps({"render_id": record["id"]}), drafts._now(), item["id"]))
            db.commit()
            committed = True
        except Exception:
            if not committed:
                db.rollback()
                for path in created_files:
                    try:
                        os.unlink(path)
                    except OSError:
                        pass
            raise
        finally:
            db.close()
    drafts._log(vault, "draft.create", result["_create_event"])


def _apply_switch(vault, item, record):
    images = _images_of(vault, record, None)
    created_files = []
    with locking.write_lock(), drafts._LOCK:
        db = drafts.connect(vault)
        committed = False
        try:
            current = db.execute("SELECT status FROM entry_items WHERE id=?", (item["id"],)).fetchone()
            if not current or current["status"] != "running":
                return
            row = db.execute("SELECT * FROM drafts WHERE id=?", (item["draft_id"],)).fetchone()
            if not row or row["status"] not in ("cropping", "review"):
                raise EntryError("草稿已入库或丢弃，换候选已取消")
            shas, created_files = _write_images(db, vault, row["conversation_id"], images)
            old_blocks = drafts._draft_blocks(db, row["id"])
            protected = {r[0] for r in db.execute("SELECT target FROM draft_manual_edits WHERE draft_id=?", (row["id"],))}
            kept = [section for section in ("题目", "答案")
                    if any(f"block:{b['id']}" in protected for b in old_blocks if b["section"] == section)]
            fresh = _blocks_for(record, shas)
            merged = []
            for section in ("题目", "答案"):
                if section in kept:
                    merged.extend(b for b in old_blocks if b["section"] == section)
                else:
                    merged.extend({**b, "id": None} for b in fresh if b["section"] == section)
            if not any(b["section"] == "题目" for b in merged):
                raise EntryError("新候选没有题目内容")
            db.execute("DELETE FROM blocks WHERE draft_id=?", (row["id"],))
            for order, block in enumerate(merged):
                box = block.get("box") or ({"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0} if block["kind"] == "image" else {})
                db.execute("INSERT INTO blocks (id,draft_id,section,ord,kind,text,image_sha,x,y,w,h,box_origin,ai_box,note,svg_data,svg_hash) "
                           "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (block.get("id") or f"blk_{uuid.uuid4().hex[:10]}", row["id"], block["section"], order,
                            block["kind"], block.get("text"), block.get("image_sha"),
                            box.get("x"), box.get("y"), box.get("w"), box.get("h"),
                            block.get("box_origin") or ("original" if block["kind"] == "image" else None),
                            None, block.get("note") or "", None, None))
            # 来源图换成「原图截图 + 新候选渲染图」，旧候选的图只在保留的块仍引用时留下。
            origin = drafts._loads(row["entry_json"], {}) or {}
            existing = [r[0] for r in db.execute("SELECT image_sha FROM draft_images WHERE draft_id=? ORDER BY ord", (row["id"],))]
            referenced = {b.get("image_sha") for b in merged if b.get("image_sha")}
            keep = [sha for sha in existing if sha == origin.get("crop_sha") or sha in referenced]
            sources = list(dict.fromkeys(keep + list(shas.values())))
            db.execute("DELETE FROM draft_images WHERE draft_id=?", (row["id"],))
            db.executemany("INSERT INTO draft_images(draft_id,image_sha,ord) VALUES(?,?,?)",
                           [(row["id"], sha, order) for order, sha in enumerate(sources)])
            origin.update(candidate_index=item["candidate_index"], render_id=record["id"])
            note = row["note"] or ""
            if "答案" not in kept:
                note = _note_for(item, record) if note in ("", PENDING_ANSWER, CROP_NOTE) else note
            db.execute("UPDATE drafts SET entry_json=?,note=?,status='review',revision=revision+1,updated_at=? WHERE id=?",
                       (json.dumps(origin, ensure_ascii=False), note, drafts._now(), row["id"]))
            db.execute("UPDATE entry_items SET status='done',step='',result_json=?,updated_at=? WHERE id=?",
                       (json.dumps({"render_id": record["id"], "kept_sections": kept}, ensure_ascii=False),
                        drafts._now(), item["id"]))
            db.commit()
            committed = True
        except Exception:
            if not committed:
                db.rollback()
                for path in created_files:
                    try:
                        os.unlink(path)
                    except OSError:
                        pass
            raise
        finally:
            db.close()
    drafts._log(vault, "draft.switch", {"draft_id": item["draft_id"], "candidate_index": item["candidate_index"],
                                        "kept_sections": kept})
