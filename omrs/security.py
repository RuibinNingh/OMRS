"""远端 PIN 会话（含「记住此设备」长期会话）、同 Vault/IP 失败限流与限定附件授权。"""

import contextlib
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import threading
import time

from .common import load_config, omrs_data_dir
from .vault_lifecycle import storage, lease, generation, atomic_json, VaultBusy
from .locking import write_lock

COOKIE_NAME = "omrs_session"
ABSOLUTE_SECONDS = 12 * 3600
DEFAULT_IDLE_MINUTES = 30
REMEMBER_IDLE_DAYS = 30
REMEMBER_ABSOLUTE_DAYS = 90
REAUTH_SECONDS = 12 * 3600
_PERSIST_SECONDS = 300
_DAY = 86400
_LOCK = threading.RLock()
_SESSIONS = {}
_LOADED = set()
_FIELDS = {"id": str, "issued": (int, float), "last_activity": (int, float), "warning_ack": bool,
           "generation": int, "pin_verified_at": (int, float), "device_name": str, "last_ip": str}
_FAILURES = {}
_PIN_CHECKS = {}
_SIGNING_KEY = secrets.token_bytes(32)
_LAN_RANGES = tuple(ipaddress.ip_network(value) for value in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7"))


def normalize_lan_cidrs(value):
    if isinstance(value, str):
        values = [item.strip() for item in value.replace("\n", ",").split(",") if item.strip()]
    elif isinstance(value, list) and all(isinstance(item, str) for item in value):
        values = [item.strip() for item in value if item.strip()]
    else:
        raise ValueError("局域网免 PIN 网段必须是 CIDR 列表")
    if len(values) > 8:
        raise ValueError("局域网免 PIN 网段最多 8 个")
    normalized = []
    for item in values:
        try:
            network = ipaddress.ip_network(item, strict=True)
        except ValueError as exc:
            raise ValueError(f"无效的局域网网段: {item}") from exc
        if not any(network.subnet_of(lan) for lan in _LAN_RANGES if network.version == lan.version):
            raise ValueError(f"免 PIN 网段必须在私有局域网地址范围内: {item}")
        normalized.append(str(network))
    return list(dict.fromkeys(normalized))


@storage
def direct_lan_exempt(vault, peer, proxy_headers_present=False):
    if proxy_headers_present:
        return False
    try:
        address = ipaddress.ip_address(peer)
        raw = load_config(vault).get("lan_pin_exempt_cidrs", [])
        networks = normalize_lan_cidrs(raw)
        return any(address in ipaddress.ip_network(value) for value in networks)
    except (ValueError, TypeError):
        return False


def _path(vault):
    return os.path.join(omrs_data_dir(vault), "auth.json")


@storage
def load_auth(vault):
    try:
        with open(_path(vault), encoding="utf-8") as file:
            data = json.load(file)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _days(value, low, high, default):
    try:
        number = int(value)
    except (ValueError, TypeError):
        return default
    return number if low <= number <= high else default


@storage
def auth_summary(vault):
    data = load_auth(vault)
    return {"pin_configured": bool(data.get("pin_hash")),
            "idle_minutes": int(data.get("idle_minutes", DEFAULT_IDLE_MINUTES)),
            "remember_idle_days": _days(data.get("remember_idle_days"), 7, 90, REMEMBER_IDLE_DAYS),
            "remember_absolute_days": _days(data.get("remember_absolute_days"), 30, 365, REMEMBER_ABSOLUTE_DAYS)}


def _save(vault, data):
    atomic_json(_path(vault), data)


def _idle_minutes(value):
    try:
        number = int(value)
    except (ValueError, TypeError) as exc:
        raise ValueError("空闲时间必须为 5 到 240 分钟") from exc
    if not 5 <= number <= 240:
        raise ValueError("空闲时间必须为 5 到 240 分钟")
    return number


def _remember_policy(current, idle_days, absolute_days):
    """长期登录时长：闲置 7–90 天、绝对 30–365 天；None 表示沿用当前值。"""
    summary = {"remember_idle_days": _days(current.get("remember_idle_days"), 7, 90, REMEMBER_IDLE_DAYS),
               "remember_absolute_days": _days(current.get("remember_absolute_days"), 30, 365, REMEMBER_ABSOLUTE_DAYS)}
    for name, value, low, high, label in (
            ("remember_idle_days", idle_days, 7, 90, "长期登录闲置上限必须为 7 到 90 天"),
            ("remember_absolute_days", absolute_days, 30, 365, "长期登录绝对上限必须为 30 到 365 天")):
        if value is None:
            continue
        try:
            number = int(value)
        except (ValueError, TypeError) as exc:
            raise ValueError(label) from exc
        if isinstance(value, bool) or not low <= number <= high:
            raise ValueError(label)
        summary[name] = number
    if summary["remember_idle_days"] > summary["remember_absolute_days"]:
        raise ValueError("长期登录闲置上限不能超过绝对上限")
    return summary


@storage
def set_pin(vault, pin, idle_minutes=DEFAULT_IDLE_MINUTES, remember_idle_days=None, remember_absolute_days=None):
    if not isinstance(pin, str) or not pin.isascii() or not pin.isdigit() or not 4 <= len(pin) <= 12:
        raise ValueError("PIN 必须是 4 到 12 位数字")
    minutes = _idle_minutes(idle_minutes)
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, 600000)
    with write_lock(), _LOCK:
        policy = _remember_policy(load_auth(vault), remember_idle_days, remember_absolute_days)
        _save(vault, {"pin_hash": digest.hex(), "salt": salt.hex(), "idle_minutes": minutes, **policy})
        _invalidate_sessions(vault)
    return auth_summary(vault)


