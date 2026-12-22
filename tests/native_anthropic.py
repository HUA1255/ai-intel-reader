"""仅 --online 时在隔离引擎导入四个栏目，对照官网样本及原文。"""

import argparse
import re
import socket
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urljoin
from xml.etree import ElementTree as ET

import httpx
from bs4 import BeautifulSoup

from native_engine import ROOT, stack

PORTS = (35436, 38086, 38006)
ALIGNMENT = "https://alignment.anthropic.com/"


def report(*values):
    print(datetime.now(UTC).isoformat(), *values, flush=True)


def subscriptions():
    group = ET.parse(ROOT / "docs/anthropic.opml").find("body/outline")
    blog = ET.parse(ROOT / "docs/alignment.opml").find("body/outline/outline")
    group.append(blog)
    assert len(group) == 4
    return b"<opml><body>" + ET.tostring(group) + b"</body></opml>"


def items(api, section):
    params = {"publisher": "anthropic", "section": section, "limit": 100}
    while True:
        page = api.get("items", params=params).raise_for_status().json()
        yield from page["items"]
        if not page["next_cursor"]:
            return
        params["cursor"] = page["next_cursor"]


def verify(api):
    result = api.post("import", content=subscriptions(), headers={"Content-Type": "application/xml"},
                      timeout=240).raise_for_status().json()
    report("import", result)
    assert len(result["added"]) == 4 and not result["fetch_failed"], result
    collected = {}
    with httpx.Client(timeout=20, trust_env=False) as client:
        for section in ("engineering", "research", "news", "alignment"):
            rows = list(items(api, section))
            collected[section] = {row["url"]: row for row in rows}
            report(section, len(rows))
            url = ALIGNMENT if section == "alignment" else f"https://www.anthropic.com/{section}"
            landing = client.get(url)
            links = BeautifulSoup(landing.text, "html.parser").select(
                ".toc a[href]" if section == "alignment" else "main a[href]"
            )
            visible = {urljoin(url, tag["href"]) for tag in links}
            report(url, landing.status_code, "matched", len(visible & collected[section].keys()))
            landing.raise_for_status()
            article = max((row for row in rows if row["url"] in visible),
                          key=lambda row: row["published_at"] or "")
            report(article["origins"], article["url"], article["published_at"], article["content_status"])
            assert article["content_status"] == "pending"
            path = "items/" + article["id"]
            api.patch("me/" + path, json={"starred": True, "read": True}).raise_for_status()
            raw = client.get(article["url"])
            text = BeautifulSoup(raw.text, "html.parser").get_text(" ", strip=True)
            date = datetime.fromisoformat(article["published_at"])
            days = (f"{date:%b} {date.day}, {date.year}", f"{date:%B} {date.day}, {date.year}")
            report(raw.status_code, next((day for day in days if day in text), None))
            assert raw.is_success and any(day in text for day in days)
            response = api.post(path + "/fetch-content", timeout=75)
            body = response.raise_for_status().json()
            report(section, response.status_code, body["content_status"], len(body["markdown"]))
            assert body["content_status"] == "ready" and body["revision"] == 1
            assert body["starred"] and body["read"] and body["id"] == article["id"]
            assert len(body["markdown"]) > 300 and not re.search("<script", body["content"], re.I)
    shared = collected["engineering"].keys() & collected["research"].keys()
    if shared:
        sample = collected["engineering"][sorted(shared)[0]]
        detail = api.get("items/" + sample["id"]).raise_for_status().json()
        report("shared", len(shared), sample["url"], detail["sections"])
        assert {"engineering", "research"} <= set(detail["sections"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--online", action="store_true", required=True)
    args = parser.parse_args()
    for port in PORTS:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
    with tempfile.TemporaryDirectory() as directory:
        with stack(args.bin_dir.resolve(), Path(directory), ports=PORTS) as api:
            verify(api)
