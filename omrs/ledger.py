import datetime
import hashlib
import json
import os
import sqlite3

from .common import omrs_data_dir
from .version import __version__
from .vault_lifecycle import lease, generation, open_sqlite


SCHEMA_VERSION = 2
PROJECTOR_VERSION = "ledger-v7"


def ledger_path(vault: str) -> str:
    return os.path.join(omrs_data_dir(vault), "ledger.db")


BUSY_TIMEOUT_MS = 5000
_INITIALIZED = set()


def connect(vault: str):
    with lease(vault):
        path = ledger_path(vault)
    db = open_sqlite(vault, path, timeout=BUSY_TIMEOUT_MS / 1000)
    db.row_factory = sqlite3.Row
    db.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
    db.execute("PRAGMA foreign_keys = ON")
    try:
        identity = (os.path.realpath(vault), generation(vault), os.stat(path).st_ino)
        if identity not in _INITIALIZED:
            init_db(db)
            _INITIALIZED.add(identity)
    except BaseException:
        db.close()
        raise
    return db


def _begin_write(db):
    """在读链头 / 计数之前拿到 SQLite 写锁（BEGIN IMMEDIATE），其他连接在 busy_timeout 内等待。

    连接已处于调用方开启的写事务里时沿用它（调用方负责提交）。返回本函数是否开启了事务。
    """
    if db.in_transaction:
        return False
    db.execute("BEGIN IMMEDIATE")
    return True


