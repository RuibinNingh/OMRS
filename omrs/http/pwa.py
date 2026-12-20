"""PWA 公开资源：manifest、Service Worker、图标与离线页，以及分享目标的无 SW 兜底。

这些地址无需登录，内容是固定文件，不含任何 Vault 信息；题库数据与 /assets/ 仍走正常授权。
"""

import hashlib
import os

PUBLIC = {
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json", "no-cache"),
    "/sw.js": ("sw.js", "text/javascript", "no-cache"),
    "/offline": ("offline.html", "text/html", "no-cache"),
    "/pwa/icon-192.png": ("icon-192.png", "image/png", "public, max-age=86400"),
    "/pwa/icon-512.png": ("icon-512.png", "image/png", "public, max-age=86400"),
    "/pwa/icon-maskable-512.png": ("icon-maskable-512.png", "image/png", "public, max-age=86400"),
}
SHARE_TARGET = "/share-target"


class PwaRoutes:

    def _serve_pwa(self, path):
        name, content_type, cache = PUBLIC[path]
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "assets", "app", "pwa")
        try:
            with open(os.path.join(base, name), "rb") as file:
                data = file.read()
        except OSError:
            self.send_error(404)
            return
        etag = f'W/"{hashlib.sha256(data).hexdigest()}"'
        if self._asset_not_modified(etag):
            self._cache_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", cache)
            if not content_type.startswith("image/"):
                self._encoding_headers(None)
            self.end_headers()
            return
        text = not content_type.startswith("image/")
        encoding = None
        if text:
            data, encoding = self._encode_text(data, content_type)
        self._cache_response(200)
        self.send_header("ETag", etag)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8" if text else content_type)
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        if path == "/sw.js":
            self.send_header("Service-Worker-Allowed", "/")
        self.send_header("Content-Length", str(len(data)))
        if text:
            self._encoding_headers(encoding)
        self.end_headers()
        self.wfile.write(data)

    def _share_target_fallback(self):
        """SW 未接管时系统分享的 POST 直达这里：不读正文、不写任何数据，只把人带到录入页。"""
        self.close_connection = True
        self.send_response(303)
        self.send_header("Location", "/?unlocked=1#/create?shared=unavailable")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()