@storage
def set_idle_minutes(vault, idle_minutes, remember_idle_days=None, remember_absolute_days=None):
    with write_lock(), _LOCK:
        data = load_auth(vault)
        if not data.get("pin_hash"):
            raise ValueError("请先设置 PIN")
        data["idle_minutes"] = _idle_minutes(idle_minutes)
        data.update(_remember_policy(data, remember_idle_days, remember_absolute_days))
        _save(vault, data)
    # Sessions stay valid: session_for() re-reads both limits on every request.
    return auth_summary(vault)


def _sessions_path(vault):
    return os.path.join(omrs_data_dir(vault), "sessions.json")


def _invalidate_sessions(vault):
    key = os.path.realpath(vault)
    for token in [token for token, session in _SESSIONS.items() if session["vault"] == key]:
        _SESSIONS.pop(token, None)
    _LOADED.add(key)
    with contextlib.suppress(FileNotFoundError):
        os.remove(_sessions_path(vault))


def _restore(raw, key):
    if not isinstance(raw, dict):
        return None
    session = {}
    for name, kind in _FIELDS.items():
        value = raw.get(name)
        if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
            return None
        session[name] = value
    session.update(vault=key, remembered=True, persisted=session["last_activity"])
    return session


def _ensure_loaded(vault):
    """首次访问某 Vault 时读入长期会话；文件缺失或损坏视为空。调用方持 _LOCK。"""
    key = os.path.realpath(vault)
    if key in _LOADED:
        return
    _LOADED.add(key)
    try:
        with open(_sessions_path(vault), encoding="utf-8") as file:
            data = json.load(file)
        items = data.get("sessions") if isinstance(data, dict) else None
        if not isinstance(items, dict):
            raise ValueError("sessions 字段不是对象")
    except FileNotFoundError:
        return
    except (OSError, ValueError) as exc:
        from .log_utils import write_log
        with contextlib.suppress(Exception):
            write_log(vault, "auth_sessions_unreadable", {"error": f"{type(exc).__name__}: {exc}"})
        return
    for digest, raw in items.items():
        session = _restore(raw, key)
        if session and isinstance(digest, str) and len(digest) == 64:
            _SESSIONS.setdefault(digest, session)


def _persist(vault):
    """把本 Vault 的长期会话原子写入 sessions.json（只存令牌 SHA-256）。调用方持 _LOCK。"""
    key = os.path.realpath(vault)
    owned = {digest: session for digest, session in _SESSIONS.items()
             if session["vault"] == key and session.get("remembered")}
    path = _sessions_path(vault)
    if owned:
        atomic_json(path, {"version": 1, "sessions": {
            digest: {name: session[name] for name in _FIELDS} for digest, session in owned.items()}})
    else:
        with contextlib.suppress(FileNotFoundError):
            os.remove(path)
    for session in owned.values():
        session["persisted"] = session["last_activity"]


def _limits(summary, session):
    if session.get("remembered"):
        return summary["remember_idle_days"] * _DAY, summary["remember_absolute_days"] * _DAY
    return summary["idle_minutes"] * 60, ABSOLUTE_SECONDS


def _alive(vault, session, now, summary):
    idle, absolute = _limits(summary, session)
    return (session.get("generation", 0) == generation(vault) and
            session["vault"] == os.path.realpath(vault) and
            session["issued"] <= now and
            now - session["issued"] < absolute and
            now - session["last_activity"] < idle)


