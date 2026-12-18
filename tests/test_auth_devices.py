"""长期登录（记住此设备）、设备管理、二次验证与 PWA 公开路由。"""
import http.client
import json
import os
import socketserver
import stat
import tempfile
import threading
import time
import unittest

from omrs import backup_store, security
from omrs.common import omrs_data_dir, save_config
from omrs.server import OMRSHandler
from omrs.vault_lifecycle import advance_generation


class QuietHandler(OMRSHandler):
    def log_message(self, *_args):
        pass


def restart():
    """模拟服务重启：内存会话清空，下次访问从 sessions.json 重新读入。"""
    with security._LOCK:
        security._SESSIONS.clear()
        security._LOADED.clear()


class RememberedSessionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.vault = self.temp.name
        os.makedirs(os.path.join(self.vault, "错题"), exist_ok=True)
        self.addCleanup(restart)
        security.set_pin(self.vault, "123456")

    def sessions_file(self):
        return os.path.join(omrs_data_dir(self.vault), "sessions.json")

    def test_remembered_session_survives_restart_and_stores_only_hashes(self):
        token, session = security.login(self.vault, "123456", "192.0.2.10", remember=True,
                                        user_agent="Mozilla/5.0 (Linux; Android 14) Chrome/130.0 Mobile Safari/537.36")
        self.assertEqual(session["device_name"], "Android · Chrome")
        path = self.sessions_file()
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        with open(path, encoding="utf-8") as file:
            raw = file.read()
        self.assertNotIn(token, raw)
        self.assertNotIn("vault", json.loads(raw)["sessions"].popitem()[1])
        restart()
        restored = security.session_for(self.vault, token)
        self.assertIsNotNone(restored)
        self.assertTrue(restored["remembered"])
        self.assertEqual(restored["id"], session["id"])

    def test_temporary_session_is_memory_only(self):
        token, _ = security.login(self.vault, "123456", "192.0.2.11")
        self.assertFalse(os.path.exists(self.sessions_file()))
        restart()
        self.assertIsNone(security.session_for(self.vault, token))

    def test_remembered_limits_use_days_and_clean_the_file(self):
        token, session = security.login(self.vault, "123456", "192.0.2.12", remember=True)
        session["last_activity"] -= 29 * 86400
        self.assertIsNotNone(security.session_for(self.vault, token))
        session["last_activity"] -= 2 * 86400
        self.assertIsNone(security.session_for(self.vault, token))
        self.assertFalse(os.path.exists(self.sessions_file()))
        token, session = security.login(self.vault, "123456", "192.0.2.12", remember=True)
        session["issued"] -= 91 * 86400
        self.assertIsNone(security.session_for(self.vault, token))
        token, session = security.login(self.vault, "123456", "192.0.2.12", remember=True)
        session["issued"] += 3600
        self.assertIsNone(security.session_for(self.vault, token), "issued 在未来视为时钟回拨")

    def test_policy_validation_and_defaults(self):
        for idle, absolute in ((6, 90), (91, 120), (30, 29), (60, 30), (True, 90)):
            with self.assertRaises(ValueError):
                security.set_idle_minutes(self.vault, 30, idle, absolute)
        summary = security.set_idle_minutes(self.vault, 30, 14, 60)
        self.assertEqual((summary["remember_idle_days"], summary["remember_absolute_days"]), (14, 60))
        data = security.load_auth(self.vault)
        data["remember_idle_days"] = "bad"
        security._save(self.vault, data)
        self.assertEqual(security.auth_summary(self.vault)["remember_idle_days"], security.REMEMBER_IDLE_DAYS)
        token, session = security.login(self.vault, "123456", "192.0.2.13", remember=True)
        security.set_idle_minutes(self.vault, 30, 7, 30)
        session["last_activity"] -= 8 * 86400
        self.assertIsNone(security.session_for(self.vault, token))

    def test_pin_change_disable_and_generation_invalidate(self):
        token, _ = security.login(self.vault, "123456", "192.0.2.14", remember=True)
        security.set_pin(self.vault, "654321")
        self.assertFalse(os.path.exists(self.sessions_file()))
        restart()
        self.assertIsNone(security.session_for(self.vault, token))
        token, _ = security.login(self.vault, "654321", "192.0.2.14", remember=True)
        advance_generation(self.vault)
        restart()
        self.assertIsNone(security.session_for(self.vault, token))
        self.assertFalse(os.path.exists(self.sessions_file()))
        token, _ = security.login(self.vault, "654321", "192.0.2.14", remember=True)
        security.disable_pin(self.vault)
        self.assertFalse(os.path.exists(self.sessions_file()))

    def test_corrupt_file_is_treated_as_empty(self):
        with open(self.sessions_file(), "w", encoding="utf-8") as file:
            file.write("{broken")
        restart()
        self.assertIsNone(security.session_for(self.vault, "x" * 43))
        token, _ = security.login(self.vault, "123456", "192.0.2.15", remember=True)
        restart()
        self.assertIsNotNone(security.session_for(self.vault, token))

    def test_reauth_freshness_devices_and_image_expiry(self):
        token, session = security.login(self.vault, "123456", "192.0.2.16", remember=True)
        self.assertFalse(security.needs_reauth(session))
        session["pin_verified_at"] -= security.REAUTH_SECONDS + 1
        self.assertTrue(security.needs_reauth(session))
        with self.assertRaisesRegex(ValueError, "PIN 错误"):
            security.reauth(self.vault, session, "000000", "192.0.2.16")
        security.reauth(self.vault, session, "123456", "192.0.2.16")
        self.assertFalse(security.needs_reauth(session))
        _, expires, _ = security.sign_image(session, "a.gif", self.vault)
        self.assertLessEqual(int(expires), time.time() + 12 * 3600)
        other, _ = security.login(self.vault, "123456", "192.0.2.17")
        devices = security.list_devices(self.vault, session)
        self.assertEqual([item["current"] for item in devices], [True, False])
        self.assertEqual(security.rename_device(self.vault, session["id"], "  书房   电脑 "), "书房 电脑")
        restart()
        self.assertEqual(security.session_for(self.vault, token)["device_name"], "书房 电脑")
        self.assertIsNone(security.session_for(self.vault, other))

    def test_backup_inventory_skips_sessions_file(self):
        security.login(self.vault, "123456", "192.0.2.18", remember=True)
        names = backup_store._files(os.path.join(self.vault, "错题"))
        self.assertIn(".omrs/auth.json", names)
        self.assertNotIn(".omrs/sessions.json", names)

    def test_device_name_summaries(self):
        cases = {
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36 Edg/131.0": "Windows · Edge",
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605 Version/17.0 Mobile/15E148 Safari/604.1": "iPhone · Safari",
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) Gecko/20100101 Firefox/130.0": "Mac · Firefox",
            "": "未知设备 · 浏览器",
        }
        for agent, expected in cases.items():
            self.assertEqual(security.device_name(agent), expected)


class AuthHttpTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.vault = self.temp.name
        os.makedirs(os.path.join(self.vault, "错题"), exist_ok=True)
        self.addCleanup(restart)
        QuietHandler.vault_path = self.vault
        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), QuietHandler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, headers=None, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=30)
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse()
        result = response.status, dict(response.getheaders()), response.read()
        conn.close()
        return result

    def remote(self, ip="192.0.2.50", **extra):
        return {"Host": "omrs.example", "X-Real-IP": ip, "X-Forwarded-Proto": "https",
                "Origin": "https://omrs.example", **extra}

    def login(self, ip, remember=True):
        status, headers, body = self.request("POST", "/api/auth/login", {
            **self.remote(ip), "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0 (Linux; Android 14) Chrome/130.0 Mobile Safari/537.36"},
            json.dumps({"pin": "123456", "remember": remember}))
        self.assertEqual(status, 200, body)
        return headers["Set-Cookie"]

    def post(self, path, payload, headers):
        return self.request("POST", path, {**headers, "Content-Type": "application/json"}, json.dumps(payload))

    def test_cookie_lifetime_follows_remember_choice(self):
        security.set_pin(self.vault, "123456")
        self.assertIn(f"Max-Age={90 * 86400}", self.login("192.0.2.51"))
        self.assertIn(f"Max-Age={security.ABSOLUTE_SECONDS}", self.login("192.0.2.52", remember=False))
        cookie = self.login("192.0.2.53").split(";", 1)[0]
        state = json.loads(self.request("GET", "/api/auth/session", {"Cookie": cookie})[2])
        self.assertTrue(state["session_active"])
        self.assertTrue(state["remembered"])

    def test_device_revoke_only_affects_target(self):
        security.set_pin(self.vault, "123456")
        a = self.login("192.0.2.60").split(";", 1)[0]
        b = self.login("192.0.2.61").split(";", 1)[0]
        status, _, body = self.request("GET", "/api/auth/devices", self.remote("192.0.2.60", Cookie=a))
        self.assertEqual(status, 200, body)
        devices = json.loads(body)["devices"]
        self.assertEqual(len(devices), 2)
        self.assertTrue(devices[0]["current"])
        self.assertEqual(devices[1]["last_ip"], "192.0.2.61")
        status, _, body = self.post("/api/auth/devices/revoke", {"id": devices[1]["id"]}, self.remote("192.0.2.60", Cookie=a))
        self.assertEqual(status, 200, body)
        self.assertEqual(self.request("GET", "/api/status", self.remote("192.0.2.61", Cookie=b))[0], 401)
        self.assertEqual(self.request("GET", "/api/status", self.remote("192.0.2.60", Cookie=a))[0], 200)
        c = self.login("192.0.2.62").split(";", 1)[0]
        status, _, body = self.post("/api/auth/devices/revoke", {"others": True}, self.remote("192.0.2.60", Cookie=a))
        self.assertEqual(json.loads(body)["revoked"], 1)
        self.assertEqual(self.request("GET", "/api/status", self.remote("192.0.2.62", Cookie=c))[0], 401)

    def test_stale_pin_gates_sensitive_operations_until_reauth(self):
        security.set_pin(self.vault, "123456")
        save_config(self.vault, {"allow_external": True})
        cookie = self.login("192.0.2.70").split(";", 1)[0]
        headers = self.remote("192.0.2.70", Cookie=cookie)
        session = security.session_for(self.vault, cookie.split("=", 1)[1])
        session["pin_verified_at"] -= security.REAUTH_SECONDS + 5
        for method, path, payload in (("POST", "/api/backup/export", {}), ("GET", "/api/source/export", None),
                                      ("POST", "/api/mcp/keys", {"name": "x"}),
                                      ("POST", "/api/config", {"allow_external": False})):
            status, _, body = (self.post(path, payload, headers) if method == "POST" else self.request(method, path, headers))
            self.assertEqual(status, 403, path)
            self.assertEqual(json.loads(body)["error"], "reauth_required", path)
        status, _, body = self.post("/api/config", {"allow_external": True, "ai_thinking": True}, headers)
        self.assertEqual(status, 200, body)
        status, _, body = self.post("/api/auth/reauth", {"pin": "000000"}, headers)
        self.assertEqual(status, 400)
        self.assertEqual(len(security._FAILURES[(os.path.realpath(self.vault), "192.0.2.70")]), 1)
        status, _, body = self.post("/api/auth/reauth", {"pin": "123456"}, headers)
        self.assertEqual(status, 200, body)
        status, _, _ = self.post("/api/backup/export", {}, headers)
        self.assertEqual(status, 200)
        local = self.post("/api/auth/reauth", {"pin": "x"}, {})
        self.assertEqual(json.loads(local[2])["required"], False)

    def test_pwa_entry_handoff_requires_a_valid_session(self):
        status, headers, _ = self.request("GET", "/?source=pwa")
        self.assertEqual(status, 302, "本机无 PIN 时直接进入工作台")
        self.assertTrue(headers["Location"].startswith("/?unlocked=1&source=pwa"))
        security.set_pin(self.vault, "123456")
        status, _, body = self.request("GET", "/?source=pwa", self.remote("192.0.2.80"))
        self.assertEqual(status, 200)
        self.assertIn(b"entry-form", body)
        self.assertIn(b'id="remember" checked', body)
        cookie = self.login("192.0.2.80").split(";", 1)[0]
        status, headers, _ = self.request("GET", "/?source=pwa", self.remote("192.0.2.80", Cookie=cookie))
        self.assertEqual(status, 302)
        status, _, _ = self.request("GET", headers["Location"], self.remote("192.0.2.80", Cookie=cookie))
        self.assertEqual(status, 200)
        status, _, body = self.request("GET", "/", self.remote("192.0.2.80", Cookie=cookie))
        self.assertEqual(status, 200, "浏览器直接打开 / 仍是锁屏入口")
        self.assertIn(b"entry-form", body)

    def test_pwa_public_files_need_no_login_and_leak_nothing(self):
        security.set_pin(self.vault, "123456")
        headers = self.remote("192.0.2.90")
        status, response, body = self.request("GET", "/manifest.webmanifest", headers)
        self.assertEqual(status, 200)
        manifest = json.loads(body)
        self.assertEqual(manifest["start_url"], "/?source=pwa")
        self.assertEqual(manifest["share_target"]["action"], "/share-target")
        self.assertNotIn(self.vault.encode(), body)
        status, response, body = self.request("GET", "/sw.js", headers)
        self.assertEqual(status, 200)
        self.assertEqual(response["Service-Worker-Allowed"], "/")
        self.assertEqual(response["Cache-Control"], "no-cache")
        self.assertIn(b"/api/", body)  # 只出现在「不缓存」的注释与判断里
        for icon in ("/pwa/icon-192.png", "/pwa/icon-512.png", "/pwa/icon-maskable-512.png"):
            status, response, body = self.request("GET", icon, headers)
            self.assertEqual((status, response["Content-Type"]), (200, "image/png"))
            self.assertTrue(body.startswith(b"\x89PNG"))
        self.assertEqual(self.request("GET", "/offline", headers)[0], 200)
        self.assertEqual(self.request("GET", "/assets/app/omrs-icon.svg", headers)[0], 401)
        self.assertEqual(self.request("GET", "/assets/app/pwa/sw.js", headers)[0], 401)
        status, response, _ = self.request("POST", "/share-target", {**headers, "Content-Type": "multipart/form-data; boundary=x"}, b"--x--")
        self.assertEqual((status, response["Location"]), (303, "/?unlocked=1#/create?shared=unavailable"))


if __name__ == "__main__":
    unittest.main()
