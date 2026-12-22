"""只读取经校验的公开静态图片，不转发本地授权、Cookie 或来源页。"""

import socket
from base64 import b64encode
from ipaddress import ip_address
from time import monotonic
from urllib.parse import urljoin

import httpx

from .opml import public_url


def public_image(node, base=""):
    if any(node.get(key) in {"0", "1", "2"} for key in ("width", "height")):
        return None
    source = node.get("src")
    if not source:
        return None
    try:
        url = urljoin(base, source)
    except ValueError:
        return None
    return url if public_url(url) else None


def image_data(content: bytes, mime_type: str) -> str | None:
    mime = mime_type.partition(";")[0].strip().lower()
    if mime == "image/vnd.microsoft.icon":
        mime = "image/x-icon"
    if not (
        (mime == "image/png" and content.startswith(b"\x89PNG\r\n\x1a\n"))
        or (mime == "image/jpeg" and content.startswith(b"\xff\xd8\xff"))
        or (mime == "image/gif" and content.startswith((b"GIF87a", b"GIF89a")))
        or (mime == "image/webp" and content.startswith(b"RIFF") and content[8:12] == b"WEBP")
        or (mime == "image/avif" and content[4:12] in (b"ftypavif", b"ftypavis"))
        or (mime == "image/x-icon" and content.startswith(b"\0\0\1\0"))
    ):
        return None
    return f"data:{mime};base64,{b64encode(content).decode('ascii')}"


def download_image(url: str, *, limit: int = 5 * 1024 * 1024) -> str | None:
    deadline = monotonic() + 12
    try:
        for _ in range(4):
            if len(url) > 8192 or not public_url(url):
                return None
            target = httpx.URL(url)
            host = target.raw_host.decode("ascii")
            if (target.port is not None or "%" in host or not public_url(str(target))
                    or ("." + host.rstrip(".")).endswith((".folo.is", ".follow.is"))):
                return None
            port = 443 if target.scheme == "https" else 80
            addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            for *_, remote in addresses:
                address = ip_address(remote[0])
                if not address.is_global or address.is_multicast or address.is_reserved:
                    return None
            if not addresses or monotonic() > deadline:
                return None
            # 连接数值地址，保留域名供 HTTP 和证书校验。每跳重建客户端，避免携带 Cookie。
            pinned = target.copy_with(host=addresses[0][4][0])
            with httpx.Client(trust_env=False, timeout=4) as client, client.stream(
                "GET", pinned, headers={"Host": target.netloc.decode("ascii"), "Accept-Encoding": "identity"},
                extensions={"sni_hostname": host},
            ) as response:
                if response.has_redirect_location:
                    url = urljoin(url, response.headers["location"])
                    if target.scheme == "https" and not url.lower().startswith("https://"):
                        return None
                    continue
                if response.status_code != 200 or response.headers.get("content-encoding", "identity") != "identity":
                    return None
                data = bytearray()
                for chunk in response.iter_raw():
                    if len(data) + len(chunk) > limit or monotonic() > deadline:
                        return None
                    data.extend(chunk)
                return image_data(bytes(data), response.headers.get("content-type", ""))
    except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError):
        return None
    return None
