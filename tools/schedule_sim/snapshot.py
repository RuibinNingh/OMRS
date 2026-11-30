"""从隔离副本导出的 JSON 重放有效反馈。"""

import json
from datetime import date, timedelta
from unittest.mock import patch

from omrs import projections
from omrs.common import DEFAULT_TUNING, business_today
from tools.schedule_sim.student import Feedback
from tools.schedule_sim.synthetic import Snapshot


def _date(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def load_snapshot(directory):
    stats = json.loads((directory / "stats.json").read_text(encoding="utf-8"))
    history = json.loads((directory / "commits.json").read_text(encoding="utf-8"))
    commits = history["commits"] if isinstance(history, dict) else history
    commits = sorted(commits, key=lambda row: row["seq"])
    if commits and [row["seq"] for row in commits] != list(range(1, commits[-1]["seq"] + 1)):
        raise ValueError("历史快照缺少提交或含重复条目，请重新完整分页导出")
    # 从已导出的提交重放。固定调参使回放只使用 JSON，不加载实际 Vault。
    with patch.object(projections, "load_tuning", return_value=DEFAULT_TUNING):
        state = projections._project_state("", commits)
    by_commit = {row["commit_id"]: row for row in commits}
    feedbacks = []
    for row in state["history"]:
        day = _date(row.get("review_date") or row.get("Date"))
        if day is None or not row.get("Question_ID"):
            continue
        if row.get("_commit_id") in by_commit and row.get("_review_index") is not None:
            payload = by_commit[row["_commit_id"]]["payload"]
            original = (payload.get("feedbacks") or payload.get("reviews") or [])[row["_review_index"]]
            effective = projections._effective_review(state, row["_commit_id"], row["_review_index"], original)
        else:
            effective = {}
        feedbacks.append(Feedback(row["Question_ID"], day, int(row["Sub_Score"]),
                                  row["Is_Correct"] == "1", (effective or {}).get("source", "due")))
    start = _date(stats.get("review_alert", {}).get("plan", {}).get("date"))
    if start is None:
        start = max((feedback.day for feedback in feedbacks), default=business_today())
    start += timedelta(days=(-start.weekday()) % 7)
    questions = tuple({**row, "entry_date": _date(row.get("entry_date") or row.get("created_at")) or start}
                      for row in stats["items"] if not row.get("suspended") and not row.get("archived"))
    return Snapshot(start, questions, tuple(feedbacks))
