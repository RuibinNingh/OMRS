"""HTTP auth 领域适配；服务引用来自 OMRSHandler.services，保持统一边界。"""

# 长期会话距上次输入 PIN 超过 12 小时后，这些操作先要求 POST /api/auth/reauth。
REAUTH_GET = frozenset({'/api/source/export'})
REAUTH_POST = frozenset({'/api/backup/export', '/api/backup/import', '/api/backup/restore', '/api/mcp/keys'})
REAUTH_CONFIG_KEYS = ('allow_external', 'lan_pin_exempt_cidrs')
REAUTH_MESSAGE = '距上次输入 PIN 已超过 12 小时，请重新输入 PIN 后继续'


class AuthRoutes:

    def _auth_status(self):
        remote, _, scheme = self._security_context()
        # 本机访问在配置 PIN 后同样经由会话进入工作台，所以总是解析 Cookie。
        session = self.services.security.session_for(self.vault_path, self._cookie_token())
        lan_exempt = remote and self._direct_lan_exempt()
        self._json({'status': 'ok', 'instance_id': self.services.OMRS_INSTANCE_ID, 'remote': remote,
                    'authenticated': bool(session) or not remote or lan_exempt, 'lan_pin_exempt': lan_exempt,
                    'pin_configured': self.services.security.auth_summary(self.vault_path)['pin_configured'],
                    'session_active': bool(session), 'remembered': bool(session and session.get('remembered')),
                    'warning_required': bool(remote and session and (scheme == 'http') and (not session['warning_ack']))})

    def _session_cookie(self, token, max_age, scheme):
        attrs = f'{self.services.security.COOKIE_NAME}={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={max_age}'
        return attrs + '; Secure' if scheme == 'https' else attrs

    def _auth_login(self):
        remote, client_ip, scheme = self._security_context()
        try:
            body = b'' if hasattr(self, '_prepared_json') or hasattr(self, '_prepared_files') else self.rfile.read(self.services.http_io.content_length(self))
            data = self.services.http_io.json_body(self, body)
            if not isinstance(data, dict):
                raise ValueError('登录请求必须是 JSON 对象')
            security = self.services.security
            token, session = security.login(self.vault_path, str(data.get('pin', '')), client_ip,
                                            remember=data.get('remember') is True,
                                            user_agent=self.headers.get('User-Agent', ''))
            self.send_response(200)
            self.send_header('Set-Cookie', self._session_cookie(token, security.cookie_max_age(self.vault_path, session), scheme))
            payload = b'{"status":"ok"}'
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (ValueError, TypeError, self.services.json.JSONDecodeError) as exc:
            self._error(exc)

    def _reauth_blocked(self, method, path):
        """远端会话做敏感操作前检查 PIN 新鲜度；本机直连与免 PIN 网段没有会话，不受影响。"""
        session = getattr(self, '_active_session', None)
        if not session or not self.services.security.needs_reauth(session):
            return False
        if method == 'GET':
            gated = path in REAUTH_GET
        elif path == '/api/config':
            data = getattr(self, '_prepared_json', None)
            current = self.services.load_config(self.vault_path)
            gated = isinstance(data, dict) and any(key in data and data[key] != current.get(key) for key in REAUTH_CONFIG_KEYS)
        else:
            gated = path in REAUTH_POST
        if gated:
            self._json({'status': 'error', 'error': 'reauth_required', 'code': 'reauth_required', 'msg': REAUTH_MESSAGE}, 403)
        return gated

    def _current_session(self):
        # 本机直连不经 _authorize 解析会话；设备列表仍要认出「当前设备」。
        return getattr(self, '_active_session', None) or self.services.security.session_for(self.vault_path, self._cookie_token())

    def _auth_get(self, path, params):
        if path == '/api/auth/devices':
            security = self.services.security
            self._json({'status': 'ok', 'devices': security.list_devices(self.vault_path, self._current_session()),
                        **{key: value for key, value in security.auth_summary(self.vault_path).items() if key.startswith('remember_')}})
        else:
            self._json({'status': 'error', 'msg': 'not found'}, 404)

    def _auth_post(self, path):
        try:
            body = b'' if hasattr(self, '_prepared_json') or hasattr(self, '_prepared_files') else self.rfile.read(self.services.http_io.content_length(self))
            data = self.services.http_io.json_body(self, body)
            if not isinstance(data, dict):
                raise ValueError('请求体必须是 JSON 对象')
            remote, client_ip, _ = self._security_context()
            session = self._active_session
            security = self.services.security
            if path == '/api/auth/pin':
                if remote and security.auth_summary(self.vault_path)['pin_configured'] and (not security.verify_pin_limited(self.vault_path, str(data.get('current_pin', '')), client_ip)):
                    raise ValueError('当前 PIN 错误')
                policy = {'remember_idle_days': data.get('remember_idle_days'), 'remember_absolute_days': data.get('remember_absolute_days')}
                if data.get('pin'):
                    result = security.set_pin(self.vault_path, str(data['pin']), data.get('idle_minutes', 30), **policy)
                else:
                    result = security.set_idle_minutes(self.vault_path, data.get('idle_minutes', 30), **policy)
                    if session and remote:
                        # 远端已核对当前 PIN，视同一次重新验证。
                        security.mark_verified(self.vault_path, session)
                self._json({'status': 'ok', **result})
            elif path == '/api/auth/reauth':
                if not session:
                    self._json({'status': 'ok', 'required': False})
                    return
                security.reauth(self.vault_path, session, str(data.get('pin', '')), client_ip)
                self._json({'status': 'ok', 'required': True})
            elif path == '/api/auth/devices/revoke':
                session = self._current_session()
                if data.get('others') is True:
                    count = security.revoke_devices(self.vault_path, None, keep=session)
                elif isinstance(data.get('id'), str) and data['id']:
                    count = security.revoke_devices(self.vault_path, data['id'])
                else:
                    raise ValueError('请指定要退出的设备，或选择退出其他所有设备')
                self._json({'status': 'ok', 'revoked': count,
                            'self_revoked': bool(session and data.get('id') == session['id'])})
            elif path == '/api/auth/devices/rename':
                if not isinstance(data.get('id'), str):
                    raise ValueError('请指定设备')
                self._json({'status': 'ok', 'device_name': security.rename_device(self.vault_path, data['id'], data.get('name'))})
            elif path == '/api/auth/disable':
                if remote or self.services.load_config(self.vault_path).get('allow_external'):
                    raise ValueError('关闭局域网访问后才能停用 PIN')
                security.disable_pin(self.vault_path)
                self._json({'status': 'ok'})
            elif path == '/api/auth/activity':
                if session:
                    security.activity(session, client_ip)
                self._json({'status': 'ok'})
            elif path == '/api/auth/warning-ack':
                if session:
                    session['warning_ack'] = True
                self._json({'status': 'ok'})
            elif path == '/api/auth/logout':
                security.logout(self._cookie_token())
                self.send_response(200)
                self.send_header('Set-Cookie', f'{security.COOKIE_NAME}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0')
                self.send_header('Content-Length', '2')
                self.end_headers()
                self.wfile.write(b'{}')
            else:
                self._json({'status': 'error', 'msg': 'not found'}, 404)
        except (ValueError, TypeError, self.services.json.JSONDecodeError) as exc:
            self._error(exc)