def device_name(user_agent):
    """由 User-Agent 摘要出「系统 · 浏览器」，不保存原始 UA。"""
    agent = str(user_agent or "")
    system = next((label for marker, label in (
        ("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"), ("CrOS", "ChromeOS"),
        ("Windows", "Windows"), ("Mac OS X", "Mac"), ("Linux", "Linux")) if marker in agent), "未知设备")
    browser = next((label for marker, label in (
        ("EdgA/", "Edge"), ("Edg/", "Edge"), ("FxiOS", "Firefox"), ("Firefox/", "Firefox"),
        ("CriOS", "Chrome"), ("Chrome/", "Chrome"), ("Safari/", "Safari")) if marker in agent), "浏览器")
    return f"{system} · {browser}"


@storage
def disable_pin(vault):
    with write_lock(), _LOCK:
        try:
            os.remove(_path(vault))
        except FileNotFoundError:
            pass
        _invalidate_sessions(vault)


@storage
def verify_pin(vault, pin):
    data = load_auth(vault)
    if not data.get("pin_hash"):
        return False
    try:
        digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(data["salt"]), 600000)
        return hmac.compare_digest(digest, bytes.fromhex(data["pin_hash"]))
    except (ValueError, KeyError, AttributeError):
        return False


@storage
def verify_pin_limited(vault, pin, client_ip):
    """同 Vault/IP 串行哈希，排队最多 2 秒，失败计数不丢写。"""
    identity = (os.path.realpath(vault), client_ip)
    with _LOCK:
        state = _PIN_CHECKS.setdefault(identity, {"lock": threading.Lock(), "users": 0})
        state["users"] += 1
        now = time.time()
        for key in list(_FAILURES):
            stamps = [stamp for stamp in _FAILURES[key] if now - stamp < 900]
            if stamps:
                _FAILURES[key] = stamps
            else:
                _FAILURES.pop(key, None)
    acquired = False
    try:
        acquired = state["lock"].acquire(timeout=2)
        if not acquired:
            raise VaultBusy("此客户端正在验证 PIN，请稍后重试")
        with _LOCK:
            failures = list(_FAILURES.get(identity, []))
            if len(failures) >= 5:
                raise ValueError("尝试次数过多，请 15 分钟后重试")
        valid = verify_pin(vault, pin)
        with _LOCK:
            if valid:
                _FAILURES.pop(identity, None)
            else:
                _FAILURES[identity] = failures + [time.time()]
        return valid
    finally:
        if acquired:
            state["lock"].release()
        with _LOCK:
            state["users"] -= 1
            if not state["users"]:
                _PIN_CHECKS.pop(identity, None)


@storage
def login(vault, pin, client_ip, remember=False, user_agent=""):
    if not verify_pin_limited(vault, pin, client_ip):
        raise ValueError("PIN 错误")
    now = time.time()
    token = secrets.token_urlsafe(32)
    session = {"vault": os.path.realpath(vault), "id": secrets.token_hex(16),
               "issued": now, "last_activity": now, "warning_ack": False,
               "generation": generation(vault), "remembered": remember is True,
               "pin_verified_at": now, "device_name": device_name(user_agent),
               "last_ip": str(client_ip or "")[:64]}
    with _LOCK:
        _ensure_loaded(vault)
        _SESSIONS[hashlib.sha256(token.encode()).hexdigest()] = session
        if session["remembered"]:
            _persist(vault)
    return token, session


def cookie_max_age(vault, session):
    """Cookie 寿命等于会话绝对上限：长期会话按天配置，普通会话 12 小时。"""
    return _limits(auth_summary(vault), session)[1]


@storage
def session_for(vault, token):
    if not token:
        return None
    key = hashlib.sha256(token.encode()).hexdigest()
    now = time.time()
    with _LOCK:
        _ensure_loaded(vault)
        session = _SESSIONS.get(key)
        if not session:
            return None
        if not _alive(vault, session, now, auth_summary(vault)):
            _SESSIONS.pop(key, None)
            if session.get("remembered"):
                _persist(vault)
            return None
        if session.get("remembered") and session["last_activity"] - session.get("persisted", 0) >= _PERSIST_SECONDS:
            _persist(vault)
        return session


def activity(session, client_ip=None):
    with _LOCK:
        session["last_activity"] = time.time()
        if client_ip:
            session["last_ip"] = str(client_ip)[:64]


@storage
def _forget(vault, session):
    with _LOCK:
        _persist(vault)


def logout(token):
    with _LOCK:
        session = _SESSIONS.pop(hashlib.sha256(token.encode()).hexdigest(), None)
    if session and session.get("remembered"):
        _forget(session["vault"], session)


def needs_reauth(session, now=None):
    """长期或普通会话距上次输入 PIN 满 12 小时后，敏感操作须重新验证。"""
    now = time.time() if now is None else now
    verified = session.get("pin_verified_at", session.get("issued", 0))
    return verified > now or now - verified >= REAUTH_SECONDS


