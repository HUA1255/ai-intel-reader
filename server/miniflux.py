import os

import httpx
from fastapi import HTTPException

from .hardware import describe_hardware
from .publishers import describe, identify
from .software import describe_software


class EntryMissing(HTTPException):
    def __init__(self):
        super().__init__(404, "记录不存在")


class Miniflux:
    def __init__(self):
        self.url = os.environ["MINIFLUX_URL"].rstrip("/") + "/v1"
        self.auth = (os.environ["MINIFLUX_USERNAME"], os.environ["MINIFLUX_PASSWORD"])

    def entry(self, entry_id):
        record = self.request("GET", f"/entries/{entry_id}")
        if (not isinstance(record, dict) or type(record.get("id")) is not int
                or record["id"] != entry_id):
            raise HTTPException(502, "采集服务返回条目不匹配")
        if record.get("status") == "removed":
            raise EntryMissing()
        return record

    def request(self, method, path, *, raw=False, timeout=10, **kwargs):
        try:
            response = httpx.request(
                method, self.url + path, auth=self.auth, trust_env=False, timeout=timeout, **kwargs
            )
        except httpx.RequestError:
            raise HTTPException(503, "采集服务暂不可用") from None
        if response.status_code == 404:
            try:
                if response.json() == {"error_message": "resource not found"}:
                    raise EntryMissing()
            except (ValueError, RecursionError):
                pass
            raise HTTPException(404, "记录不存在")
        if not response.is_success:
            raise HTTPException(502, "采集服务请求失败")
        if raw:
            return response.content
        if response.content:
            try:
                return response.json()
            except (ValueError, RecursionError):
                raise HTTPException(502, "采集服务返回数据异常") from None


def item_fields(entry: dict, *, detail=False) -> dict:
    fields = {
        "id": str(entry["id"]),
        "source": str(entry["feed_id"]),
        "title": entry["title"],
        "url": entry["url"],
        "author": entry["author"],
        "published_at": entry["published_at"],
        "discovered_at": entry["created_at"],
        "content_status": "ready" if entry["content"].strip() else "pending",
        "read": entry["status"] == "read",
        "starred": entry["starred"],
    }
    if detail:
        fields["content"] = entry["content"]
    if publisher := identify(entry):
        fields.update(describe(entry, publisher))
        if detail:
            fields["summary"] = entry["content"]
            fields["content"] = ""
    describe_software(entry, fields, detail=detail)
    describe_hardware(entry, fields)
    return fields
