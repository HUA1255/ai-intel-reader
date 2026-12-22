"""显式联网试采厂商订阅，临时库中核对重导、发现数和单篇正文。"""

import argparse
import socket
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree as ET

import httpx

from native_engine import ROOT, stack

PORTS = (35458, 38098, 38018)


def report(*values):
    print(datetime.now(UTC).isoformat(), *values, flush=True)


def verify(api, supplement):
    def load(content):
        return api.post("import", content=content, headers={"Content-Type": "application/xml"},
                        timeout=180).raise_for_status().json()

    base = ET.parse(ROOT / "docs/feeds.opml")
    urls = [o.get("xmlUrl") for o in base.findall(".//outline[@xmlUrl]")]
    original = [u for u in urls if u in ("https://developer.nvidia.com/blog/feed/",
                                         "https://news.skhynix.com/feed/")]
    assert len(original) == 2
    body = ET.Element("body")
    for url in original:
        ET.SubElement(body, "outline", text=url, xmlUrl=url)
    starter = ET.Element("opml", version="2.0")
    starter.append(body)
    initial = load(ET.tostring(starter))
    added = load(supplement)
    repeated = load(supplement)
    report("initial", initial["fetch_failed"], "supplement", added["fetch_failed"])
    assert len(initial["added"]) == 2 and len(added["added"]) == len(repeated["skipped"]) == 6
    assert not repeated["added"] and not added["failed"]
    feeds = api.get("sources").raise_for_status().json()["sources"]
    assert len(feeds) == 8
    with httpx.Client(timeout=15, trust_env=False) as client:
        for feed in feeds:
            origin = feed["url"]
            status = "-"
            if not feed.get("error"):
                try:
                    response = client.get(origin)
                    status = response.status_code
                    if response.headers.get("location") == "/en/feed/":
                        status = f"{status}->{client.get(response.next_request.url).status_code}"
                except httpx.RequestError as exc:
                    status = type(exc).__name__
            items = []
            params = {"source": feed["id"], "limit": 100}
            while True:
                page = api.get("items", params=params).raise_for_status().json()
                items.extend(page["items"])
                if not page["next_cursor"]:
                    break
                params["cursor"] = page["next_cursor"]
            report(origin, status, len(items), feed.get("error"))
            if not items:
                continue
            sample = items[0]
            assert sample["origins"] == [origin] and sample["content_status"] == "pending"
            report(sample["url"], sample["vendor"], sample["topics"])
            path = f"items/{sample['id']}"
            article = api.post(path + "/fetch-content", timeout=75)
            detail = api.get(path).raise_for_status().json()
            report("fetch-content", article.status_code, detail["content_status"],
                   len(detail["content"]), detail.get("content_error"))
            if article.is_success:
                assert detail["content_status"] == "ready" and detail["content"]
            assert detail["url"] == sample["url"]
    for topic in ["计算", "存储", "网络", "服务器", "数据中心", "业绩"]:
        page = api.get("items", params={"topic": topic, "limit": 100}, timeout=60)
        report(topic, len(page.raise_for_status().json()["items"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--online", action="store_true", required=True)
    args = parser.parse_args()
    supplement = (ROOT / "docs/hardware.opml").read_bytes()
    for port in PORTS:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
    with tempfile.TemporaryDirectory() as folder:
        with stack(args.bin_dir.resolve(), Path(folder), ports=PORTS) as api:
            verify(api, supplement)