def init_db(db):
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS commits (
            seq               INTEGER PRIMARY KEY AUTOINCREMENT,
            commit_id         TEXT NOT NULL UNIQUE,
            prev_hash         TEXT,
            commit_hash       TEXT NOT NULL UNIQUE,
            created_at        TEXT NOT NULL,
            source            TEXT NOT NULL,
            commit_type       TEXT NOT NULL,
            message           TEXT NOT NULL,
            payload_json      TEXT NOT NULL,
            schema_version    INTEGER NOT NULL,
            projector_version TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS counters (
            name  TEXT PRIMARY KEY,
            value INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS question_projection (
            question_id   TEXT PRIMARY KEY,
            uid           TEXT NOT NULL,
            file_path     TEXT NOT NULL,
            subject       TEXT NOT NULL,
            category      TEXT NOT NULL,
            difficulty    INTEGER,
            current_tag   TEXT,
            metadata_json TEXT NOT NULL,
            metadata_hash TEXT NOT NULL,
            content_hash  TEXT,
            created_at    TEXT,
            archived      INTEGER NOT NULL DEFAULT 0,
            suspended     INTEGER NOT NULL DEFAULT 0,
            updated_seq   INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS question_knowledge_points (
            question_id     TEXT NOT NULL,
            knowledge_point TEXT NOT NULL,
            PRIMARY KEY (question_id, knowledge_point)
        );

        CREATE TABLE IF NOT EXISTS question_labels (
            question_id TEXT NOT NULL,
            label       TEXT NOT NULL,
            PRIMARY KEY (question_id, label)
        );

        CREATE TABLE IF NOT EXISTS mastery_projection (
            question_id           TEXT PRIMARY KEY,
            mastery               REAL NOT NULL,
            ef                    REAL NOT NULL,
            attempts              INTEGER NOT NULL,
            high_correct_streak   INTEGER NOT NULL,
            repetition            INTEGER NOT NULL,
            interval_days         INTEGER NOT NULL,
            due_date              TEXT,
            last_review_at        TEXT,
            kill_count            INTEGER NOT NULL DEFAULT 0,
            revive_stage          INTEGER NOT NULL DEFAULT 0,
            revive_anchor_at      TEXT NOT NULL DEFAULT '',
            stability             REAL,
            difficulty            REAL,
            lapses                INTEGER NOT NULL DEFAULT 0,
            wrong_streak          INTEGER NOT NULL DEFAULT 0,
            last_wrong_at         TEXT NOT NULL DEFAULT '',
            updated_seq           INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS session_projection (
            session_id     TEXT PRIMARY KEY,
            created_at     TEXT NOT NULL,
            subject_filter TEXT,
            count          INTEGER NOT NULL,
            items_json     TEXT NOT NULL,
            closeout_json  TEXT NOT NULL DEFAULT '{}',
            status         TEXT NOT NULL,
            completed_at   TEXT,
            retracted      INTEGER NOT NULL DEFAULT 0,
            updated_seq    INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS snapshots (
            seq               INTEGER PRIMARY KEY,
            snapshot_json     TEXT NOT NULL,
            projector_version TEXT NOT NULL,
            created_at        TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS history_projection (
            log_id TEXT PRIMARY KEY, question_id TEXT, uid TEXT, date TEXT,
            recorded_at TEXT, review_date TEXT, sub_score INTEGER,
            is_correct INTEGER, session_id TEXT, note TEXT,
            commit_id TEXT, review_index INTEGER, legacy INTEGER NOT NULL DEFAULT 0, pre_recall REAL
        );
        CREATE INDEX IF NOT EXISTS history_question ON history_projection(question_id);
        CREATE INDEX IF NOT EXISTS history_session ON history_projection(session_id, question_id);
        CREATE INDEX IF NOT EXISTS history_date ON history_projection(review_date);
        CREATE TABLE IF NOT EXISTS projection_meta (
            id INTEGER PRIMARY KEY CHECK(id=1), last_seq INTEGER NOT NULL,
            head_hash TEXT NOT NULL, policy_hash TEXT NOT NULL,
            projector_version TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS active_config (
            id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL,
            config_json TEXT NOT NULL, mirror_hash TEXT NOT NULL,
            mirror_pending INTEGER NOT NULL DEFAULT 0, previous_mirror_hash TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS projection_review_corrections (
            review_key TEXT PRIMARY KEY, status TEXT NOT NULL DEFAULT '', replacement_json TEXT
        );
        CREATE TABLE IF NOT EXISTS projection_session_corrections (
            session_id TEXT PRIMARY KEY, retracted INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS commits_draft_id
            ON commits(json_extract(payload_json,'$._draft.draft_id'),seq DESC)
            WHERE json_extract(payload_json,'$._draft.draft_id') IS NOT NULL;
        CREATE TABLE IF NOT EXISTS content_version_refs (
            question_id TEXT NOT NULL, content_hash TEXT NOT NULL, first_seq INTEGER NOT NULL,
            PRIMARY KEY(question_id,content_hash)
        );
        CREATE INDEX IF NOT EXISTS content_versions_question_seq ON content_version_refs(question_id,first_seq);
        CREATE TABLE IF NOT EXISTS storage_meta (key TEXT PRIMARY KEY,value TEXT NOT NULL);

        CREATE TABLE IF NOT EXISTS workspace_fingerprint (
            file_path     TEXT PRIMARY KEY,
            question_id   TEXT,
            uid           TEXT NOT NULL,
            metadata_hash TEXT NOT NULL,
            content_hash  TEXT NOT NULL,
            last_seen_at  TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS blobs (
            hash       TEXT PRIMARY KEY,
            content    TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS op_results (
            op_id       TEXT PRIMARY KEY,
            result_json TEXT NOT NULL,
            created_at  TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS workspace_scan_status (
            id               INTEGER PRIMARY KEY CHECK (id = 1),
            last_scan_at     TEXT,
            change_count     INTEGER NOT NULL DEFAULT 0,
            conflict_count   INTEGER NOT NULL DEFAULT 0,
            conflicts_json   TEXT NOT NULL DEFAULT '[]',
            last_error       TEXT
        );
        """
    )
    columns = {row["name"] for row in db.execute("PRAGMA table_info(question_projection)").fetchall()}
    if "suspended" not in columns:
        db.execute(
            "ALTER TABLE question_projection ADD COLUMN suspended INTEGER NOT NULL DEFAULT 0"
        )
    if "created_at" not in columns:
        db.execute(
            "ALTER TABLE question_projection ADD COLUMN created_at TEXT"
        )
    schema = db.execute("SELECT sql FROM sqlite_master WHERE name='question_projection'").fetchone()[0]
    if "NOT NULL UNIQUE" in schema:
        # 投影是缓存；保留现有行后由完整 Ledger 重建被旧 REPLACE 挤掉的归档身份。
        db.execute("ALTER TABLE question_projection RENAME TO question_projection_old")
        db.execute(schema.replace("question_projection", "question_projection_new", 1).replace("NOT NULL UNIQUE", "NOT NULL"))
        db.execute("INSERT INTO question_projection_new SELECT * FROM question_projection_old")
        db.execute("DROP TABLE question_projection_old")
        db.execute("ALTER TABLE question_projection_new RENAME TO question_projection")
        db.execute("DELETE FROM projection_meta")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS active_question_uid ON question_projection(uid) WHERE archived=0")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS active_question_path ON question_projection(file_path) WHERE archived=0")
    # 旧代码全量重写投影时不会更新新检查点。删除缓存行必须同时废止检查点，
    # 否则再次升级会复用同一链头的快照，却把旧 SQL 缓存当成已发布状态。
    for table in ("question_projection", "mastery_projection", "session_projection"):
        trigger = f"{table}_invalidate_checkpoint"
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='trigger' AND name=?", (trigger,)).fetchone():
            db.execute("DELETE FROM projection_meta")
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS {trigger}
            AFTER DELETE ON {table}
            WHEN EXISTS(SELECT 1 FROM projection_meta WHERE id=1)
            BEGIN DELETE FROM projection_meta WHERE id=1; END""")
    session_columns = {row["name"] for row in db.execute("PRAGMA table_info(session_projection)")}
    if "closeout_json" not in session_columns:
        try:
            db.execute("ALTER TABLE session_projection ADD COLUMN closeout_json TEXT NOT NULL DEFAULT '{}'")
        except sqlite3.OperationalError:
            # 并行启动的另一个进程可能已完成这次加列。
            if "closeout_json" not in {row["name"] for row in db.execute("PRAGMA table_info(session_projection)")}:
                raise
    mastery_columns = {
        row["name"] for row in db.execute("PRAGMA table_info(mastery_projection)").fetchall()
    }
    if "kill_count" not in mastery_columns:
        db.execute(
            "ALTER TABLE mastery_projection ADD COLUMN kill_count INTEGER NOT NULL DEFAULT 0"
        )
    for name, declaration in (("revive_stage", "INTEGER NOT NULL DEFAULT 0"),
                              ("revive_anchor_at", "TEXT NOT NULL DEFAULT ''"),
                              ("stability", "REAL"), ("difficulty", "REAL"),
                              ("lapses", "INTEGER NOT NULL DEFAULT 0"), ("wrong_streak", "INTEGER NOT NULL DEFAULT 0"),
                              ("last_wrong_at", "TEXT NOT NULL DEFAULT ''")):
        if name not in mastery_columns:
            db.execute(f"ALTER TABLE mastery_projection ADD COLUMN {name} {declaration}")
    history_columns = {row["name"] for row in db.execute("PRAGMA table_info(history_projection)")}
    if "pre_recall" not in history_columns:
        db.execute("ALTER TABLE history_projection ADD COLUMN pre_recall REAL")
    db.execute(
        "INSERT OR IGNORE INTO workspace_scan_status "
        "(id, change_count, conflict_count, conflicts_json) VALUES (1, 0, 0, '[]')"
    )
    if not db.execute("SELECT 1 FROM storage_meta WHERE key='content_refs_version' AND value='1'").fetchone():
        for row in db.execute("SELECT seq,commit_type,payload_json FROM commits WHERE commit_type LIKE 'question.%' OR commit_type='legacy.bootstrap'"):
            _record_content_refs(db, row["seq"], row["commit_type"], json.loads(row["payload_json"]))
        db.execute("INSERT OR REPLACE INTO storage_meta VALUES('content_refs_version','1')")
    db.commit()


def content_ref_pairs(kind, payload):
    """从原始提交读取正文身份与哈希，供索引、盘点和补回共同使用。"""
    if kind == "legacy.bootstrap":
        pairs = ((q.get("question_id"), q.get("content_hash")) for q in payload.get("questions", []))
    elif kind in ("question.content_snapshot", "question.content_backfill"):
        pairs = ((q.get("question_id"), q.get("content_hash")) for q in payload.get("items", []))
    elif kind.startswith("question."):
        question = payload.get("question") or payload
        qid = payload.get("question_id") or question.get("question_id")
        hashes = (payload.get("before_hash"), payload.get("after_hash"), payload.get("content_hash"),
                  question.get("content_hash"), (payload.get("before") or {}).get("content_hash"),
                  (payload.get("after") or {}).get("content_hash"))
        pairs = ((qid, h) for h in hashes)
    else:
        pairs = ()
    return ((qid, h) for qid, h in pairs if qid and h)


def _record_content_refs(db, seq, kind, payload):
    """正文引用是可重建索引；历史正文和提交内容保持不可变。"""
    db.executemany("INSERT OR IGNORE INTO content_version_refs VALUES(?,?,?)",
                   ((qid, h, seq) for qid, h in content_ref_pairs(kind, payload)))


def canonical_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def compute_commit_hash(prev_hash, created_at, source, commit_type, payload) -> str:
    raw = f"{prev_hash or ''}{created_at}{source}{commit_type}{canonical_json(payload)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _next_counter(db, name: str) -> int:
    row = db.execute("SELECT value FROM counters WHERE name = ?", (name,)).fetchone()
    if row is None:
        value = 1
        db.execute("INSERT INTO counters(name, value) VALUES (?, ?)", (name, value))
    else:
        value = int(row["value"]) + 1
        db.execute("UPDATE counters SET value = ? WHERE name = ?", (value, name))
    return value


def reserve_operation_id(vault: str) -> str:
    with connect(vault) as db:
        return reserve_operation_id_in_db(db)


def reserve_operation_id_in_db(db) -> str:
    owned = _begin_write(db)
    try:
        value = _next_counter(db, "operation")
        if owned:
            db.commit()
    except BaseException:
        if owned:
            db.rollback()
        raise
    return f"OP-{value:06d}"


def has_commits(vault: str) -> bool:
    if not os.path.exists(ledger_path(vault)):
        return False
    with connect(vault) as db:
        row = db.execute("SELECT COUNT(*) AS n FROM commits").fetchone()
        return bool(row and row["n"])


def blob_hash(content: str) -> str:
    return hashlib.sha256((content or "").encode("utf-8")).hexdigest()


def append_commit(vault: str, source: str, commit_type: str, message: str, payload: dict, blobs=None):
    """追加一条 commit。blobs 是要随同一事务存下的正文（列表或 {hash: 正文}），见 AI/ledger.md「正文入账」。"""
    with connect(vault) as db:
        return append_commit_in_db(db, source, commit_type, message, payload, blobs=blobs)


def _store_blobs(db, blobs, created_at):
    if not blobs:
        return
    items = blobs.values() if isinstance(blobs, dict) else blobs
    for content in items:
        if content is None:
            continue
        expected_hash = blob_hash(content)
        db.execute(
            "INSERT OR IGNORE INTO blobs(hash, content, created_at) VALUES (?, ?, ?)",
            (expected_hash, content, created_at),
        )
        saved = db.execute("SELECT content FROM blobs WHERE hash = ?", (expected_hash,)).fetchone()
        if saved is None or saved["content"] != content:
            raise RuntimeError("Ledger blob 内容与哈希不一致，已拒绝提交")


def append_commit_in_db(db, source: str, commit_type: str, message: str, payload: dict, blobs=None):
    from .actor import current_agent, current_revert, note_commit

    payload = dict(payload or {})
    marker = current_revert()
    if marker is not None:
        payload["_revert"] = dict(marker)
    agent = current_agent()
    if agent is not None and source in ("api", "agent"):
        # AI 运行里的写入：来源单独一类，payload 带运行身份（参与哈希，投影忽略）
        source = "agent"
        payload["_agent"] = agent.stamp()
    owned = _begin_write(db)
    try:
        row = db.execute(
            "SELECT seq, commit_hash FROM commits ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        prev_hash = row["commit_hash"] if row else None
        created_at = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
        commit_hash = compute_commit_hash(prev_hash, created_at, source, commit_type, payload)
        cur = db.execute(
            """
            INSERT INTO commits
            (commit_id, prev_hash, commit_hash, created_at, source, commit_type,
             message, payload_json, schema_version, projector_version)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "PENDING",
                prev_hash,
                commit_hash,
                created_at,
                source,
                commit_type,
                message,
                canonical_json(payload),
                SCHEMA_VERSION,
                PROJECTOR_VERSION,
            ),
        )
        seq = cur.lastrowid
        commit_id = "GENESIS" if commit_type == "system.genesis" and seq == 1 else f"CMT-{seq:06d}"
        db.execute("UPDATE commits SET commit_id = ? WHERE seq = ?", (commit_id, seq))
        _store_blobs(db, blobs, created_at)
        _record_content_refs(db, seq, commit_type, payload)
        if owned:
            db.commit()
    except BaseException:
        if owned:
            db.rollback()
        raise
    result = {
        "seq": seq,
        "commit_id": commit_id,
        "commit_hash": commit_hash,
        "created_at": created_at,
        "version": __version__,
    }
    if agent is not None:
        note_commit({"seq": seq, "commit_id": commit_id, "commit_type": commit_type, "message": message})
    return result


def get_blob(vault: str, content_hash: str):
    with connect(vault) as db:
        row = db.execute("SELECT content FROM blobs WHERE hash = ?", (content_hash,)).fetchone()
    return row["content"] if row else None


def has_blob(vault: str, content_hash: str) -> bool:
    with connect(vault) as db:
        return db.execute("SELECT 1 FROM blobs WHERE hash = ?", (content_hash,)).fetchone() is not None


def store_blob(vault: str, content: str) -> str:
    created_at = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    with connect(vault) as db:
        _store_blobs(db, [content], created_at)
        db.commit()
    return blob_hash(content)


def read_commits(vault: str, before_seq=None, limit=None, ascending=True):
    with connect(vault) as db:
        where = ""
        args = []
        if before_seq:
            where = "WHERE seq < ?"
            args.append(int(before_seq))
        order = "ASC" if ascending else "DESC"
        sql = f"SELECT * FROM commits {where} ORDER BY seq {order}"
        if limit:
            sql += " LIMIT ?"
            args.append(int(limit))
        return [_row_to_commit(row) for row in db.execute(sql, args).fetchall()]


def get_commit(vault: str, seq: int):
    with connect(vault) as db:
        row = db.execute("SELECT * FROM commits WHERE seq = ?", (int(seq),)).fetchone()
        return _row_to_commit(row) if row else None


def get_commit_by_id(vault: str, commit_id: str):
    with connect(vault) as db:
        row = db.execute("SELECT * FROM commits WHERE commit_id = ?", (commit_id,)).fetchone()
        return _row_to_commit(row) if row else None


def _row_to_commit(row):
    return {
        "seq": row["seq"],
        "commit_id": row["commit_id"],
        "prev_hash": row["prev_hash"],
        "commit_hash": row["commit_hash"],
        "created_at": row["created_at"],
        "source": row["source"],
        "commit_type": row["commit_type"],
        "message": row["message"],
        "payload": json.loads(row["payload_json"] or "{}"),
        "schema_version": row["schema_version"],
        "projector_version": row["projector_version"],
    }


def verify_ledger(vault: str) -> dict:
    if not os.path.exists(ledger_path(vault)):
        return {"status": "ok", "valid": False, "commits": 0, "errors": ["ledger.db 不存在"]}
    errors = []
    head = None
    prev_hash = None
    expected_seq = None
    count = 0
    with connect(vault) as db:
        for row in db.execute("SELECT * FROM commits ORDER BY seq ASC"):
            count += 1
            if expected_seq is None:
                expected_seq = int(row["seq"])
            elif int(row["seq"]) != expected_seq + 1:
                errors.append(f"seq 不连续: {expected_seq} -> {row['seq']}")
            expected_seq = int(row["seq"])
            try:
                payload = json.loads(row["payload_json"] or "{}")
            except json.JSONDecodeError:
                errors.append(f"{row['commit_id']} payload_json 无法解析")
                payload = {}
            if row["prev_hash"] != prev_hash:
                errors.append(f"{row['commit_id']} prev_hash 不匹配")
            expected_hash = compute_commit_hash(
                row["prev_hash"],
                row["created_at"],
                row["source"],
                row["commit_type"],
                payload,
            )
            if row["commit_hash"] != expected_hash:
                errors.append(f"{row['commit_id']} commit_hash 不匹配")
            prev_hash = row["commit_hash"]
            head = row
    with connect(vault) as db:
        bad = [r["hash"] for r in db.execute("SELECT hash, content FROM blobs")
               if blob_hash(r["content"]) != r["hash"]]
    errors += [f"blob {h[:12]} 内容与哈希不符" for h in bad]
    return {
        "status": "ok",
        "valid": not errors,
        "commits": count,
        "head_commit_id": head["commit_id"] if head else "",
        "errors": errors,
    }
