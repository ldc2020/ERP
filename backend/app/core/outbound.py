"""服务器主动发出的 HTTP 请求：群机器人外呼与识别服务调用。

使用标准库在线程中执行，不跟随重定向，限制响应大小。外呼地址由群主填写，
发送前解析域名并拒绝回环、链路本地（含云厂商元数据地址）和保留地址；
内网地址默认也拒绝，由 CHAT_BOT_ALLOW_PRIVATE_NETWORK 放开。
"""

import asyncio
import ipaddress
import socket
import urllib.error
import urllib.request
from urllib.parse import urlsplit


class OutboundError(Exception):
    """请求未能完成；message 是可以展示给用户的简短原因。"""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


def _blocked(address: str, allow_private: bool) -> bool:
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
        return True
    return (ip.is_private or ip in ipaddress.ip_network("100.64.0.0/10")) and not allow_private


def validate_public_url(url: str, allow_private: bool = False) -> None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise OutboundError("地址必须是 http:// 或 https:// 开头的网址")
    if parts.username or parts.password:
        raise OutboundError("地址里不能包含账号密码")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
        infos = socket.getaddrinfo(parts.hostname, port, type=socket.SOCK_STREAM)
    except (OSError, ValueError):
        raise OutboundError("无法解析地址中的域名")
    if not infos or any(_blocked(info[4][0], allow_private) for info in infos):
        raise OutboundError("不允许访问本机、内网或云服务器元数据地址")


def _post(url: str, body: bytes, headers: dict, timeout: float, max_bytes: int,
          guard: bool, allow_private: bool) -> tuple[int, bytes]:
    if guard:
        validate_public_url(url, allow_private)
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with _opener.open(request, timeout=timeout) as response:
            status, stream = response.status, response
            data = stream.read(max_bytes + 1)
    except urllib.error.HTTPError as error:
        status, data = error.code, error.read(max_bytes + 1)
    except (TimeoutError, socket.timeout):
        raise OutboundError("请求超时")
    except urllib.error.URLError as error:
        if isinstance(error.reason, (TimeoutError, socket.timeout)):
            raise OutboundError("请求超时")
        raise OutboundError("无法连接")
    except OSError:
        raise OutboundError("无法连接")
    if len(data) > max_bytes:
        raise OutboundError("响应内容过大")
    return status, data


async def post(url: str, body: bytes, headers: dict, *, timeout: float, max_bytes: int = 64 * 1024,
               guard: bool = True, allow_private: bool = False) -> tuple[int, bytes]:
    return await asyncio.to_thread(_post, url, body, headers, timeout, max_bytes, guard, allow_private)
