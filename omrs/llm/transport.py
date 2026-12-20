"""保留 urllib 的 HTTP/HTTPS 行为，让模型请求在读取响应头之前即可中止。"""
import http.client
import socket
import threading
import urllib.request
from functools import partial


class _RegisterSocket:
    def __init__(self, *args, register, **kwargs):
        super().__init__(*args, **kwargs)
        self._register_socket = register

    def connect(self):
        super().connect()
        self._register_socket(self.sock)


class _HTTPConnection(_RegisterSocket, http.client.HTTPConnection):
    pass


class _HTTPSConnection(_RegisterSocket, http.client.HTTPSConnection):
    pass


class CancellableHTTP:
    """每个请求独立持有 socket，直到响应或错误体读取结束。"""
    def __init__(self, stopped=None):
        self.stopped = stopped if stopped is not None else threading.Event()
        self._socket = None
        self._lock = threading.Lock()

    def _check(self):
        if self.stopped.is_set():
            raise InterruptedError("模型请求已中止")

    def _register(self, sock):
        with self._lock:
            self._check()
            # HTTPConnection 可能把 socket 的所有权转给响应，仍可用它唤醒阻塞读取。
            self._socket = sock

    def cancel(self):
        with self._lock:
            self.stopped.set()
            if self._socket is not None:
                try:
                    # SSLSocket 也只关闭底层传输，由读取线程释放 TLS 与缓冲区。
                    socket.socket.shutdown(self._socket, socket.SHUT_RDWR)
                except OSError:
                    pass

    def open(self, request, timeout):
        register = self._register

        class HTTPHandler(urllib.request.HTTPHandler):
            def http_open(self, req):
                return self.do_open(partial(_HTTPConnection, register=register), req)

        class HTTPSHandler(urllib.request.HTTPSHandler):
            def https_open(self, req):
                return self.do_open(partial(_HTTPSConnection, register=register), req, context=self._context)

        self._check()
        return urllib.request.build_opener(HTTPHandler(), HTTPSHandler()).open(request, timeout=timeout)
