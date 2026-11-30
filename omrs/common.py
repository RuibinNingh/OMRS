import csv
import datetime
import json
import os
import re
import shutil

from .memory_model import DEFAULT_WEIGHTS, STAGE_THRESHOLDS


QUESTIONS_DIR = "错题"
OMRS_DIR = ".omrs"
MASTERY_CSV = "mastery_data.csv"
HISTORY_CSV = "history_log.csv"
SESSIONS_CSV = "sessions.csv"
SESSIONS_HEADERS = [
    "Session_ID",
    "Created_At",
    "Subject_Filter",
    "Count",
    "UIDs",
    "Status",
    "Completed_At",
]
FILE_PATTERN = re.compile(r".*\d\.md$")

MASTERY_HEADERS = [
    "UID",
    "File_Path",
    "Subject",
    "Category",
    "Difficulty",
    "Mastery",
    "EF",
    "Attempts",
    "High_Correct_Streak",
    "Last_Review",
    "Interval",
    "Due_Date",
    "Repetition",
    "Kill_Count",
    "Revive_Stage",
    "Revive_Anchor",
    "Current_Tag",
    "Entry_Date",
    "Knowledge_Tags",
    "Labels",
    "Suspended",
]
HISTORY_HEADERS = [
    "Log_ID",
    "UID",
    "Date",
    "Action",
    "Sub_Score",
    "Is_Correct",
    "Session_ID",
    "Note",
    "Question_ID",
]


def is_suspended_row(row):
    """Return whether a legacy mastery row is marked as suspended.

    Older CSV files do not have the column and therefore remain active.
    """
    return str((row or {}).get("Suspended", "")).strip().lower() in {"1", "true", "yes"}


ATTACHMENTS_DIR = "附件"


def questions_root(vault: str) -> str:
    return os.path.join(vault, QUESTIONS_DIR)


def omrs_data_dir(vault: str) -> str:
    data_dir = os.path.join(questions_root(vault), OMRS_DIR)
    os.makedirs(data_dir, exist_ok=True)
    return data_dir


def mastery_path(vault: str) -> str:
    return os.path.join(omrs_data_dir(vault), MASTERY_CSV)


def history_path(vault: str) -> str:
    return os.path.join(omrs_data_dir(vault), HISTORY_CSV)


def sessions_path(vault: str) -> str:
    return os.path.join(omrs_data_dir(vault), SESSIONS_CSV)


def config_path(vault: str) -> str:
    return os.path.join(omrs_data_dir(vault), "config.json")


# 配置默认值：缺失键按此回退。ai_restrict_tags 默认 True，与历史行为一致
# （AI 识别的知识点硬过滤为「已有分类 ∪ 已有知识点」）。
CONFIG_DEFAULTS = {"allow_external": False, "lan_pin_exempt_cidrs": [], "ai_restrict_tags": True,
                   "ai_thinking": False,
                   "entry_background": {"mode": "black-hole", "style": "gaussian-blur", "blur_px": 0, "asset": None},
                   "agent_max_output_tokens": 10240,
                   # 收件箱按用途选模型：留空回退 ai_model（detect 需支持定位输出，extract 建议用 OCR 类模型）
                   "ai_model_detect": "", "ai_model_extract": "", "ai_model_classify": "",
                   # 收件箱框选提供方与自动策略（见 AI/inbox.md §4/§8）
                   "inbox_detect_provider": "vlm",      # vlm | local_http
                   "train_dir": "",                     # 训练面板只读外部目录，空值为 ~/omrs-train
                   "train_try_collect": False,           # 实时测试成功后是否积累到未完成标注
                   "inbox_local_detect_url": "",        # local_http：本地检测服务 POST 地址
                   "inbox_blind_every": 0,              # 每 N 张盲标（不展示 AI 框，只留痕作评估集）；0 关闭
                   "inbox_auto_ready_conf": 0.0,        # 置信度 ≥ 阈值时自动转文本并置就绪；0 关闭
                   "inbox_auto_on_upload": False,       # 上传后自动跑 detect（→ 自动策略）；需 Pillow
                   "inbox_discard_keep_days": 7,        # 丢弃的原图保留天数，超期清理
                   "draft_mode": "silent", "draft_crop_mode": "ask",
                   "draft_train_default": False, "draft_force_crop": False,
                   "draft_discard_keep_days": 7}


