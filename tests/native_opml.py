"""Windows 隔离环境联调。仅显式传入 --online 时连接真实站点。"""

import argparse
import socket
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from xml.etree import ElementTree as ET

from native_engine import ROOT, stack

PORTS = (25432, 28080, 28000)
XML = {"Content-Type": "application/xml"}


def verify_import(api):
    sample = b"""<opml><body><outline text="Labs">
        <outline text="Missing" type="rss"/>
        <outline text="Local" xmlUrl="http://127.0.0.1/feed"/>
        <outline text="Private" xmlUrl="https://example.invalid/rss?token=private-fixture"/>
        <outline text="Secret" xmlUrl="https://user:private-fixture@example.invalid/"/>
        <outline text="News" xmlUrl="https://example.invalid/rss"/>
    </outline></body></opml>"""
    result = api.post("import", headers=XML, content=sample, timeout=75).raise_for_status().json()
    assert result["added"] == [{"title": "News", "category": "Labs", "url": "https://example.invalid/rss"}]
    assert not result["skipped"]
    assert [item["title"] for item in result["failed"]] == ["Missing", "Local", "Private", "Secret"]
    assert "private-fixture" not in str(result) and all(item["reason"] for item in result["failed"])
    assert len(result["fetch_failed"]) == 1
    assert result["fetch_failed"][0]["url"] == "https://example.invalid/rss"
    assert result["fetch_failed"][0]["reason"]
    sources = api.get("sources").raise_for_status().json()["sources"]
    assert len(sources) == 1 and sources[0]["category"] == "Labs"
    duplicate = b"""<opml><body>
        <outline text="News" xmlUrl="https://example.invalid/rss"/>
        <outline text="Copy" xmlUrl="https://example.invalid/rss"/>
    </body></opml>"""
    repeat = api.post("import", headers=XML, content=duplicate).raise_for_status().json()
    assert not repeat["added"] and not repeat["failed"] and not repeat["fetch_failed"]
    assert [item["title"] for item in repeat["skipped"]] == ["News", "Copy"]
    assert api.get("sources").json()["sources"] == sources
    doc = api.get("export").raise_for_status()
    assert "attachment" in doc.headers["content-disposition"]
    assert "private-fixture" not in doc.text
    assert subscriptions(doc.content) == [("Labs", "https://example.invalid/rss")]


def subscriptions(content):
    return sorted(
        (group.get("text"), feed.get("xmlUrl"))
        for group in ET.fromstring(content).findall("body/outline")
        for feed in group.findall("outline")
    )


def verify_simultaneous_import(api):
    content = b'<opml><body><outline text="News" xmlUrl="https://example.invalid/two"/></body></opml>'

    def submit(_):
        response = api.post("import", headers=XML, content=content, timeout=75)
        return {key: len(value) for key, value in response.raise_for_status().json().items()}

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = sorted(pool.map(submit, range(2)), key=lambda report: report["added"])
    assert results == [
        {"added": 0, "skipped": 1, "failed": 0, "fetch_failed": 0},
        {"added": 1, "skipped": 0, "failed": 0, "fetch_failed": 1},
    ], results


def verify_query(api):
    sample = b"""<opml><body><outline text="Labs">
        <outline text="Author" xmlUrl="https://example.invalid/feed?author=a&amp;lang=en#top"/>
        <outline text="Copy" xmlUrl="https://example.invalid/feed?author=a&amp;lang=en#other"/>
    </outline></body></opml>"""
    result = api.post("import", headers=XML, content=sample, timeout=75).raise_for_status().json()
    url = "https://example.invalid/feed?author=a&lang=en"
    assert [item["url"] for item in result["added"]] == [url], result
    assert [item["url"] for item in result["skipped"]] == [url]
    assert ("Labs", url) in subscriptions(api.get("export").raise_for_status().content)


def verify_online(api):
    content = (ROOT / "docs/feeds.opml").read_bytes()
    expected = subscriptions(content)
    assert Counter(group for group, _ in expected) == {
        "01 实验室博客": 4, "02 AI 软件": 4, "03 硬件与系统": 3,
        "04 产业链报道": 3, "05 中文快讯": 2,
    }
    assert len({url for _, url in expected}) == 16
    first = api.post("import", headers=XML, content=content, timeout=400).raise_for_status().json()
    print({key: len(value) for key, value in first.items()}, flush=True)
    for failure in first["failed"] + first["fetch_failed"]:
        print(failure["title"], failure["reason"])
    assert not first["skipped"] and not first["failed"]
    assert sorted((f["category"], f["url"]) for f in first["added"]) == expected
    sources = api.get("sources").raise_for_status().json()["sources"]
    assert sorted((f["category"], f["url"]) for f in sources) == expected
    repeat = api.post("import", headers=XML, content=content).raise_for_status().json()
    assert repeat == {"added": [], "skipped": first["added"], "failed": [], "fetch_failed": []}
    exported = api.get("export").raise_for_status().content
    assert subscriptions(exported) == expected
    print("PASS: 16 subscriptions, 5 groups, repeat import, export", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--online", action="store_true")
    args = parser.parse_args()
    for port in PORTS:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
    with tempfile.TemporaryDirectory() as directory:
        with stack(args.bin_dir.resolve(), Path(directory), ports=PORTS) as api:
            if args.online:
                verify_online(api)
            else:
                verify_import(api)
                verify_simultaneous_import(api)
                verify_query(api)
                print("PASS: mixed import, fetch error, duplicate, export")


if __name__ == "__main__":
    main()
