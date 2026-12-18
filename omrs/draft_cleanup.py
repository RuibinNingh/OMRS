"""按保留期清理已丢弃的草稿，保护仍在使用的图片。"""
from .vault_lifecycle import storage
import datetime
import os
import sqlite3

from .common import load_config, omrs_data_dir
from . import locking
from . import drafts

@storage
def cleanup(vault):
    """仅清理过期丢弃草稿及没有活动引用的原图。"""
    days = load_config(vault).get("draft_discard_keep_days", 7)
    cutoff = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)).isoformat(timespec="seconds")
    cleaned = {"drafts": 0, "images": 0, "crops": 0}
    retained = {"images": 0}
    with locking.write_lock(), drafts._LOCK:
        db = drafts.connect(vault)
        try:
            rows = db.execute("SELECT id FROM drafts WHERE status='discarded' AND updated_at<=?", (cutoff,)).fetchall()
            for row in rows:
                draft_id = row["id"]
                if not db.execute("SELECT 1 FROM draft_images WHERE draft_id=?", (draft_id,)).fetchone():
                    continue
                for source in db.execute("SELECT image_sha FROM draft_images WHERE draft_id=?", (draft_id,)):
                    db.execute("INSERT OR IGNORE INTO cleanup_candidates(image_sha,marked_at) VALUES(?,?)",
                               (source["image_sha"], drafts._now()))
                db.execute("DELETE FROM draft_images WHERE draft_id=?", (draft_id,))
                db.execute("DELETE FROM blocks WHERE draft_id=?", (draft_id,))
                db.execute("UPDATE drafts SET cleaned_at=? WHERE id=?", (drafts._now(), draft_id))
                cleaned["drafts"] += 1
            candidates = db.execute("SELECT cc.image_sha,i.mime FROM cleanup_candidates cc "
                                    "LEFT JOIN images i ON i.sha256=cc.image_sha").fetchall()
            agent_db = os.path.join(omrs_data_dir(vault), "agent.db")
            for image in candidates:
                sha = image["image_sha"]
                if image["mime"] is None:
                    continue
                if db.execute("SELECT 1 FROM draft_images WHERE image_sha=? LIMIT 1", (sha,)).fetchone():
                    retained["images"] += 1
                    continue
                live_chat = False
                if os.path.isfile(agent_db):
                    agent = sqlite3.connect(f"file:{agent_db}?mode=ro", uri=True)
                    try:
                        convs = [r[0] for r in db.execute(
                            "SELECT conversation_id FROM conv_images WHERE sha256=?", (sha,))]
                        live_chat = any(agent.execute(
                            "SELECT 1 FROM conversations WHERE id=? AND deleted=0", (conv,)).fetchone()
                            for conv in convs)
                    except sqlite3.Error:
                        live_chat = True
                    finally:
                        agent.close()
                else:
                    # 没有对话库时，现存编号也代表潜在引用，宁可保留。
                    live_chat = bool(db.execute("SELECT 1 FROM conv_images WHERE sha256=? LIMIT 1", (sha,)).fetchone())
                if live_chat:
                    retained["images"] += 1
                    continue
                db.execute("DELETE FROM conv_images WHERE sha256=?", (sha,))
                db.execute("DELETE FROM images WHERE sha256=?", (sha,))
            # 先提交引用释放；中断后候选仍在，可下次继续删文件。
            db.commit()
            for image in db.execute("SELECT image_sha FROM cleanup_candidates WHERE image_sha NOT IN "
                                    "(SELECT sha256 FROM images)").fetchall():
                sha = image["image_sha"]
                removed = False
                for ext in set(drafts._MIME_EXT.values()):
                    path = os.path.join(drafts.images_dir(vault), f"{sha}.{ext}")
                    if os.path.isfile(path):
                        os.remove(path)
                        removed = True
                cleaned["images"] += int(removed)
                db.execute("DELETE FROM cleanup_candidates WHERE image_sha=?", (sha,))
            db.commit()
        finally:
            db.close()
    if any(cleaned.values()):
        drafts._log(vault, "draft.cleanup", {"cleaned": cleaned, "retained": retained})
    return {"cleaned": cleaned, "retained": retained}
