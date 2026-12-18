"""作业帮网关目标策略；严格URL、有界DNS与连接阶段地址核验。"""
import ipaddress
import queue
import socket
import threading
from urllib.parse import urlsplit
from .store import ZybError
from .service_config import OFFICIAL_URL

_DNS_SLOTS = threading.BoundedSemaphore(4)


def parse_target(base_url):
    if base_url != OFFICIAL_URL:
        raise ZybError('只支持作业帮官方服务地址', 'service_url')
    return urlsplit(OFFICIAL_URL)


def resolve_target(base_url, *, timeout=3):
    url = parse_target(base_url)
    port = url.port
    if not _DNS_SLOTS.acquire(blocking=False):
        raise ZybError('服务DNS解析繁忙，请稍后重试', 'gateway_busy', 429)
    result = queue.Queue(maxsize=1)
    def resolve():
        try:
            result.put((True, socket.getaddrinfo(url.hostname, port, type=socket.SOCK_STREAM)))
        except Exception:
            result.put((False, None))
        finally:
            _DNS_SLOTS.release()
    threading.Thread(target=resolve, daemon=True, name='omrs-gateway-dns').start()
    try:
        ok, rows = result.get(timeout=max(.001, min(timeout, 3)))
    except queue.Empty:
        raise ZybError('服务DNS解析超时', 'gateway_network', 502) from None
    if not ok or not rows or len(rows) > 32:
        raise ZybError('服务DNS解析失败', 'gateway_network', 502)
    for family, _kind, _protocol, _canon, address in rows:
        if family not in (socket.AF_INET, socket.AF_INET6):
            raise ZybError('服务地址类型不受支持', 'service_target')
        ip = ipaddress.ip_address(address[0])
        if (address[1] != port or not ip.is_global or ip.is_multicast or ip.is_reserved
                or getattr(ip, 'ipv4_mapped', None)):
            raise ZybError('官方服务解析结果不是公网站点', 'service_target')
    # 核验全部结果后只选一个地址；不自动重试或二次DNS解析。
    return rows[0][0], rows[0][4]
