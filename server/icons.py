"""图标经授权接口按需读取，不随条目传输。"""

from base64 import b64decode
from functools import lru_cache
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

from fastapi import HTTPException

from .images import download_image, image_data
from .miniflux import Miniflux
from .opml import public_url
from .publishers import ANTHROPIC, OPENAI
from .source_runs import source_status

MAX_ICON_BYTES = 256 * 1024


def cached_image(record: dict) -> str | None:
    uri = record.get("data")
    if not isinstance(uri, str) or len(uri) > MAX_ICON_BYTES * 2:
        return None
    prefix, _, encoded = uri.partition(";base64,")
    if prefix != record.get("mime_type"):
        return None
    try:
        content = b64decode(encoded, validate=True)
    except ValueError:
        return None
    if len(content) <= MAX_ICON_BYTES:
        return image_data(content, prefix)
    return None


def site_icon(feed: dict) -> str | None:
    for publisher in (OPENAI, ANTHROPIC):
        if feed["feed_url"] in publisher.feeds:
            return f"https://{publisher.hosts[0]}/favicon.ico"
    # 订阅之外的 site_url 可能指向跟踪器。仅访问已订阅主机的固定路径。
    url = feed["feed_url"]
    if not public_url(url):
        return None
    source = urlsplit(url)
    if source.port is not None or source.hostname.endswith(".invalid"):
        return None
    return f"https://{source.netloc}/favicon.ico"


class FeedIcons:
    def __init__(self, engine: Miniflux):
        self.engine = engine
        # 分组锁合并同站栏目的并发下载。缓存只在当前应用中保留。
        self.locks = [Lock() for _ in range(16)]
        self.download = lru_cache(maxsize=128)(
            lambda url, hour: download_image(url, limit=MAX_ICON_BYTES)
        )

    def get(self, source_id: int) -> str | None:
        path = f"/feeds/{source_id}"
        try:
            record = self.engine.request("GET", path + "/icon")
        except HTTPException as error:
            if error.status_code != 404:
                raise
        else:
            if isinstance(record, dict) and (icon := cached_image(record)):
                return icon
        feed = self.engine.request("GET", path)
        url = site_icon(feed)
        if not url or source_status(feed)["paused"]:
            return None
        with self.locks[hash(url) % len(self.locks)]:
            return self.download(url, int(monotonic() // 3600))
