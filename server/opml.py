import re
from concurrent.futures import ThreadPoolExecutor
from ipaddress import ip_address
from threading import Lock
from urllib.parse import parse_qsl, urlsplit
from xml.etree import ElementTree as ET

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from .miniflux import Miniflux

SENSITIVE_KEY = re.compile(
    r"token|secret|password|signature|passkey|api[-_]?key|^(auth|authorization|key|sig|pwd)$",
    re.IGNORECASE,
)


def public_url(url):
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").rstrip(".")
        if (
            parts.scheme not in ("https", "http")
            or not host
            or parts.username is not None
            or parts.port == 0
            or re.search(r"[\\\s\x00-\x1f]", url)
        ):
            return False
        for key, _ in parse_qsl(parts.query, keep_blank_values=True):
            if SENSITIVE_KEY.search(key):
                return False
        # 登录回调可能把参数放在片段或前端路由内。保留普通章节锚点。
        for key, _ in parse_qsl(parts.fragment.replace("?", "&")):
            if SENSITIVE_KEY.search(key):
                return False
        try:
            address = ip_address(host)
        except ValueError:
            return "." in host and not host.endswith((".localhost", ".local")) and not re.fullmatch(
                r"[0-9.]+", host
            )
        return address.is_global and not address.is_multicast
    except ValueError:
        return False


def subscriptions(parent, category=""):
    for node in parent.findall("outline"):
        url = node.get("xmlUrl", "").partition("#")[0].strip()
        title = node.get("title") or node.get("text") or url
        if url or not len(node):
            yield {"title": title, "category": category, "url": url}
        else:
            yield from subscriptions(node, title)


def single_feed(item):
    root = ET.Element("opml", version="2.0")
    parent = ET.SubElement(root, "body")
    if item["category"]:
        parent = ET.SubElement(parent, "outline", text=item["category"])
    ET.SubElement(parent, "outline", text=item["title"], xmlUrl=item["url"])
    return ET.tostring(root, encoding="utf-8")


async def read_opml(request: Request):
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > 1024 * 1024:
            raise HTTPException(413, "OPML 超过 1 MiB")
        content.extend(chunk)
    try:
        text = content.decode("utf-8-sig")
        if "<!DOCTYPE" in text or "\x00" in text:
            raise ValueError
        root = ET.fromstring(text)
        if root.tag != "opml" or len(root.findall("body")) != 1:
            raise ValueError
        return list(subscriptions(root.find("body")))
    except (ValueError, ET.ParseError, RecursionError):
        raise HTTPException(422, "请上传不含 DTD 的 UTF-8 OPML 文件") from None


def fetch_error(message):
    # 仅返回已知类别，原始错误可能包含请求参数或内网地址。
    for match, reason in (
        ("forbidden", "拒绝访问 (403)"),
        ("not authorized", "未授权 (401)"),
        ("not found", "未找到订阅资源"),
        ("too many requests", "请求过多 (429)"),
        ("challenge", "站点需要人工验证"),
        ("timed out", "连接超时"),
        ("timeout", "连接超时"),
        ("network error", "网络连接失败"),
        ("format", "无法识别订阅格式"),
        ("parse", "订阅解析失败"),
    ):
        if match in message.lower():
            return reason
    return "引擎未能完成刷新"


def initial_refresh(engine, added, jobs):
    if not added:
        return []
    feeds = {f["feed_url"]: f["id"] for f in engine.request("GET", "/feeds") or []}
    by_host = {}
    for item in added:
        by_host.setdefault(urlsplit(item["url"]).hostname, []).append(item)

    def refresh_host(items):
        failures = []
        for item in items:
            feed_id = feeds.get(item["url"])
            if feed_id is None:
                failures.append({**item, "reason": "刷新前未找到订阅"})
                continue
            try:
                result = jobs.submit(feed_id).future.result()
                if result.get("error"):
                    failures.append({**item, "reason": result["error"]})
            except HTTPException as error:
                failures.append({**item, "reason": error.detail})
        return failures

    with ThreadPoolExecutor(max_workers=4) as pool:
        return [failure for group in pool.map(refresh_host, by_host.values()) for failure in group]


class NewSource(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=1, max_length=4096)
    category: str = Field(default="", max_length=128)


def register_opml(router: APIRouter, engine: Miniflux, jobs):
    migration = Lock()

    @router.get("/export")
    def export_opml():
        root = ET.fromstring(engine.request("GET", "/export", raw=True))
        for group in root.findall("body/outline"):
            for feed in group.findall("outline"):
                if not public_url(feed.get("xmlUrl", "")):
                    group.remove(feed)
                    continue
                feed.attrib = {
                    k: v for k, v in feed.attrib.items() if k in ("text", "title", "xmlUrl", "type")
                }
        return Response(
            ET.tostring(root, encoding="utf-8", xml_declaration=True),
            media_type="application/xml",
            headers={"Content-Disposition": 'attachment; filename="feeds.opml"'},
        )

    @router.post("/sources")
    def add_source(source: NewSource):
        url = source.url.partition("#")[0].strip()
        if not public_url(url):
            raise HTTPException(422, "请输入公开的 HTTP(S) 订阅地址")
        return import_opml([{"title": url, "url": url, "category": source.category.strip()}])

    @router.post("/import")
    def import_opml(items=Depends(read_opml)):
        # Miniflux 对重复地址也返回 201，串行核对与写入，避免两个窗口都判定为新增。
        with migration:
            report = save_subscriptions(items)
        report["fetch_failed"] = initial_refresh(engine, report["added"], jobs)
        return report

    def save_subscriptions(items):
        report = {"added": [], "skipped": [], "failed": [], "fetch_failed": []}
        seen = {f["feed_url"] for f in engine.request("GET", "/feeds") or []}
        for item in items:
            if not public_url(item["url"]):
                title = item["title"] if "://" not in item["title"] else "无效地址"
                report["failed"].append({
                    **item, "url": "", "title": title, "reason": "缺少有效的公开 HTTP(S) 订阅地址"
                })
                continue
            if item["url"] in seen:
                report["skipped"].append(item)
                continue
            try:
                engine.request("POST", "/import", content=single_feed(item))
            except HTTPException as error:
                report["failed"].append({**item, "reason": error.detail})
                continue
            seen.add(item["url"])
            report["added"].append(item)
        return report

    return add_source