def validate_draft_config(data):
    """草稿设置的通用类型与枚举校验。"""
    enums = {"draft_mode": {"silent", "confirm"},
             "draft_crop_mode": {"ask", "manual", "auto"}}
    for key, allowed in enums.items():
        if key in data and (not isinstance(data[key], str) or data[key] not in allowed):
            raise ValueError(f"{key} 取值不合法")
    for key in ("draft_train_default", "draft_force_crop"):
        if key in data and not isinstance(data[key], bool):
            raise ValueError(f"{key} 必须是布尔值")
    if "draft_discard_keep_days" in data:
        value = data["draft_discard_keep_days"]
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError("draft_discard_keep_days 必须是至少 1 天的整数")


def load_config(vault: str) -> dict:
    from .config_repository import read
    return read(vault)


def save_config(vault: str, config: dict) -> dict:
    from .config_repository import save
    return save(vault, config)


def _yaml_scalar(value):
    """解码受限 YAML 字符串，保留引号与反斜杠的真实值。"""
    value = value.strip()
    if value.startswith('"') and value.endswith('"'):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, str):
                return parsed
        except ValueError:
            pass
    if value.startswith("'") and value.endswith("'"):
        return value[1:-1].replace("''", "'")
    return value.strip('"').strip("'")


def parse_yaml_frontmatter(content: str) -> dict:
    m = re.match(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
    if not m:
        return {}
    meta, current_key, list_vals = {}, None, []
    for line in m.group(1).split("\n"):
        stripped = line.strip()
        if stripped.startswith("- ") and current_key:
            list_vals.append(_yaml_scalar(stripped[2:]))
            meta[current_key] = list_vals
            continue
        kv = re.match(r"^(\S.*?):\s*(.*)", line)
        if kv:
            current_key = kv.group(1).strip()
            val = _yaml_scalar(kv.group(2))
            if val:
                if val == "[]":
                    meta[current_key] = []
                elif val.startswith("[") and val.endswith("]") and not val.startswith("[["):
                    inner = val[1:-1].strip()
                    meta[current_key] = [
                        _yaml_scalar(item)
                        for item in inner.split(",")
                        if item.strip()
                    ] if inner else []
                else:
                    meta[current_key] = val
                list_vals = []
            else:
                list_vals = []
        else:
            current_key, list_vals = None, []
    return meta


def split_sections(content: str) -> dict:
    parts = re.split(r"^#\s+", content, flags=re.MULTILINE)
    sections = {"_frontmatter": parts[0] if parts else ""}
    for part in parts[1:]:
        lines = part.split("\n", 1)
        sections[lines[0].strip()] = lines[1].strip() if len(lines) > 1 else ""
    return sections


def parse_history_lines(text: str) -> list:
    records = []
    for line in text.strip().split("\n"):
        line = line.strip()
        if not line:
            continue
        match = re.match(
            r"(\d{4}-\d{2}-\d{2})\s+主观:(\d+),\s*(对|错)(?:,\s*备注:(.*))?",
            line,
        )
        if match:
            records.append(
                {
                    "date": match.group(1),
                    "sub_score": int(match.group(2)),
                    "correct": match.group(3) == "对",
                    "note": (match.group(4) or "").strip(),
                }
            )
    return records


def extract_tag(meta: dict) -> str:
    tags = meta.get("tags", [])
    if isinstance(tags, list):
        for tag in tags:
            if tag.startswith("状态/"):
                return f"#{tag}"
    elif isinstance(tags, str) and tags.startswith("状态/"):
        return f"#{tags}"
    return "#状态/待攻克"


def extract_category(meta: dict) -> str:
    raw = meta.get("分类", "")
    if isinstance(raw, list):
        raw = raw[0] if raw else ""
    return re.sub(r"\[\[|\]\]", "", str(raw)).strip()


def extract_knowledge_tags(meta: dict) -> list:
    raw = meta.get("相关知识点", [])
    if isinstance(raw, str):
        raw = [raw]
    if isinstance(raw, list) and raw:
        return [
            re.sub(r"\[\[|\]\]", "", tag).strip()
            for tag in raw
            if isinstance(tag, str) and tag.strip()
        ]
    tags = meta.get("tags", [])
    if not isinstance(tags, list):
        tags = [tags] if isinstance(tags, str) else []
    return [
        tag.replace("知识点/", "", 1)
        for tag in tags
        if isinstance(tag, str) and tag.startswith("知识点/")
    ]


def extract_labels(meta: dict) -> list:
    """读取用户维护的 YAML ``标记`` 列表，旧题目没有时返回空列表。"""
    raw = meta.get("标记", [])
    if isinstance(raw, str):
        raw = [raw] if raw.strip() else []
    if not isinstance(raw, list):
        return []
    result = []
    seen = set()
    for value in raw:
        value = str(value or "").strip()
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result


def extract_images(text: str) -> list:
    """从题面文本解析引用的图片文件名（去重保序）。

    支持 Obsidian 嵌入 `![[名.png]]`、`![[名.png|宽]]` 与标准 `![alt](路径)`。
    返回的是文件名（仅 basename），与 `/api/image?name=` 对接。
    """
    names = []
    seen = set()

    def add(raw):
        name = (raw or "").split("/")[-1].split("\\")[-1].strip()
        if name and name not in seen:
            seen.add(name)
            names.append(name)

    for m in re.finditer(r"!\[\[([^\]|]+?)(?:\|\d+)?\]\]", text or ""):
        add(m.group(1))
    for m in re.finditer(r"!\[[^\]]*\]\(([^)]+)\)", text or ""):
        add(m.group(1))
    return names


def business_time(now=None, zone="Asia/Shanghai"):
    """业务时间转换；缺 IANA 数据时仅对上海 1992 年起使用已知 UTC+08。"""
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    stamp = now or datetime.datetime.now(datetime.timezone.utc)
    if stamp.tzinfo is None:
        raise ValueError("业务日期转换需要带时区的时间戳")
    try:
        return stamp.astimezone(ZoneInfo(zone))
    except ZoneInfoNotFoundError as exc:
        # 上海最后一次夏令时在 1991 年；不能把固定偏移冒充更早历史规则。
        if zone == "Asia/Shanghai":
            fixed = stamp.astimezone(datetime.timezone(datetime.timedelta(hours=8), "Asia/Shanghai (UTC+08:00)"))
            if fixed.year >= 1992:
                return fixed
        raise ZoneInfoNotFoundError(f"缺少时区数据库，无法可靠转换 {zone} 的该时间") from exc


def business_today(now=None):
    """统计、反馈与排期统一按上海日界线；时间戳仍保持原时区。"""
    return business_time(now).date()


def parse_date(value: str):
    """兼容 YYYY-MM-DD 和 YYYY/M/D 两种格式，解析失败返回 None。"""
    if not value:
        return None
    try:
        return datetime.date.fromisoformat(value)
    except (ValueError, TypeError):
        pass
    try:
        parts = value.split("/")
        if len(parts) == 3:
            return datetime.date(int(parts[0]), int(parts[1]), int(parts[2]))
    except (ValueError, TypeError):
        pass
    return None


def load_csv(filepath, headers=None):
    if not os.path.exists(filepath):
        return []
    with open(filepath, "r", encoding="utf-8-sig") as file:
        return list(csv.DictReader(file))


BACKUP_KEEP = 3  # 滚动备份保留份数


def _rotate_backups(filepath, keep=BACKUP_KEEP):
    """把当前文件滚动备份为 <name>.bak.1（最新）.. .bak.N（最旧）。"""
    if not os.path.exists(filepath):
        return
    # 先把旧的依次后移：.bak.(N-1) -> .bak.N ... .bak.1 -> .bak.2
    for idx in range(keep, 1, -1):
        src = f"{filepath}.bak.{idx - 1}"
        dst = f"{filepath}.bak.{idx}"
        if os.path.exists(src):
            os.replace(src, dst)
    # 当前文件复制为 .bak.1（复制而非移动，避免主文件短暂缺失）
    try:
        with open(filepath, "rb") as fsrc, open(f"{filepath}.bak.1", "wb") as fdst:
            shutil.copyfileobj(fsrc, fdst, length=1024 * 1024)
    except OSError:
        pass


def save_csv(filepath, headers, rows, backup=False, *, field_keys=None):
    """原子写：先写临时文件并 fsync，再 os.replace 覆盖，避免写到一半损坏。

    backup=True 时，在覆盖前对现有文件做滚动备份（保留最近 BACKUP_KEEP 份）。
    """
    if backup:
        _rotate_backups(filepath)
    tmp = f"{filepath}.tmp"
    with open(tmp, "w", encoding="utf-8-sig", newline="") as file:
        if field_keys is None:
            writer = csv.DictWriter(file, fieldnames=headers)
            writer.writeheader()
            writer.writerows(rows)
        else:
            writer = csv.writer(file)
            writer.writerow(headers)
            writer.writerows([row.get(key, "") for key in field_keys] for row in rows)
        file.flush()
        os.fsync(file.fileno())
    os.replace(tmp, filepath)



# ── SM-2 排期核心 ──

SM2_DEFAULT_INTERVAL = 1
SM2_INTERVAL_AFTER_FIRST = 6
SM2_EF_MIN = 1.3
SM2_EF_MAX = 3.0
# 熟练度来源答对时，间隔乘以该系数（折中方案：有进展但保守）
SM2_PROFICIENCY_CORRECT_FACTOR = 0.7


# 阶段 1 的旧推荐列表和设置页仍使用这些兼容默认值。
LEGACY_TUNING = {
    "decay_mastery_factor": 30,
    "decay_base": 5,
    "revive_intervals_days": [7, 21, 60, 120, 180],
    "ef_cold_attempts": 3,
    "ef_up": 0.15,
    "ef_down": 0.2,
    "priority_days_divisor": 60,
    "priority_days_weight": 0.3,
    "attack_bonus": 0.5,
    "attack_mastery_threshold": 0.3,
    "proficiency_factor": SM2_PROFICIENCY_CORRECT_FACTOR,
    "leech_priority_bonus": 0.4,
    "revive_priority_bonus": 0.3,
    "kill_demote_factor": 0.3,
}

DEFAULT_TUNING = {
    "memory_weights": list(DEFAULT_WEIGHTS),
    "high_score_threshold": 7,
    "easy_score_threshold": 10,
    "weekday_capacity": 10,
    "weekend_capacity_default": 25,
    "capacity_window_days": 28,
    "target_recall_min": 0.75,
    "target_recall_max": 0.92,
    "new_share_min": 0.25,
    "new_share_max": 0.60,
    "new_backlog_clear_days": 28,
    "fresh_days": 7,
    "relearn_cap": 0.3,
    "subject_decay": 0.85,
    "leech_fail_threshold": 3,
    "leech_value_factor": 0.5,
    "label_bonus_cap": 1.0,
    "calibration_window": 150,
    "kappa_min": 0.4,
    "kappa_max": 2.5,
    "kill_stage_thresholds_days": list(STAGE_THRESHOLDS),
}


def load_tuning(vault: str) -> dict:
    """从活动配置读取完整算法参数。"""
    from .config_repository import normalized_tuning
    return normalized_tuning(load_config(vault))


def reset_tuning_cache(vault: str = None) -> None:
    """兼容缓存失效入口；活动配置直读 SQL，只需废止派生状态缓存。"""
    from .projection_runtime import invalidate
    invalidate(vault)


def calc_sm2_interval(old_interval: int, repetition: int, ef: float,
                      source: str = "due", proficiency_factor: float = None) -> int:
    """计算 SM-2 下次间隔（天数）。

    source='due'     → 标准 SM-2 全量更新
    source='proficiency' → 答对时乘 0.7 折中系数（答错在外部重置）
    """
    if repetition <= 0:
        new_interval = SM2_DEFAULT_INTERVAL
    elif repetition == 1:
        new_interval = SM2_INTERVAL_AFTER_FIRST
    else:
        # 长期连续正确不能突破日期/SQLite 可表示范围。
        maximum = (datetime.date.max - datetime.date.min).days
        bounded_old = max(0, min(maximum, old_interval))
        new_interval = min(maximum, round(bounded_old * max(SM2_EF_MIN, min(SM2_EF_MAX, ef))))

    if source == "proficiency":
        factor = SM2_PROFICIENCY_CORRECT_FACTOR if proficiency_factor is None else proficiency_factor
        new_interval = max(1, round(new_interval * factor))

    return new_interval


def compute_due_date(last_review, interval: int):
    """根据上次复习日期和间隔计算到期日。"""
    if not last_review:
        return business_today().isoformat()
    dt = parse_date(last_review)
    if not dt:
        return business_today().isoformat()
    bounded = max(0, min((datetime.date.max - dt).days, interval))
    return (dt + datetime.timedelta(days=bounded)).isoformat()


def is_due(due_date: str, today=None) -> bool:
    """判断题目是否到期（Due_Date ≤ 今天）。"""
    if not due_date:
        return True
    today = today or business_today()
    dt = parse_date(due_date)
    if not dt:
        return True
    return dt <= today


def resolve_sm2_fields(row: dict) -> dict:
    """为缺少 SM-2 字段的旧数据行填充默认值。"""
    if "Interval" not in row or not row.get("Interval"):
        row["Interval"] = "0"
    if "Due_Date" not in row or not row.get("Due_Date"):
        last = row.get("Last_Review", "")
        if last:
            row["Due_Date"] = last
        else:
            row["Due_Date"] = business_today().isoformat()
    if "Repetition" not in row or not row.get("Repetition"):
        row["Repetition"] = "0"
    return row