@storage
def mark_verified(vault, session):
    with _LOCK:
        session["pin_verified_at"] = time.time()
        if session.get("remembered"):
            _persist(vault)


@storage
def reauth(vault, session, pin, client_ip):
    if not verify_pin_limited(vault, pin, client_ip):
        raise ValueError("PIN 错误")
    mark_verified(vault, session)


@storage
def list_devices(vault, current=None):
    """本 Vault 仍有效的会话（长期与普通），当前设备排最前。"""
    now = time.time()
    key = os.path.realpath(vault)
    summary = auth_summary(vault)
    result, dropped = [], False
    with _LOCK:
        _ensure_loaded(vault)
        for digest, session in list(_SESSIONS.items()):
            if session["vault"] != key:
                continue
            if not _alive(vault, session, now, summary):
                _SESSIONS.pop(digest, None)
                dropped = dropped or bool(session.get("remembered"))
                continue
            idle, absolute = _limits(summary, session)
            result.append({
                "id": session["id"], "device_name": session.get("device_name") or "未知设备",
                "remembered": bool(session.get("remembered")), "issued": int(session["issued"]),
                "last_activity": int(session["last_activity"]), "last_ip": session.get("last_ip", ""),
                "expires_at": int(min(session["issued"] + absolute, session["last_activity"] + idle)),
                "current": session is current})
        if dropped:
            _persist(vault)
    result.sort(key=lambda item: (not item["current"], -item["last_activity"]))
    return result


@storage
def revoke_devices(vault, session_id=None, keep=None):
    """吊销指定 id 的会话；session_id 为 None 时吊销 keep 以外的全部会话。返回吊销数。"""
    key = os.path.realpath(vault)
    with _LOCK:
        _ensure_loaded(vault)
        targets = [digest for digest, session in _SESSIONS.items()
                   if session["vault"] == key and session is not keep
                   and (session_id is None or session["id"] == session_id)]
        for digest in targets:
            _SESSIONS.pop(digest, None)
        if targets:
            _persist(vault)
    return len(targets)


@storage
def rename_device(vault, session_id, name):
    label = " ".join(str(name or "").split())[:40]
    if not label:
        raise ValueError("设备名不能为空")
    key = os.path.realpath(vault)
    with _LOCK:
        _ensure_loaded(vault)
        for session in _SESSIONS.values():
            if session["vault"] == key and session["id"] == session_id:
                session["device_name"] = label
                if session.get("remembered"):
                    _persist(vault)
                return label
    raise ValueError("设备不存在或已退出")


def sign_image(session, name, vault=None):
    now = time.time()
    absolute = _limits(auth_summary(vault), session)[1] if vault else ABSOLUTE_SECONDS
    # 整点对齐让同一小时内的签名地址稳定，过期不晚于 now + 12h，也不晚于会话绝对过期。
    expires = int(min(session["issued"] + absolute, (now // 3600) * 3600 + ABSOLUTE_SECONDS))
    message = f'{session["id"]}\0{expires}\0{name}'.encode()
    signature = hmac.new(_SIGNING_KEY, message, hashlib.sha256).hexdigest()
    return session["id"], expires, signature


@storage
def report_image_allowed(vault, name):
    from .question_images import attachment_path
    try:
        attachment_path(vault, name)
        return True
    except (ValueError, OSError, TypeError):
        return False


@storage
def valid_image_grant(vault, name, session_id, expires, signature):
    if not report_image_allowed(vault, name):
        return False
    try:
        expiry = int(expires)
    except (ValueError, TypeError):
        return False
    if expiry <= time.time():
        return False
    message = f"{session_id}\0{expiry}\0{name}".encode()
    expected = hmac.new(_SIGNING_KEY, message, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature or ""):
        return False
    summary = auth_summary(vault)
    with _LOCK:
        _ensure_loaded(vault)
        now = time.time()
        return any(item["id"] == session_id and _alive(vault, item, now, summary)
                   for item in _SESSIONS.values())


def is_loopback(value):
    try:
        return ipaddress.ip_address(value).is_loopback
    except ValueError:
        return False


def invalidate_vault(vault):
    """恢复后废止此 Vault 的会话和失败窗口；不拆正在使用的校验锁。"""
    key = os.path.realpath(vault)
    with _LOCK:
        _invalidate_sessions(vault)
        for identity in list(_FAILURES):
            if isinstance(identity, tuple) and identity[0] == key:
                _FAILURES.pop(identity, None)
        for identity, state in list(_PIN_CHECKS.items()):
            if identity[0] == key and not state["users"]:
                _PIN_CHECKS.pop(identity, None)
