"""自动录入 HTTP 适配：作业帮页提交所选题，审核中心查看进度、重试与换候选。"""


class EntryRoutes:
    def _entry_get(self, path, params):
        from .. import entry_jobs
        try:
            if path == '/api/entry/items':
                result = {'items': entry_jobs.list_items(self.vault_path, job_id=params.get('job') or None,
                                                         draft_id=params.get('draft_id') or None),
                          'counts': entry_jobs.counts(self.vault_path)}
            elif path == '/api/entry/candidates':
                result = entry_jobs.candidates(self.vault_path, params.get('draft_id', ''))
            else:
                self._json({'status': 'error', 'msg': '接口不存在'}, 404)
                return
            self._json({'status': 'ok', **result})
        except Exception as exc:
            self._error(exc)

    def _entry_post(self, path):
        from .. import entry_jobs
        try:
            data = self.services.http_io.json_body(self)
            if path == '/api/entry/submit':
                result = entry_jobs.submit(self.vault_path, data)
            elif path == '/api/entry/switch':
                result = entry_jobs.switch(self.vault_path, str(data.get('draft_id') or ''),
                                           data.get('expected_revision'), data.get('candidate_index'))
            elif path == '/api/entry/retry':
                result = {'item': entry_jobs.retry(self.vault_path, str(data.get('id') or ''))}
            elif path == '/api/entry/dismiss':
                result = {'item': entry_jobs.dismiss(self.vault_path, str(data.get('id') or ''))}
            else:
                self._json({'status': 'error', 'msg': '接口不存在'}, 404)
                return
            self._json({'status': 'ok', **result})
        except Exception as exc:
            self._error(exc)
