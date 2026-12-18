"""/api/agent/* 接口。沿用现有认证（未登录请求在 server.py 的 _authorize 就被拒）；写锁规则见 AI/api.md。"""
import json

from ..locking import WriteLockTimeout
from .runtime import AgentError, get_runtime, runtime_status
from .practice import get_practice, save_progress, start_practice


def _body(handler):
    from ..http_io import json_body
    data = json_body(handler)
    if "images" in data and hasattr(handler, "_image_references"):
        data["images"] = handler._image_references(data["images"], "assistant")
    if not isinstance(data, dict):
        raise AgentError(400, "请求体必须是 JSON 对象")
    return data


def _reply(handler, fn):
    try:
        handler._json({"status": "ok", **fn()})
    except AgentError as exc:
        handler._json({"status": "error", "msg": exc.msg, **exc.data}, exc.status)
    except WriteLockTimeout:
        handler._json({"status": "error", "msg": "写入繁忙，请稍后重试"}, 503)
    except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        handler._json({"status": "error", "msg": str(exc)}, 400)


def handle_agent_get(handler, path, params):
    if path == '/api/agent/status':
        _reply(handler, lambda: runtime_status(handler.vault_path))
        return
    rt = get_runtime(handler.vault_path)
    routes = {
        "/api/agent/conversations": lambda: rt.list_conversations(params.get("limit",30), params.get("cursor")),
        '/api/agent/permission-mode': lambda: rt.conversation_permission(params.get('id', '')),
        "/api/agent/conversation": lambda: rt.conversation(params.get("id", ""), params.get("limit",20), params.get("cursor")),
        "/api/agent/events": lambda: rt.events(params.get("run", ""), int(params.get("after", 0) or 0),
                                               float(params.get("wait", 0) or 0), params.get("limit",200)),
        "/api/agent/practice": lambda: get_practice(handler.vault_path, params.get("card", ""), params.get("attempt", "")),
    }
    fn = routes.get(path)
    if fn is None:
        handler._json({"status": "error", "msg": "not found"}, 404)
        return
    _reply(handler, fn)


def handle_agent_post(handler, path):
    rt = get_runtime(handler.vault_path)
    remote, ip, _ = handler._security_context()
    reviewer = {'kind': 'web', 'access': 'session' if remote else 'direct', 'client_ip': ip}
    _reply(handler, lambda: agent_post_routes(rt, path, _body(handler), reviewer))


def agent_post_routes(rt, path, data, reviewer=None):
    if path == '/api/agent/permission-mode':
        return rt.set_permission_mode(data.get('conversation_id', ''), data.get('mode', ''), reviewer)
    if path == '/api/agent/review/defer':
        return rt.defer_review(data.get('operation_id', ''), data.get('expected_revision'))
    if path == "/api/agent/conversation/create":
        return {"conversation": rt.create_conversation(data.get("title", ""))}
    if path == "/api/agent/conversation/delete":
        return rt.delete_conversation(data.get("id", ""))
    if path == "/api/agent/message":
        return rt.post_message(data.get("conversation_id", ""), data.get("text", ""), data.get("images"), data.get("context"))
    if path == "/api/agent/confirm":
        return rt.confirm(data.get("run_id", ""), data.get("call_id", ""), data.get("token", ""), data.get("decision", ""), reviewer)
    if path == "/api/agent/abort":
        return rt.abort(data.get("run_id", ""))
    if path == "/api/agent/test":
        return rt.test_connection()
    if path == "/api/agent/run/revert":
        return rt.revert(data.get("run_id", ""), dry_run=data.get("dry_run", True) is not False)
    if path == "/api/agent/practice/start":
        return start_practice(rt.vault, data.get("card_id", ""), restart=data.get("restart") is True,
                              request_id=data.get("request_id", ""))
    if path == "/api/agent/practice/progress":
        return save_progress(rt.vault, data.get("attempt_id", ""), data.get("progress"))
    raise AgentError(404, "not found")
